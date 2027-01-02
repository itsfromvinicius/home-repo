import math
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from scripts.mutar import diff, js_stryker, juntos, ligados, ordem, processos, python_cosmic, relatorio, vizinhos
from scripts.mutar.juntos import CopiaSuja
from scripts.mutar.pedido import CONTAGEM_S, Pedido, avisar_na_hora

EQUIVALENTES = "scripts/mutar/equivalentes.json"
ORDEM = str(Path(__file__).with_name("ordem.py"))
DEPENDENCIAS_DE_FORA = ("scripts/freios/node_modules", "scripts/mutar/node_modules", ".sandcastle/node_modules")
PRAZO_SEM_MUTANTE_S = 900
PRAZO_S = 24 * 60
LINHAS_DA_FALHA = 30


def _selecionar(arquivo, testes, avisos):
    selecionados = []
    for teste in testes:
        caminho = os.path.normpath(teste)
        pastas = Path(caminho).parent.parts
        if pastas[:1] == (ordem.PASTA_DO_VITEST,) and Path(caminho).suffix in diff.JS:
            pastas = pastas[1:]
        if any(parte.startswith(".") and parte != ".." for parte in pastas):
            aviso = f"fora da medição (pasta oculta): {caminho}"
            if aviso not in avisos:
                avisos.append(aviso)
        elif Path(arquivo).suffix not in diff.PYTHON or caminho.endswith(".py"):
            selecionados.append(caminho)
    return selecionados


def planejar(raiz, base):
    base = diff.base_comum(raiz, base)
    mudadas = diff.linhas_mudadas(raiz, base)
    codigo = {a: n for a, n in mudadas.items() if Path(a).suffix in diff.PYTHON | diff.JS and not diff.eh_teste(a)}
    nao_conferidos = sorted(a for a in mudadas if Path(a).suffix in diff.SEM_COBERTURA and not diff.eh_teste(a))
    testes = ligados.testes_ligados(raiz, sorted(codigo)) if codigo else {}
    dados = {"base": base, "arquivos": [], "mutantes": [], "segundos": 0, "problemas": [], "avisos": []}
    dados["nao_conferidos"] = nao_conferidos
    for arquivo in sorted(codigo):
        escolhidos = _selecionar(arquivo, testes[arquivo], dados["avisos"])
        item = {"arquivo": arquivo, "linhas": diff.intervalos(codigo[arquivo]), "testes": escolhidos}
        item["obrigatorios"] = vizinhos.obrigatorios(arquivo, escolhidos, mudadas)
        dados["arquivos"].append(item | {"no_arquivo": None, "nas_linhas": 0, "medido": False})
        if not escolhidos:
            dados["problemas"].append(f"nenhum teste importa o código mudado em {arquivo}")
    _, ruins = relatorio.ler_equivalentes(Path(raiz, EQUIVALENTES))
    dados["problemas"] += ruins
    return dados, codigo


def comando_dos_testes(testes, python=None):
    partes = []
    de_python = [t for t in testes if t.endswith(".py")]
    de_js = [t for t in testes if not t.endswith(".py")]
    if de_python:
        partes.append(shlex.join([python or sys.executable, "-B", "-m", "unittest", "-f", *de_python]))
    partes += map(shlex.join, ordem.comandos_js(de_js))
    return " && ".join(partes)


def comando_em_ordem(arquivo, testes, *, stryker=None):
    de_python = [t for t in testes if t.endswith(".py")]
    de_js = [t for t in testes if not t.endswith(".py")]
    inicio = [sys.executable, "-B", ORDEM, arquivo]
    if stryker:
        return " && ".join(
            shlex.join([*inicio, "--stryker", str(stryker), *grupo]) for grupo in (de_python, de_js) if grupo
        )
    partes = [shlex.join([*inicio, *de_python])] if de_python else []
    return " && ".join(partes + ([comando_dos_testes(de_js)] if de_js else []))


def copiar(raiz, destino):
    for caminho in sorted(ligados.arquivos_do_repositorio(raiz)):
        if "__pycache__" in Path(caminho).parts or caminho.endswith(".pyc"):
            continue
        alvo = Path(destino, caminho)
        alvo.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(Path(raiz, caminho), alvo, follow_symlinks=False)
    quem = ("-c", "user.name=mutar", "-c", "user.email=mutar@localhost", "-c", "core.hooksPath=/dev/null")
    diff.git(destino, "init", "-q")
    for pasta in DEPENDENCIAS_DE_FORA:
        if Path(raiz, pasta).is_dir():
            Path(destino, pasta).parent.mkdir(parents=True, exist_ok=True)
            Path(destino, pasta).symlink_to(Path(raiz, pasta).resolve())
    diff.git(destino, "add", "-A", "-f")
    diff.git(destino, *quem, "commit", "-q", "-m", "copia")
    origem = diff.git(destino, "rev-parse", "HEAD").strip()
    Path(destino, ".git", "mutar-origem").write_text(origem, encoding="ascii")


