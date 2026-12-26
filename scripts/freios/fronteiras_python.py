import os
import re
import shutil
import subprocess
from pathlib import Path

from scripts.freios.fronteiras_mapa import escondidos, modulos_python, nome_python

COMANDO = "lint-imports"
SEPARADOR = "\n    "
QUEBRA = re.compile(r"^-?\s*(scripts\.\S+) -> (scripts\.\S+) \(l\.(\d+)")
SOBRA = re.compile(r"No matches for ignored import (\S+) -> (\S+?)\.?$")
PAI_DO_CICLO = re.compile(r"^No cycles are allowed in (\S+?)\.$")
ELO = re.compile(r"^- (\.\S+) -> (\.\S+) \(\d+ imports?\)")
CICLOS = "ciclos"


def _contrato(ident, tipo, campos):
    linhas = [
        f"[importlinter:contract:{ident}]",
        f"name={ident}",
        f"type={tipo}",
        "unmatched_ignore_imports_alerting=warn",
    ]
    linhas += [f"{nome}={SEPARADOR}{SEPARADOR.join(valores)}" for nome, valores in campos.items() if valores]
    return "\n".join(linhas)


def _do_modulo(modulo, conhecidas):
    dentro = [nome_python(c) for c in escondidos(modulo)]
    ignorar = [linha for linha in conhecidas if linha.split(" -> ")[1] in dentro]
    donos = [nome_python(c) for c in modulo.arquivos if not c.endswith("__init__.py")]
    return _contrato(
        modulo.pasta, "protected", {"protected_modules": dentro, "allowed_importers": donos, "ignore_imports": ignorar}
    )


def configuracao(modulos, conhecidas):
    partes = ["[importlinter]\nroot_package=scripts"]
    partes += [_do_modulo(m, conhecidas["entrada"]) for m in modulos.values() if escondidos(m)]
    partes.append(
        _contrato(CICLOS, "acyclic_siblings", {"ancestors": ["scripts"], "ignore_imports": conhecidas["ciclo"]})
    )
    return "\n\n".join(partes) + "\n"


def ler_saida(texto):
    quebras, sobras, elos, pai = [], [], [], ""
    for linha in (bruta.strip() for bruta in texto.splitlines()):
        if achado := QUEBRA.match(linha):
            quebras.append((achado[1], achado[2], int(achado[3])))
        elif achado := SOBRA.search(linha):
            sobras.append(f"{achado[1]} -> {achado[2]}")
        elif achado := PAI_DO_CICLO.match(linha):
            pai = achado[1]
        elif pai and (achado := ELO.match(linha)):
            elos.append((pai + achado[1], pai + achado[2]))
    return quebras, sobras, elos


def executavel():
    return shutil.which(COMANDO)


def rodar(raiz, caminhos, listas, pasta):
    dona, proposta = listas
    modulos = modulos_python(caminhos, {**dona, "entradas": proposta["entradas"]})
    arquivo = Path(pasta) / "fronteiras.ini"
    arquivo.write_text(configuracao(modulos, dona["toleradas"]), encoding="utf-8")
    ambiente = {
        **os.environ,
        "PYTHONPATH": str(raiz),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUTF8": "1",
        "COLUMNS": "400",
    }
    resposta = subprocess.run(
        [executavel(), "--no-cache", "--no-logo", str(arquivo)],
        cwd=raiz,
        env=ambiente,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return modulos, resposta
