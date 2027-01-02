import json
import shutil
import subprocess
import time
from pathlib import Path

from scripts.mutar import diff, processos

ESTADOS = {"killed": "morto", "survived": "vivo", "incompetent": "invalido"}
DE_BITS = {"BitOr", "BitAnd", "BitXor", "LShift", "RShift"}
DE_IDENTIDADE = {"Is", "IsNot"}
RUIDO = {"ReplaceBinaryOperator": DE_BITS, "ReplaceComparisonOperator": DE_IDENTIDADE}


def _programa():
    return shutil.which("cosmic-ray") or "cosmic-ray"


def _cosmic(copia, *args):
    subprocess.run([_programa(), *args], cwd=copia, check=True)


def configuracao(arquivo, comando, limite_s):
    return (
        "[cosmic-ray]\n"
        f"module-path = {json.dumps(arquivo)}\n"
        f"timeout = {limite_s}\n"
        "excluded-modules = []\n"
        f"test-command = {json.dumps(comando)}\n"
        '[cosmic-ray.distributor]\nname = "local"\n'
    )


def toca(mutacao, linhas):
    return not linhas.isdisjoint(range(mutacao.start_pos[0], mutacao.end_pos[0] + 1))


def ruido(operador):
    familia, _, troca = operador.rpartition("/")[2].partition("_")
    de, _, para = troca.partition("_")
    trocas = RUIDO.get(familia, set())
    return familia == "ExceptionReplacer" or (para in trocas and de not in trocas)


def _fica(item, linhas, so):
    return any(
        toca(m, linhas) and not ruido(m.operator_name) and (so is None or (m.operator_name, m.occurrence) in so)
        for m in item.mutations
    )


def _descartar(banco, linhas, so=None):
    from cosmic_ray.work_item import WorkerOutcome, WorkResult

    itens = list(banco.work_items)
    fora = [i.job_id for i in itens if not _fica(i, linhas, so)]
    if fora:
        banco.set_multiple_results(
            fora, WorkResult(worker_outcome=WorkerOutcome.SKIPPED, output="fora das linhas mudadas ou troca de ruído")
        )
    return len(itens), {item.job_id: item.mutations[0] for item in itens if item.job_id not in set(fora)}


def _lugar(spec):
    extras = getattr(spec, "operator_args", None), getattr(spec, "occurrence", 0)
    return spec.start_pos, spec.operator_name, str(extras[0]), extras[1]


def _so_desta_maquina(banco, ficam, fatia):
    from cosmic_ray.work_item import WorkerOutcome, WorkResult

    jobs = sorted(ficam, key=lambda job: (_lugar(ficam[job]), job))
    primeira, quantas = fatia
    alheios = [job for n, job in enumerate(jobs) if n % quantas != primeira]
    if alheios:
        banco.set_multiple_results(alheios, WorkResult(worker_outcome=WorkerOutcome.SKIPPED, output="de outra máquina"))
    return jobs[primeira::quantas]


def trecho_do_diff(texto):
    tirada, posta = [], []
    for linha in (texto or "").splitlines():
        if linha.startswith("-") and not linha.startswith("---"):
            tirada.append(linha[1:].strip())
        elif linha.startswith("+") and not linha.startswith("+++"):
            posta.append(linha[1:].strip())
    return " ".join(tirada), " ".join(posta)


def _mutante(arquivo, spec, resultado):
    codigo, mutacao = trecho_do_diff(resultado.diff if resultado else "")
    desfecho = resultado.test_outcome if resultado else None
    estado = ESTADOS.get(getattr(desfecho, "value", None), "nao_rodado")
    mutante = {
        "arquivo": arquivo,
        "id": [spec.operator_name, spec.occurrence],
        "linha": spec.start_pos[0],
        "operador": spec.operator_name,
        "codigo": codigo,
        "mutacao": mutacao,
        "estado": estado,
    }
    if estado == "morto" and getattr(resultado, "output", None) == "timeout":
        mutante["por_tempo"] = True
    return mutante


def fatias(jobs, quantas):
    return [jobs[i::quantas] for i in range(min(quantas, len(jobs)))]


def _resultados(sessao, fatia):
    from cosmic_ray.work_db import WorkDB, use_db

    with use_db(sessao, WorkDB.Mode.open) as banco:
        todos = dict(banco.results)
    return {job: todos[job] for job in fatia if job in todos}


