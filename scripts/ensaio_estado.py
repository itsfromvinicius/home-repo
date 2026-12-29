import importlib
import os

MARCA = "e-do-ensaio"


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
