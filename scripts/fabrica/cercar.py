import json
import os
import sys
from pathlib import Path

AQUI = Path(__file__).parent
FORA_DO_ALCANCE = (*json.loads((AQUI / "pastas_vedadas.json").read_text(encoding="utf-8")), ".claude/")
SO_FLUXOS = (".github/workflows/", ".github/actions/")
COPIA = "/var/lib/fabrica-base"
USADAS_DEPOIS_PELO_JOB = (
    ("RUNNER_TEMP", "_runner_file_commands"),
    ("RUNNER_TEMP", "fabrica"),
    ("RUNNER_TOOL_CACHE", "."),
    ("RUNNER_WORKSPACE", "../_actions"),
    ("HOME", ".local"),
)


def existentes(ambiente):
    caminhos = (os.path.join(ambiente[nome], resto) for nome, resto in USADAS_DEPOIS_PELO_JOB if ambiente.get(nome))
    return [str(Path(caminho).resolve()) for caminho in (*caminhos, COPIA) if os.path.isdir(caminho)]


def cercar(config, pastas, ambiente):
    regras = config["permissions"]
    livres = [regra for regra in regras["allow"] if regra not in ("Edit", "Write")]
    regras["allow"] = livres + [f"Edit(/{Path(pasta).resolve()}/**)" for pasta in pastas] + ["Edit(//tmp/**)"]
    vedadas = SO_FLUXOS if ambiente.get("CONSERTO_DE_PR") == "sim" else FORA_DO_ALCANCE
    regras["deny"] = regras["deny"] + [f"Edit(//**/{vedada}**)" for vedada in vedadas]
    config["allowManagedPermissionRulesOnly"] = True
    config["sandbox"] = {"allowUnsandboxedCommands": False, "filesystem": {"denyWrite": existentes(ambiente)}}
    return config


if __name__ == "__main__":
    modelo = json.loads((AQUI / "claude-gerenciado.json").read_text(encoding="utf-8"))
    json.dump(cercar(modelo, sys.argv[1:], os.environ), sys.stdout)