def _repartir(sessao, jobs, quantas):
    from cosmic_ray.work_db import WorkDB, use_db
    from cosmic_ray.work_item import WorkerOutcome, WorkResult

    partes = []
    for numero, fatia in enumerate(fatias(jobs, quantas)):
        parte = sessao.with_name(f"{sessao.stem}-{numero}.sqlite")
        shutil.copyfile(sessao, parte)
        alheios = [job for job in jobs if job not in set(fatia)]
        if alheios:
            with use_db(parte, WorkDB.Mode.open) as banco:
                banco.set_multiple_results(
                    alheios, WorkResult(worker_outcome=WorkerOutcome.SKIPPED, output="de outra fatia")
                )
        partes.append((parte, fatia))
    return partes


def _andamento(pedido, partes, inicio):
    feitos = vivos = 0
    for parte, fatia in partes:
        try:
            resultados = _resultados(parte, fatia).values()
        except Exception:  # noqa: BLE001
            continue
        feitos += len(resultados)
        vivos += sum(getattr(r.test_outcome, "value", None) == "survived" for r in resultados)
    total = sum(len(fatia) for _, fatia in partes)
    gasto = time.monotonic() - inicio
    pedido.avisar(f"andamento: {pedido.arquivo}: {feitos}/{total} mutantes, {vivos} vivos, {gasto:.0f} s")


def _recriar(fonte, spec):
    from cosmic_ray.mutating import mutate_code
    from cosmic_ray.plugins import get_operator

    operador = get_operator(spec.operator_name)(**getattr(spec, "operator_args", {}))
    return mutate_code(fonte, operador, spec.occurrence)


def _repor_pendente(pedido, copia, pendentes):
    alvo = copia / pedido.arquivo
    original = Path(pedido.raiz, pedido.arquivo)
    sobra = alvo.read_bytes()
    if sobra == original.read_bytes():
        return
    estado = diff.git(copia, "status", "--porcelain", "--ignored", "-z")
    if estado != f" M {pedido.arquivo}\0" or sobra != (copia / ".git/mutar-em-teste").read_bytes():
        return
    fonte = original.read_text(encoding="utf-8")
    for spec in pendentes:
        codigo = _recriar(fonte, spec)
        if codigo is not None and codigo.encode() == sobra:
            alvo.write_bytes(original.read_bytes())
            return


def _executar(pedido, sessao, ficam, jobs):
    cfg = sessao.with_suffix(".toml")
    copias = pedido.copias or (pedido.copia,)
    partes = _repartir(sessao, jobs, len(copias))
    tarefas = [([_programa(), "exec", str(cfg), str(parte)], copia) for (parte, _), copia in zip(partes, copias)]
    inicio = time.monotonic()
    pedido.avisar(f"andamento: {pedido.arquivo}: {len(jobs)} mutantes em {len(tarefas)} processos")
    feitos = processos.rodar_motores(tarefas, pedido.fim, lambda: _andamento(pedido, partes, inicio))
    _andamento(pedido, partes, inicio)
    resultados = {}
    for numero, ((parte, fatia), feito) in enumerate(zip(partes, feitos), 1):
        resultados |= _resultados(parte, fatia)
        if feito.codigo is None and time.monotonic() >= pedido.fim:
            pendentes = [ficam[job] for job in fatia if job not in resultados]
            _repor_pendente(pedido, copias[numero - 1], pendentes)
        if feito.codigo:
            fim = "\n".join(feito.saida.splitlines()[-10:])
            pedido.problemas.append(
                f"o processo {numero} do cosmic-ray morreu em {pedido.arquivo} (código {feito.codigo}):\n{fim}"
            )
    return resultados


def mutar(pedido):
    from cosmic_ray.work_db import WorkDB, use_db

    copia, arquivo = pedido.copia, pedido.arquivo
    pasta = Path(copia).parent
    nome = f"cosmic-{Path(copia).name}"
    cfg, sessao = pasta / f"{nome}.toml", pasta / f"{nome}.sqlite"
    sessao.unlink(missing_ok=True)
    cfg.write_text(configuracao(arquivo, pedido.comando, pedido.limite_s), encoding="utf-8")
    _cosmic(copia, "init", str(cfg), str(sessao))
    with use_db(sessao, WorkDB.Mode.open) as banco:
        total, ficam = _descartar(banco, pedido.linhas, pedido.so)
        jobs = _so_desta_maquina(banco, ficam, pedido.fatia if pedido.so is None else (0, 1))
    resultados = _executar(pedido, sessao, ficam, jobs) if jobs and time.monotonic() < pedido.fim else {}
    return total, [_mutante(arquivo, spec, resultados.get(job)) for job, spec in ficam.items() if job in jobs]
