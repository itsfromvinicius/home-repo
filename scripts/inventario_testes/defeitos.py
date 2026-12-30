import json
import os
import shutil
import site
import subprocess
import sys
import tempfile
import time
from pathlib import Path

LISTA = Path(__file__).with_name("defeitos.json")
LIMITE_S = 300


def carregar(caminho=LISTA):
    return json.loads(Path(caminho).read_text(encoding="utf-8"))


def _sem_git():
    return {nome: valor for nome, valor in os.environ.items() if not nome.startswith("GIT_")}


def copiar(raiz, destino):
    saida = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=raiz,
        env=_sem_git(),
        capture_output=True,
        check=True,
    ).stdout.decode("utf-8")
    for nome in filter(None, saida.split("\0")):
        origem = Path(raiz) / nome
        if origem.is_file() and not origem.is_symlink():
            (destino / nome).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(origem, destino / nome)


def _ambiente(casa):
    ambiente = _sem_git()
    ambiente.update(
        HOME=str(casa),
        USERPROFILE=str(casa),
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONUSERBASE=site.getuserbase(),
    )
    return ambiente


def _rodar(copia, casa, modulos):
    resultado = casa / "resultado.json"
    resultado.unlink(missing_ok=True)
    inicio = time.perf_counter()
    try:
        subprocess.run(
            [sys.executable, "-m", "scripts.inventario_testes.executa", str(resultado), *modulos],
            cwd=copia,
            env=_ambiente(casa),
            capture_output=True,
            check=False,
            timeout=LIMITE_S,
        )
        visto = json.loads(resultado.read_text(encoding="utf-8"))
    except (subprocess.TimeoutExpired, OSError, ValueError):
        visto = None
    return visto, round(time.perf_counter() - inicio, 2)


def veredito(controle, base, com_defeito):
    if base is None or com_defeito is None:
        return "sem medida: a execução não terminou", []
    if controle not in base["rodados"] or controle in base["falhas"] + base["pulados"]:
        return "sem medida: o controle não passa sem o defeito", []
    pulou_ou_nao_rodou = controle not in com_defeito["rodados"] or controle in com_defeito["pulados"]
    if pulou_ou_nao_rodou and controle not in com_defeito["falhas"]:
        return "sem medida: o controle não roda com o defeito", []
    novas = set(com_defeito["falhas"]) - set(base["falhas"])
    outros = sorted(novas - {controle})
    if controle in novas:
        return (f"o controle e mais {len(outros)} pegam" if outros else "só o controle pega"), outros
    frase = f"o controle não pega; outros {len(outros)} pegam" if outros else "ninguém pega nos módulos rodados"
    return frase, outros


def _plantar(copia, casa, defeito):
    alvo = copia / defeito["arquivo"]
    original = alvo.read_bytes() if alvo.is_file() else b""
    de = defeito["de"].encode()
    if original.count(de) != 1:
        return {"veredito": "sem medida: o trecho do defeito mudou, atualize a lista", "outros": [], "segundos": 0}
    base, antes = _rodar(copia, casa, defeito["modulos"])
    try:
        alvo.write_bytes(original.replace(de, defeito["para"].encode()))
        com_defeito, depois = _rodar(copia, casa, defeito["modulos"])
    finally:
        alvo.write_bytes(original)
    frase, outros = veredito(defeito["controle"], base, com_defeito)
    return {"veredito": frase, "outros": outros, "segundos": round(antes + depois, 2)}


def medir(raiz, lista):
    inicio = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="inventario-") as pasta:
        copia, casa = Path(pasta) / "copia", Path(pasta) / "casa"
        copia.mkdir()
        casa.mkdir()
        copiar(raiz, copia)
        medidos = [
            {chave: d[chave] for chave in ("nome", "controle", "modulos")} | _plantar(copia, casa, d) for d in lista
        ]
    return dict(medidos=medidos, total_s=round(time.perf_counter() - inicio, 2))
