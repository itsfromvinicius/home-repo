import hashlib
import os
import re
import subprocess
import sys
import unittest
from itertools import groupby
from pathlib import Path

from scripts.freios import partes

RAIZ = Path(__file__).resolve().parents[2]
PASTA = "scripts/posts_x"
NAO_COBRE = (
    ".agents/",
    ".claude/",
    ".pi/",
    "docs/",
    ".github/workflows/agent-",
    "public-skills/",
    "wiki/",
    "scripts/aprender/",
    "scripts/crew",
    "scripts/decisoes/",
    "scripts/fabrica/",
    "scripts/pesquisa/",
    "scripts/secondmate",
    "scripts/test_crew",
    "scripts/test_secondmate",
    ".sandcastle/",
    "scripts/mutar/",
    "scripts/radar/",
    "scripts/ensaio_de_agente/",
    "scripts/observabilidade/",
    "scripts/prova_dos_checks/",
    "scripts/stress/",
    "AGENTS.md",
    "CLAUDE.md",
    "CODING_STANDARDS.md",
    "GLOSSARY.md",
    "model_routing.json",
)
DOS_FREIOS = tuple(
    f"scripts/freios/{nome}"
    for nome in (
        "__init__.py",
        "aberturas.py",
        "contexto.py",
        "navegador.py",
        "package-lock.json",
        "package.json",
        "partes.py",
        "nucleos.py",
        "requirements.txt",
        "saida_utf8.py",
        "tempos.json",
    )
)
COMO_COBRIR = "tire de NAO_COBRE ou ponha em DOS_FREIOS"
DO_ROBO = (
    "scripts/robo_facebook/",
    "scripts/coletor/",
    "scripts/__init__.py",
    "scripts/testes_sem_pulo.py",
    "scripts/video/requirements.txt",
    "scripts/freios/__init__.py",
    "scripts/freios/aberturas.py",
    "scripts/freios/contexto.py",
    "scripts/freios/navegador.py",
    "scripts/freios/partes.py",
    ".github/workflows/freios.yml",
)
SEGUNDOS = {
    "test_vps": 151.9,
    "test_vps_video": 87.4,
    "test_tela_estados": 83.9,
    "test_site": 77.7,
    "test_sininho_pagina": 58.0,
    "test_pacote_navegador": 41.9,
    "test_tela_cheia": 40.0,
    "test_vps_limite": 36.3,
    "test_tela_pagina": 33.6,
    "test_tela_responder": 30.8,
    "test_notas_no_aparelho": 24.4,
    "test_vps_clique_preso": 22.7,
    "test_tela_anotar": 21.2,
    "test_tela_pc": 15.2,
    "test_tela_desfazer": 12.8,
    "test_primeiro_envio": 9.4,
    "test_video_na_tela": 7.5,
    "test_tela_escrita": 5.3,
    "test_vps_vigia": 4.9,
    "test_tela_abertura": 4.1,
    "test_tela_sem_internet": 4.0,
    "test_espera_cota": 3.9,
    "test_linkedin_bloqueado": 3.8,
    "test_tela_responderam": 3.2,
    "test_ideias": 2.8,
    "test_sugestao": 2.5,
    "test_notificacoes": 2.3,
    "test_mao_pagina": 2.1,
    "test_robo_pelo_app": 1.8,
    "test_pacote": 1.6,
    "test_redes": 1.2,
    "test_redes_revisao": 1.2,
}
SEGUNDOS_DOS_OUTROS = 1
COMPILADO = re.compile(r"__pycache__/([^/]+?)\.cpython-\d+\.pyc$")


def coberto(arquivo):
    arquivo = COMPILADO.sub(r"\1.py", arquivo)
    if arquivo.startswith("scripts/freios/"):
        return arquivo in DOS_FREIOS
    if arquivo.startswith(".github/"):
        return arquivo == ".github/workflows/freios.yml" or arquivo.startswith(".github/actions/")
    return not arquivo.startswith(NAO_COBRE)


def marcas(raiz=RAIZ):
    pedido = ["git", "-c", f"safe.directory={raiz}", "-c", "core.quotePath=false", "ls-tree", "-r", "HEAD"]
    feito = subprocess.run(pedido, cwd=raiz, capture_output=True, text=True, encoding="utf-8", check=True)
    linhas = [(linha.partition("\t")[2], linha) for linha in feito.stdout.splitlines()]
    return {
        job: hashlib.sha256("\n".join(linha for arquivo, linha in linhas if cobre(arquivo)).encode()).hexdigest()
        for job, cobre in (("navegador", coberto), ("robo", do_robo))
    }


