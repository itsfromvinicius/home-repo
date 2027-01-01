import json
import os
import sys
from pathlib import Path

AQUI = Path(__file__).parent
FLUXOS = (".github/workflows/", ".github/actions/")
COPIA = "/var/lib/fabrica-base"
JOBS_SEM_ESPERA = ("implement", "implement-pr")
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
    vedadas = () if ambiente.get("FLUXOS_ABERTOS") == "sim" else FLUXOS
    regras["deny"] = regras["deny"] + [f"Edit(//**/{vedada}**)" for vedada in vedadas]
    config["allowManagedPermissionRulesOnly"] = True
    config["sandbox"] = {"allowUnsandboxedCommands": False, "filesystem": {"denyWrite": existentes(ambiente)}}
    if ambiente.get("GITHUB_JOB") in JOBS_SEM_ESPERA:
        acao = {"type": "command", "command": f"python3 -I {COPIA}/scripts/fabrica/espera_de_comando.py"}
        config["hooks"] = {"PreToolUse": [{"matcher": "Bash|Monitor", "hooks": [acao]}]}
    return config


if __name__ == "__main__":
    modelo = json.loads((AQUI / "claude-gerenciado.json").read_text(encoding="utf-8"))
    json.dump(cercar(modelo, sys.argv[1:], os.environ), sys.stdout)