def nucleos():
    afinidade = getattr(os, "sched_getaffinity", None)
    return len(afinidade(0)) if afinidade else os.cpu_count() or 1


def sem_mutantes(copias, comando, fim=math.inf):
    fim = min(fim, time.monotonic() + PRAZO_SEM_MUTANTE_S)
    feitos = processos.rodar_motores([(["sh", "-c", comando], copia) for copia in copias], fim)
    ruim = next((f for f in feitos if f.codigo != 0), None)
    return max(f.gasto for f in feitos), ruim


def sem_mutante(copia, comando):
    gasto, ruim = sem_mutantes([copia], comando)
    if not ruim:
        return 0, gasto, ""
    return 1 if ruim.codigo is None else ruim.codigo, gasto, _fim_da_falha(ruim)


def _fim_da_falha(feito):
    linhas = feito.saida.splitlines()
    nomes = [linha for linha in linhas if linha.startswith(("ERROR: ", "FAIL: "))]
    aviso = [f"passou de {feito.gasto:.0f} s"] if feito.codigo is None else []
    return "\n".join(aviso + nomes + linhas[-LINHAS_DA_FALHA:])


def motor(pedido):
    if Path(pedido.arquivo).suffix in diff.PYTHON:
        return python_cosmic.mutar(pedido)
    return js_stryker.mutar(pedido)


@dataclass(frozen=True)
class Rodada:
    raiz: Path
    copias: tuple
    mutar: object
    fim: float
    avisar: object
    fatia: tuple = (0, 1)
    dependencias: tuple = ()


def _alteracoes(pasta):
    with os.scandir(pasta) as itens:
        for item in itens:
            yield item.path, item.stat(follow_symlinks=False).st_ctime_ns
            if item.is_dir(follow_symlinks=False):
                yield from _alteracoes(item.path)


def _dependencias(raiz):
    pastas = [Path(raiz, nome) for nome in DEPENDENCIAS_DE_FORA]
    return tuple((p, p.stat().st_ctime_ns, dict(_alteracoes(p))) for p in pastas if p.is_dir())


def _registrar(dados, arquivo, fora):
    item = next(i for i in dados["arquivos"] if i["arquivo"] == arquivo)
    if not fora:
        return
    if vizinhos.FALHOU in fora.values():
        juntos.falhou_acompanhado(dados)
    item.setdefault("fora", {}).update(fora)
    for lista in (item, item.get("repeticao", {})):
        if "testes" in lista:
            lista["testes"] = [t for t in lista["testes"] if t not in item["fora"]]


def _falha_sem_mutante(arquivo, ruim, dados):
    juntos.falhou_acompanhado(dados)
    dados["problemas"].append(f"os testes de {arquivo} falham sem mutante:\n{_fim_da_falha(ruim)}")


def _sem_teste_que_passe(alvo, fora, dados):
    juntos.falhou_acompanhado(dados)
    if alvo.so is None:
        dados["problemas"].append(f"nenhum teste de {alvo.arquivo} passou sem mutante: {', '.join(sorted(fora))}")


def _triar_js(rodada, alvo, restante, dados):
    proprios = [t for t in alvo.testes if t in alvo.obrigatorios]
    gasto = 0
    if proprios:
        gasto, ruim = sem_mutantes(rodada.copias[:1], comando_dos_testes(proprios), rodada.fim)
        if ruim:
            if time.monotonic() < rodada.fim:
                _falha_sem_mutante(alvo.arquivo, ruim, dados)
            return None

    def executar(teste, fim):
        return sem_mutantes(rodada.copias[:1], comando_dos_testes([teste]), min(fim, rodada.fim))

    fora, dos_vizinhos = vizinhos.triar_js(alvo.testes, proprios, restante - gasto, executar)
    return fora, gasto + dos_vizinhos, None


def _coletar(rodada, alvo, restante, dados):
    def executar(exportar, ficam):
        comando = exportar + comando_em_ordem(alvo.arquivo, ficam)
        return sem_mutantes(rodada.copias[:1], comando, rodada.fim)

    Path(os.environ[ordem.PASTA], ordem.nome_do_mapa(alvo.arquivo)).unlink(missing_ok=True)
    return vizinhos.coletar(alvo, restante, executar)


