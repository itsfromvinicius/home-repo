import json
from datetime import datetime, timezone
from pathlib import Path

crew = None


def fonte_do_ciclo(estado, host):
    if host != "pc":
        return json.loads((estado / f"_recursos-{host}.json").read_text(encoding="utf-8"))
    pc = estado / "_maquinas" / "pc"
    instante = json.loads((pc / "ficha.json").read_text(encoding="utf-8")).get("recursos_pc_at")
    if not instante:
        raise FileNotFoundError
    pasta = pc / "recursos"
    if pasta.is_symlink() or pasta.stat().st_mode & 0o077:
        raise PermissionError
    with crew.module("historico_recursos").privado(pasta / "_recursos-pc.json") as f:
        dados = json.load(f)
    if dados.get("at") != instante:
        raise FileNotFoundError
    validados = crew.module("crew_recursos_pc").validar(dados)
    if not validados:
        raise ValueError("medida inválida")
    return validados


def ciclo(estado):
    estado = Path(estado)
    base = estado / "_observabilidade"
    if base.is_symlink() or base.stat().st_mode & 0o077:
        raise PermissionError
    with (
        crew.module("historico_recursos").privado(base / "recursos.ativo"),
        crew.module("historico_recursos").privado(base / "chave") as arquivo,
    ):
        chave = arquivo.read(33)
    banco = crew.module("historico_recursos").Historico(base / "recursos", chave)
    banco.coletar(lambda host: fonte_do_ciclo(estado, host), datetime.now(timezone.utc))


def comando(a):
    recursos = crew.module("crew_recursos")
    retorno = recursos.comando(a)
    if recursos.aqui() != "vps":
        return retorno
    try:
        if (Path(crew.STATE) / "_observabilidade/recursos.ativo").is_file():
            ciclo(crew.STATE)
            retorno["historico"] = "ok"
    except (OSError, ValueError, TypeError, OverflowError, ImportError):
        retorno["historico"] = "erro"
    return retorno
