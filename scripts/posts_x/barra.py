import fcntl
import json
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path

_ATIVAS = ContextVar("notas_da_barra", default=None)


def configuracao(pasta):
    try:
        return json.loads((pasta / "barra.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _texto(valor):
    return isinstance(valor, str) and bool(valor.strip())


def _item_de_aviso(item):
    return isinstance(item, list) and len(item) == 2 and _texto(item[0]) and type(item[1]) is int


def _hora_com_fuso(hora):
    try:
        return datetime.fromisoformat(hora).tzinfo is not None
    except (TypeError, ValueError):
        return False


def _recibo(linha):
    if not isinstance(linha, dict):
        return False
    if linha.get("tipo") in ("entregue", "lida") and linha.keys() == {"tipo", "aviso", "hora"}:
        return _texto(linha["aviso"]) and _hora_com_fuso(linha["hora"])
    if linha.get("tipo") == "aviso" and linha.keys() == {"tipo", "id", "itens", "hora"}:
        itens = linha["itens"]
        return (
            _texto(linha["id"])
            and _hora_com_fuso(linha["hora"])
            and isinstance(itens, list)
            and bool(itens)
            and all(map(_item_de_aviso, itens))
        )
    return False


def _coordenada(valor):
    return type(valor) in (int, float) and -1 <= valor <= 2


def _alvo(ponto):
    if not isinstance(ponto, dict):
        return False
    versao = ponto.get("versao", "")
    if not isinstance(versao, str) or versao != versao.strip():
        return False
    onde, separador, sufixo = versao.partition("@")
    if separador and (not onde or onde != onde.strip() or not _texto(sufixo)):
        return False
    if not ponto.keys() & {"caminho", "x", "y"}:
        return bool(separador)
    caminho = ponto.get("caminho")
    return (
        isinstance(caminho, list)
        and 1 <= len(caminho) <= 8
        and all(map(_texto, caminho))
        and _coordenada(ponto.get("x"))
        and _coordenada(ponto.get("y"))
    )


def _pagina(nota):
    return nota["ponto"].get("versao", "").partition("@")[0]


def _validar(nota):
    if not isinstance(nota, dict) or not isinstance(nota.get("evento"), str) or not nota["evento"]:
        raise ValueError("evento da barra incompleto")
    if nota.get("tipo") not in ("nota", "apagar", "encerrar", "reabrir"):
        raise ValueError("ação da barra desconhecida")
    if nota["tipo"] == "nota":
        if not _alvo(nota.get("ponto")) or not isinstance(nota.get("texto"), str):
            raise ValueError("anotação da barra sem alvo ou texto")


def _ler(arquivo):
    fim = time.monotonic() + 0.1
    while True:
        try:
            fcntl.flock(arquivo, fcntl.LOCK_SH | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if time.monotonic() >= fim:
                raise
            time.sleep(0.005)
    ultimas = {}
    for linha in arquivo:
        nota = json.loads(linha)
        if _recibo(nota):
            continue
        _validar(nota)
        anterior = ultimas.get(nota["evento"])
        if nota["tipo"] == "nota" and anterior and anterior["tipo"] == "nota":
            if _pagina(anterior) != _pagina(nota):
                raise ValueError("edição mudou o alvo da barra")
        ultimas[nota["evento"]] = nota
    return [nota for nota in ultimas.values() if nota["tipo"] == "nota"]


@contextmanager
def conferir(pasta):
    atual = _ATIVAS.get()
    if atual and atual[0] == pasta:
        yield atual[1]
        return
    caminho = configuracao(pasta).get("notas")
    try:
        arquivo = Path(caminho).open(encoding="utf-8") if caminho else None
    except FileNotFoundError:
        arquivo = None
    try:
        notas = _ler(arquivo) if arquivo else []
        token = _ATIVAS.set((pasta, notas))
        try:
            yield notas
        finally:
            _ATIVAS.reset(token)
    finally:
        if arquivo:
            arquivo.close()