def _avisar_linhas_inteiras(rodada, alvo, dados):
    mapa = ordem.ler_mapa(os.environ[ordem.PASTA], alvo.arquivo)
    fonte = Path(rodada.copias[0], alvo.arquivo)
    inteiras = sorted(n for n in alvo.linhas if ordem.selecionar(mapa, fonte, [n]) is None)
    if inteiras:
        onde = ", ".join(f"{a}" if a == b else f"{a}-{b}" for a, b in diff.intervalos(inteiras))
        dados["avisos"].append(
            f"{alvo.arquivo}, linhas {onde}: rodou o arquivo de teste todo (a cobertura não viu teste nelas ou elas rodam fora de um teste)"
        )


def _sem_mutante_nenhum(rodada, alvo, dados):
    rodada.avisar(f"andamento: {alvo.arquivo}: cobertura por teste")
    restante = min(rodada.fim - time.monotonic(), PRAZO_SEM_MUTANTE_S)
    python = Path(alvo.arquivo).suffix in diff.PYTHON
    feito = (_coletar if python else _triar_js)(rodada, alvo, restante, dados)
    if not feito:
        return None
    fora, gasto, ruim = feito
    _registrar(dados, alvo.arquivo, fora)
    testes = [t for t in alvo.testes if t not in fora]
    if not testes:
        _sem_teste_que_passe(alvo, fora, dados)
        return None
    if ruim:
        if time.monotonic() < rodada.fim:
            _falha_sem_mutante(alvo.arquivo, ruim, dados)
        return None
    if python:
        _avisar_linhas_inteiras(rodada, alvo, dados)
    return testes, gasto


def _pelas_linhas(alvo, testes):
    linhas = ",".join(map(str, sorted(alvo.linhas)))
    return f"export {ordem.LINHAS}={linhas}; {comando_em_ordem(alvo.arquivo, testes)}"


def _juntos(comando, copias, fim, avisar_que_juntos_falham):
    gasto, ruim = sem_mutantes(copias, comando, fim)
    if ruim and len(copias) > 1 and time.monotonic() < fim:
        juntos, copias = _fim_da_falha(ruim), copias[:1]
        gasto, ruim = sem_mutantes(copias, comando, fim)
        if not ruim:
            avisar_que_juntos_falham(juntos)
    return gasto, ruim, copias


def _medir_com_a_carga_dos_mutantes(rodada, alvo, triados, dados):
    testes, sozinhos = triados
    copias = rodada.copias if Path(alvo.arquivo).suffix in diff.PYTHON else rodada.copias[:1]
    rodada.avisar(f"andamento: {alvo.arquivo}: testes sem mutante em {len(copias)} cópias juntas")

    def avisar(saida):
        juntos.falhou_acompanhado(dados)
        dados["avisos"].append(f"{alvo.arquivo} rodou com 1 processo: os testes falham quando juntos:\n{saida}")

    while True:
        vizinhanca = [t for t in testes if t not in alvo.obrigatorios]
        fim = vizinhos.fim_do_ensaio(rodada.fim, sozinhos) if vizinhanca else rodada.fim
        gasto, ruim, usadas = _juntos(_pelas_linhas(alvo, testes), copias, fim, avisar)
        if not ruim or time.monotonic() >= rodada.fim:
            return gasto, usadas, testes
        if not vizinhanca:
            _falha_sem_mutante(alvo.arquivo, ruim, dados)
            return None
        fora = vizinhos.culpados(ruim.saida, vizinhanca)
        _registrar(dados, alvo.arquivo, dict.fromkeys(fora, vizinhos.motivo(ruim)))
        testes = [t for t in testes if t not in fora]
        if not testes:
            _sem_teste_que_passe(alvo, fora, dados)
            return None


@dataclass(frozen=True)
class Alvo:
    arquivo: str
    testes: list
    linhas: set
    so: frozenset | None = None
    obrigatorios: tuple | list = ()