def mudados(base, raiz=RAIZ):
    if not base:
        return []
    pedido = ["git", "-c", f"safe.directory={raiz}", "-c", "core.quotePath=false"]
    pedido += ["diff-tree", "-r", "--name-only", "--no-renames", "--merge-base", base, "HEAD"]
    feito = subprocess.run(pedido, cwd=raiz, capture_output=True, text=True, encoding="utf-8", check=False)
    if feito.returncode == 0:
        return feito.stdout.splitlines()
    motivo = feito.stderr.strip().partition("\n")[0]
    print(f"navegador: o git não leu o que a PR muda, então roda tudo: {motivo}", file=sys.stderr)
    return []


def do_robo(arquivo):
    return arquivo.startswith(DO_ROBO)


def precisa(arquivos, cobre=coberto):
    return not arquivos or any(map(cobre, arquivos))


def decidir(arquivos):
    saidas, avisos = [], []
    for job, cobre, nao_rodou in (
        ("navegador", coberto, "os testes do X NÃO rodaram"),
        ("robo", do_robo, "o robô do Facebook NÃO rodou"),
    ):
        roda = precisa(arquivos, cobre)
        motivo = f"nenhum dos {len(arquivos)} arquivos mudados está no que o job cobre (scripts/freios/navegador.py)"
        saidas.append(f"{job}={'sim' if roda else 'nao'}")
        avisos.append(f"{job}: vai rodar" if roda else f"{nao_rodou}: {motivo}")
    return "\n".join(saidas), "\n".join(avisos)


def pesos(testes):
    return {nome: SEGUNDOS.get(nome.rpartition(".")[2], SEGUNDOS_DOS_OUTROS) for nome in map(partes.modulo, testes)}


def da_parte(testes, qual, quantas):
    donos = partes.dividir(pesos(testes), quantas)
    return [teste for teste in testes if donos[partes.modulo(teste)] == qual - 1]


def tocados(evento, dados, raiz=RAIZ):
    if evento == "open":
        textos = [dados[0]]
    elif evento == "subprocess.Popen":
        textos = dados[1] if isinstance(dados[1], (list, tuple)) else [dados[1]]
    else:
        return set()
    inteiros = [os.path.abspath(os.fsdecode(t)) for t in textos if isinstance(t, (str, bytes, os.PathLike))]
    dentro = [t[len(f"{raiz}{os.sep}") :].replace(os.sep, "/") for t in inteiros if t.startswith(f"{raiz}{os.sep}")]
    return {t for t in dentro if not coberto(t)}


def conferir_o_que_abre(vistos):
    class OQueOsTestesAbrem(unittest.TestCase):
        def test_nada_que_a_lista_diz_nao_cobrir(self):
            self.assertEqual(
                sorted(vistos),
                [],
                f"{COMO_COBRIR}, em scripts/freios/navegador.py: mudar estes precisa rodar o navegador",
            )

    return OQueOsTestesAbrem("test_nada_que_a_lista_diz_nao_cobrir")


def load_tests(_carregador, _testes, _padrao):
    qual, quantas = partes.pedida(os.environ.get("PARTE", ""))
    vistos = set()
    sys.addaudithook(lambda evento, dados: vistos.update(tocados(evento, dados)))
    carregador = unittest.TestLoader()
    testes = list(partes.achatar(carregador.discover(str(RAIZ / PASTA), top_level_dir=str(RAIZ))))
    if carregador.errors:
        raise ImportError("\n".join(carregador.errors))
    meus = da_parte(testes, qual, quantas)
    if not meus:
        raise ValueError(f"a parte {qual} de {quantas} ficou sem nenhum teste")
    sys.stderr.write(f"navegador, parte {qual} de {quantas}: {len(meus)} dos {len(testes)} testes\n")
    suite = unittest.TestSuite(
        partes.Cronometrada(f"navegador {nome}", grupo) for nome, grupo in groupby(meus, partes.modulo)
    )
    suite.addTest(conferir_o_que_abre(vistos))
    return suite


def main(argumentos):
    if argumentos:
        print("a conferência roda com scripts.freios.aberturas", file=sys.stderr)
        return 1
    saida, aviso = decidir(mudados(os.environ.get("BASE", "")))
    print(saida)
    for job, marca in marcas().items():
        print(f"{job}_marca={marca}")
    print(aviso, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
