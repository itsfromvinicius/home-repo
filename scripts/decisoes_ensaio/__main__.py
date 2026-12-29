import argparse
import glob
import importlib
import json
import os
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
PASTA = os.path.join("~", ".cache", "ensaio-decisoes")
MARCA = "e-do-ensaio"
USO = """Ensaio da página de Decisões com perguntas reais de issues. Roda em estado próprio e não
entrega resposta a chief, agente nem GitHub (docs/decisoes.md)."""


def carregar_crew(pasta):
    os.environ["CREW_STATE_DIR"] = os.environ["TIME_STATE_DIR"] = pasta
    crew = importlib.import_module("scripts.crew")
    if crew.STATE != pasta:
        raise SystemExit("o ensaio recusa rodar no estado de verdade: %s" % crew.STATE)
    if os.path.isdir(pasta) and os.listdir(pasta) and not os.path.exists(os.path.join(pasta, MARCA)):
        raise SystemExit("%s já tem arquivos que não são do ensaio; use --pasta com uma pasta nova" % pasta)
    return crew


def marcar_pasta(pasta):
    os.makedirs(pasta, exist_ok=True)
    with open(os.path.join(pasta, MARCA), "a", encoding="utf-8"):
        pass


def semear(crew, perguntas):
    marcar_pasta(crew.STATE)
    slide, decisoes = crew.module("crew_slide"), crew.module("crew_decisoes")
    ja = crew.decisions()
    for numero, caminho in enumerate(sorted(glob.glob(os.path.join(perguntas, "*.json"))), 1):
        ident = "D%d" % numero
        if ident in ja:
            continue
        pedido = slide.preparar(caminho)
        agora = crew.now()
        fixos = dict(id=ident, at=agora, worker="chief", repo="home-repo", para="dono", status="open")
        decisoes.gravar(dict(pedido, question=pedido["titulo"], reaberta_at=agora, **fixos))
    return sorted(crew.decisions())


def respostas(crew):
    notas = crew.module("crew_notas")
    todas = notas.ler()
    return [
        dict(
            pergunta=d["titulo"],
            resposta=d.get("answer"),
            quando=d.get("answered_at"),
            nao_sei=bool(d.get("nao_sei_at")),
            notas=[n["texto"] for n in notas.da_decisao(todas, d["id"])],
        )
        for d in crew.decisions().values()
    ]


def argumentos(argv):
    p = argparse.ArgumentParser(prog="python -m scripts.decisoes_ensaio", description=USO)
    p.add_argument("--origem", action="append", help="address the page opens from (repeatable)")
    p.add_argument("--porta", type=int, default=8458)
    p.add_argument("--pasta", default=PASTA, help="state folder of the rehearsal")
    p.add_argument("--perguntas", default=AQUI, help="folder with one slide JSON per question")
    p.add_argument("--respostas", action="store_true", help="print what was answered and leave")
    return p.parse_args(argv)


def montar(crew, a):
    semear(crew, a.perguntas)
    origens = a.origem or ["http://127.0.0.1:%d" % a.porta]
    servidor = crew.module("crew_decisoes_servidor").montar(a.porta, origens)
    servidor.extra = importlib.import_module("scripts.decisoes_ensaio.historico").atendente(crew)
    return servidor


def main(argv=None):
    a = argumentos(argv)
    crew = carregar_crew(os.path.abspath(os.path.expanduser(a.pasta)))
    try:
        if a.respostas:
            print(json.dumps(respostas(crew), ensure_ascii=False, indent=2))
            return 0
        servidor = montar(crew, a)
    except crew.Fail as e:
        print(e.error, file=sys.stderr)
        return 1
    print("ensaio em %s (Ctrl+C encerra)" % ", ".join(sorted(servidor.origens)), flush=True)
    servidor.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