def _conferir_copias(rodada, arquivo):
    try:
        if _dependencias(rodada.raiz) != rodada.dependencias:
            raise CopiaSuja(f"{arquivo}: dependências externas alteradas")
    except OSError as erro:
        raise CopiaSuja(f"{arquivo}: não conferi dependências: {erro}") from erro
    for copia in rodada.copias:
        try:
            ordem.restaurar(copia, arquivo)
            mudados = diff.git(copia, "diff", "--name-only", "HEAD", "--").strip()
            if mudados or (copia / arquivo).read_bytes() != Path(rodada.raiz, arquivo).read_bytes():
                raise CopiaSuja(f"{arquivo}: {copia.name} diverge da origem: {mudados or arquivo}")
            falha = copia.parent / "falha-restauracao"
            if falha.exists():
                raise CopiaSuja(f"{arquivo}: falha ao restaurar a cópia: {falha.read_text(encoding='utf-8')}")
        except (OSError, subprocess.CalledProcessError) as erro:
            raise CopiaSuja(f"{arquivo}: não conferi {copia.name}: {erro}") from erro


def _mutar_com(rodada, alvo, dados):
    try:
        resultado = _medir(rodada, alvo, dados)
    except processos.FalhaDeProcesso as erro:
        raise CopiaSuja(f"{alvo.arquivo}: {erro}") from erro
    _conferir_copias(rodada, alvo.arquivo)
    return resultado


def _medir(rodada, alvo, dados):
    arquivo = alvo.arquivo
    if time.monotonic() >= rodada.fim:
        return None
    triados = _sem_mutante_nenhum(rodada, alvo, dados)
    if not triados or time.monotonic() >= rodada.fim:
        return None
    medido = _medir_com_a_carga_dos_mutantes(rodada, alvo, triados, dados)
    if not medido or time.monotonic() >= rodada.fim:
        return None
    _conferir_copias(rodada, arquivo)
    gasto, copias, testes = medido
    comando = comando_em_ordem(arquivo, testes)
    limite_s = max(30, round(max(gasto, triados[1]) * 3) + 10)
    if Path(arquivo).suffix in diff.JS:
        comando = comando_em_ordem(arquivo, testes, stryker=copias[0])
    pedido = Pedido(
        rodada.raiz,
        copias[0],
        arquivo,
        alvo.linhas,
        comando,
        limite_s,
        copias=copias,
        fim=rodada.fim,
        avisar=rodada.avisar,
        problemas=dados["problemas"],
        fatia=rodada.fatia,
        so=alvo.so,
    )
    try:
        return rodada.mutar(pedido)
    except (OSError, subprocess.CalledProcessError) as erro:
        dados["problemas"].append(f"a ferramenta falhou em {arquivo}: {erro}")
        return None


def _contar_sem_medir(rodada, arquivo, linhas, dados):
    erro = "a contagem também passou do prazo"
    pedido = Pedido(rodada.raiz, rodada.copias[0], arquivo, linhas, "true", 30, fim=rodada.fim, fatia=rodada.fatia)
    try:
        if time.monotonic() < rodada.fim + CONTAGEM_S:
            return motor(pedido)
    except (ImportError, OSError, subprocess.CalledProcessError) as falha:
        erro = falha
    dados["problemas"].append(f"não contei os mutantes de {arquivo}: {erro}")
    return None


def _um_arquivo(rodada, item, linhas, dados):
    arquivo = item["arquivo"]
    alvo = Alvo(arquivo, item["testes"], linhas, obrigatorios=item["obrigatorios"])
    feito = _mutar_com(rodada, alvo, dados)
    if not feito and time.monotonic() >= rodada.fim:
        dados["problemas"].append(f"PARCIAL: prazo interno estourado antes de mutar {arquivo}")
        feito = _contar_sem_medir(rodada, arquivo, linhas, dados)
    if not feito:
        return
    total, mutantes = feito
    medido = not mutantes or any(m["estado"] != "nao_rodado" for m in mutantes)
    item.update(no_arquivo=total, nas_linhas=len(mutantes), medido=medido)
    dados["mutantes"] += mutantes


def _qual(mutante):
    return mutante["linha"], mutante["operador"], mutante["codigo"], mutante["mutacao"], str(mutante.get("id"))


def _anotar(vivos, novos):
    achados = {_qual(m): m for m in novos}
    sem_resposta = 0
    for mutante in vivos:
        novo = achados.get(_qual(mutante), {})
        if novo.get("estado") == "morto":
            mutante.update({c: novo[c] for c in ("estado", "por_tempo") if c in novo})
        elif novo.get("estado") not in ("vivo", "invalido"):
            sem_resposta += 1
    return sem_resposta


