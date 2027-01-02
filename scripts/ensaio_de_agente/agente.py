import json
import subprocess
import tempfile
from dataclasses import dataclass

CREDENCIAIS = ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY")
PASSAM = (
    *CREDENCIAIS,
    "ANTHROPIC_BASE_URL",
    "PATH",
    "PATHEXT",
    "SystemRoot",
    "TMPDIR",
    "TEMP",
    "TMP",
    "LANG",
    "LC_ALL",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "NO_PROXY",
    "SSL_CERT_FILE",
    "NODE_EXTRA_CA_CERTS",
)
TOKENS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")
TEMPO = 300


@dataclass
class Resposta:
    texto: str = ""
    custo: float | None = None
    tokens: int | None = None
    erro: str = ""
    chamou: bool = True


def comando_de(modelo, esforco):
    comando = [
        "claude",
        "-p",
        "--model",
        modelo,
        "--tools",
        "",
        "--safe-mode",
        "--strict-mcp-config",
        "--no-session-persistence",
        "--output-format",
        "json",
    ]
    return comando + (["--effort", esforco] if esforco else [])


def ler(saida, codigo):
    try:
        lido = json.loads(saida)
        texto = lido.get("result") or ""
    except (ValueError, AttributeError):
        return Resposta(erro=f"o claude saiu com {codigo} sem um resultado legível")
    uso = lido.get("usage") or {}
    tokens = sum(uso[nome] for nome in TOKENS) if all(nome in uso for nome in TOKENS) else None
    erro = (texto or lido.get("subtype") or "erro sem texto") if lido.get("is_error") or codigo else ""
    return Resposta(texto, lido.get("total_cost_usd") or None, tokens, erro[:300])


def chamar(pedido, um, ambiente, rodar=subprocess.run):
    if not any(ambiente.get(nome) for nome in CREDENCIAIS):
        return Resposta(erro=f"falta a credencial do modelo: defina {' ou '.join(CREDENCIAIS)}", chamou=False)
    with tempfile.TemporaryDirectory(prefix="ensaio-de-agente-") as casa:
        env = {nome: ambiente[nome] for nome in PASSAM if nome in ambiente}
        env.update(HOME=casa, USERPROFILE=casa, CLAUDE_CONFIG_DIR=casa, CLAUDE_CODE_SUBPROCESS_ENV_SCRUB="1")
        try:
            feito = rodar(
                comando_de(um["modelo"], um.get("esforco")),
                input=pedido,
                cwd=casa,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=TEMPO,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as erro:
            return Resposta(erro=f"o claude não respondeu: {type(erro).__name__}")
    return ler(feito.stdout, feito.returncode)
