import argparse
import datetime
import json
import os
import shlex
import subprocess
import sys
import tempfile
import threading
import time

try:
    from scripts import agy_contas
except ModuleNotFoundError:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import agy_contas

Fail = None
crew = None

PREFIXO = "agy/"
TENTATIVAS = 3
ERRO_PASSAGEIRO = "invalid model selection"
BATIDA = 30


class SemPreservar(Exception):
    pass


def eh_agy(modelo):
    return modelo.startswith(PREFIXO)


def pedido_do_worker(meta, contexto):
    resultado = crew.BRIEF.split("## O que mudou\n", 1)[1].split("\n## ", 1)[0]
    return (
        "# Pedido\n\n%s\n%s\n## Pronto quando\n\n%s\n\nTrabalhe em %s. Sua última mensagem é o relatório final: %s\n"
        % (meta["request"], contexto, meta["done_when"], meta["worktree"], resultado)
    )


def comando(meta):
    pasta = os.path.dirname(meta["state_file"])
    caminhos = [
        sys.executable,
        os.path.abspath(__file__),
        meta["state_file"],
        pasta,
        meta["worktree"],
        os.path.join(pasta, "pedido.md"),
    ]
    interpretador, script, estado_, pasta_, worktree, pedido = (shlex.quote(crew.posix(c)) for c in caminhos)
    return "%s %s --estado %s --pasta %s --worktree %s --modelo %s --pedido %s" % (
        interpretador,
        script,
        estado_,
        pasta_,
        worktree,
        shlex.quote(meta["model"][len(PREFIXO) :]),
        pedido,
    )


def subir(meta, contexto, espera):
    pasta = os.path.dirname(meta["state_file"])
    crew.write_text(os.path.join(pasta, "pedido.md"), pedido_do_worker(meta, contexto))
    pane = crew.module("crew_retomada").abrir_painel(meta, comando(meta))
    prazo = time.time() + espera
    while crew.file_state(meta["state_file"]).get("state") != "working":
        if time.time() > prazo:
            raise Fail("agent", "o agy não começou em %ds" % espera)
        time.sleep(1)
    return pane


def agora():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def gravar(caminho, texto):
    pasta = os.path.dirname(caminho)
    fd, temp = tempfile.mkstemp(dir=pasta)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(texto)
    os.replace(temp, caminho)


def estado(caminho, nome, turnos, pid=None):
    gravar(caminho, json.dumps(dict(state=nome, turns=turnos, at=agora(), beat=agora(), pid=pid, outcome=None)))


def registrar_linhas(linhas, saida, args):
    for linha in linhas:
        saida.write(linha)
        saida.flush()
        print(linha.rstrip()[:300], flush=True)
        estado(args.estado, "working", 0, os.getpid())
        yield linha


def uma_vez(args, saida, casa):
    argv = [
        os.path.join(casa, "bin", "agy"),
        "-p",
        "Leia o arquivo %s e siga-o." % args.pedido,
        "--model",
        args.modelo,
        "--dangerously-skip-permissions",
        "--add-dir",
        args.worktree,
        "--output-format",
        "stream-json",
    ]
    proc = subprocess.Popen(
        argv,
        cwd=args.worktree,
        env=agy_contas.ambiente(casa),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
    )
    with proc:
        return agy_contas.ler_saida(registrar_linhas(proc.stdout, saida, args))


def texto_do_relatorio(final):
    corpo = ((final or {}).get("result") or {}).get("response")
    return (
        corpo
        if isinstance(corpo, str) and corpo.strip()
        else "O agy terminou sem uma resposta final legível; veja saida.jsonl nesta pasta.\n"
    )


def marca_do_arquivo(caminho):
    try:
        dados = os.stat(caminho)
    except FileNotFoundError:
        return None
    return dados.st_ino, dados.st_mtime_ns, dados.st_size


def guardar_documento(relatorio, antes, guardados):
    if marca_do_arquivo(relatorio) in (None, antes):
        return
    destino = os.path.join(os.path.dirname(relatorio), "report-worker-%d.md" % time.time_ns())
    try:
        os.rename(relatorio, destino)
    except OSError as erro:
        raise SemPreservar("não consegui preservar %s: %s" % (relatorio, erro)) from erro
    guardados.append(destino)


def turno_interrompido(caminho):
    try:
        with open(caminho, encoding="utf-8") as f:
            return json.load(f).get("state") == "working"
    except FileNotFoundError:
        return False


def citar(texto, guardados):
    if not guardados:
        return texto
    caminhos = "\n".join(guardados)
    return "%s\n\nDocumento do worker preservado à parte, fora deste relatório:\n%s\n" % (texto.rstrip("\n"), caminhos)


def passageiro(final):
    resultado = (final or {}).get("result") or {}
    return resultado.get("status") == "ERROR" and ERRO_PASSAGEIRO in json.dumps(resultado)


def bater(args, parar):
    while not parar.wait(BATIDA):
        estado(args.estado, "working", 0, os.getpid())


def tentar_ate_responder(args, depois_de_cada):
    def tentativa(casa):
        resultado = uma_vez(args, saida, casa)
        depois_de_cada()
        return resultado

    codigo = 0
    final = None
    with open(os.path.join(args.pasta, "saida.jsonl"), "a", encoding="utf-8") as saida:
        for _ in range(TENTATIVAS):
            try:
                final = agy_contas.executar(tentativa)
            except agy_contas.SemCota as erro:
                codigo = 3
                final = {"result": {"response": str(erro)}}
            if not passageiro(final):
                break
    return codigo, final


def relatar(args, interrompido):
    relatorio = os.path.join(args.pasta, "report.md")
    guardados = []
    try:
        if interrompido:
            guardar_documento(relatorio, None, guardados)
        antes = marca_do_arquivo(relatorio)
        codigo, final = tentar_ate_responder(args, lambda: guardar_documento(relatorio, antes, guardados))
    except SemPreservar as erro:
        print(erro, flush=True)
        return 4
    gravar(relatorio, citar(texto_do_relatorio(final), guardados))
    return codigo


def rodar(args):
    interrompido = turno_interrompido(args.estado)
    estado(args.estado, "working", 0, os.getpid())
    parar = threading.Event()
    batedor = threading.Thread(target=bater, args=(args, parar), daemon=True)
    batedor.start()
    codigo = relatar(args, interrompido)
    parar.set()
    batedor.join()
    estado(args.estado, "idle", 1)
    return codigo


def main(argv=None):
    p = argparse.ArgumentParser()
    for nome in ("estado", "pasta", "worktree", "modelo", "pedido"):
        p.add_argument("--" + nome, required=True)
    return rodar(p.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