def _repetir(rodada, item, testes, dados):
    arquivo = item["arquivo"]
    vivos = [m for m in dados["mutantes"] if m["arquivo"] == arquivo and m["estado"] == "vivo"]
    item["repeticao"] = {"sobreviventes": len(vivos), "testes": testes}
    sem_resposta = len(vivos)
    if time.monotonic() < rodada.fim:
        rodada.avisar(f"andamento: {arquivo}: repetindo {len(vivos)} sobreviventes com mais {len(testes)} testes")
        linhas = {n for m in vivos for n in range(m["linha"], m.get("ate", m["linha"]) + 1)}
        so = frozenset(tuple(m["id"]) for m in vivos if "id" in m)
        feito = _mutar_com(rodada, Alvo(arquivo, testes, linhas, so), dados)
        sem_resposta = _anotar(vivos, feito[1] if feito else [])
    if sem_resposta and time.monotonic() >= rodada.fim:
        dados["problemas"].append(
            f"PARCIAL: prazo interno estourado, {sem_resposta} sobreviventes de {arquivo} "
            f"ficaram sem estes testes: {', '.join(testes)}"
        )


def _repetir_sobreviventes(rodada, dados):
    com_vivos = sorted({m["arquivo"] for m in dados["mutantes"] if m["estado"] == "vivo"})
    maiores = ligados.testes_dos_importadores(rodada.raiz, com_vivos) if com_vivos else {}
    for item in dados["arquivos"]:
        arquivo = item["arquivo"]
        candidatos = _selecionar(arquivo, maiores.get(arquivo, []), dados["avisos"])
        testes = [t for t in candidatos if t not in item["testes"] and t not in item.get("fora", {})]
        if testes:
            _repetir(rodada, item, testes, dados)


def _o_que_faltou(dados, prazo_s):
    faltam = Counter(m["arquivo"] for m in dados["mutantes"] if m["estado"] == "nao_rodado")
    if not faltam:
        return []
    onde = ", ".join(f"{arquivo} ({quantos})" for arquivo, quantos in sorted(faltam.items()))
    return [f"PARCIAL: prazo interno de {prazo_s} s estourado, faltaram {faltam.total()} mutantes: {onde}"]


@dataclass(frozen=True)
class Limites:
    prazo_s: int = PRAZO_S
    processos: int | None = None
    avisar: object = avisar_na_hora
    fatia: tuple = (0, 1)

    def __post_init__(self):
        indice, total = self.fatia
        if not 0 <= indice < total:
            raise ValueError(f"fatia inválida: {indice}/{total}")


def mediveis(dados):
    return [item["arquivo"] for item in dados["arquivos"] if item["testes"]]


def aceitar_equivalentes(raiz, dados, codigo):
    fontes = {a: Path(raiz, a).read_text(encoding="utf-8", errors="replace").split("\n") for a in codigo}
    equivalentes, _ = relatorio.ler_equivalentes(Path(raiz, EQUIVALENTES))
    dados["avisos"] += relatorio.aceitar(dados["mutantes"], equivalentes, fontes, codigo)


def _medir_arquivos(rodada, dados, codigo):
    numero, total = rodada.fatia
    itens = [i for i in dados["arquivos"] if i["testes"]]
    itens = [i for i in itens if not numero or Path(i["arquivo"]).suffix in diff.PYTHON]
    juntos.medir(rodada, itens, dados, lambda r, i, d: _um_arquivo(r, i, codigo[i["arquivo"]], d))
    if total == 1:
        aceitar_equivalentes(rodada.raiz, dados, codigo)
    _repetir_sobreviventes(rodada, dados)


def rodar(raiz, base, mutar=motor, limites=Limites()):
    inicio = time.monotonic()
    fim = inicio + limites.prazo_s
    dados, codigo = planejar(raiz, base)
    medir = mediveis(dados)
    if medir:
        com_python = any(Path(a).suffix in diff.PYTHON for a in medir)
        with tempfile.TemporaryDirectory(prefix="mutar-") as pasta:
            copias = tuple(
                Path(pasta, f"copia-{n}") for n in range((limites.processos or nucleos()) if com_python else 1)
            )
            for copia in copias:
                copiar(raiz, copia)
            os.environ[ordem.PASTA] = pasta
            rodada = Rodada(raiz, copias, mutar, fim, limites.avisar, limites.fatia, _dependencias(raiz))
            try:
                _medir_arquivos(rodada, dados, codigo)
            except CopiaSuja as erro:
                dados["problemas"].append(f"medição interrompida em {erro}")
        if time.monotonic() >= fim:
            dados["problemas"] += _o_que_faltou(dados, limites.prazo_s)
    dados["segundos"] = time.monotonic() - inicio
    return dados
