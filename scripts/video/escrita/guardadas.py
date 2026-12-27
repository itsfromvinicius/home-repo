import hashlib
import json
import os
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from scripts.coletor import guarda
from scripts.video.escrita import vaga

RESPOSTAS, RODADAS = "respostas", "rodadas"
VOLTAS = 1


def selo(*partes):
    return hashlib.sha256(json.dumps(partes, ensure_ascii=False).encode()).hexdigest()


def _pasta(tipo):
    return guarda.pasta_privada(Path(os.environ.get(vaga.VARIAVEL) or vaga.CASA) / tipo)


def responder(chave, pedir, vale):
    pasta = _pasta(RESPOSTAS) / chave
    with guarda.tranca(pasta):
        guardada = pasta / "resposta.txt"
        if guardada.is_file():
            resposta = guardada.read_text(encoding="utf-8")
            if vale(resposta):
                return resposta, True
        resposta = pedir()
        if vale(resposta):
            guarda.trocar(guardada, resposta)
        return resposta, False


class Caso:
    def __init__(self, arquivo, texto, devolvido=""):
        self.arquivo = arquivo
        self.todas = json.loads(self.arquivo.read_text(encoding="utf-8")) if self.arquivo.is_file() else []
        corte = guarda.momento(devolvido) if devolvido else None
        self.desta_vez = [r for r in self.todas if corte is None or guarda.momento(r["quando"]) > corte]
        self.texto = selo(texto)
        self.atual = next((r for r in self.desta_vez if r["texto"] == self.texto), None)

    @property
    def no_teto(self):
        return self.atual is None and len(self.desta_vez) > VOLTAS

    @property
    def na_volta(self):
        return bool(self.desta_vez) and self.desta_vez[0] is not self.atual

    def reprovados(self):
        ultimos = {}
        for rodada in self.desta_vez:
            ultimos |= rodada["lados"]
        return [lado for lado, passou in ultimos.items() if not passou]

    def pula(self, lado):
        return self.na_volta and self.desta_vez[0]["lados"].get(lado) is True

    def anotar(self, lados, pedidos):
        if not lados:
            return
        if self.atual is None:
            self.atual = {"quando": datetime.now().astimezone().isoformat(), "texto": self.texto, "lados": {}, "pedidos": 0}
            self.todas.append(self.atual)
            self.desta_vez.append(self.atual)
        self.atual["lados"] |= lados
        self.atual["pedidos"] += pedidos
        guarda.trocar(self.arquivo, json.dumps(self.todas, ensure_ascii=False, indent=1))


@contextmanager
def caso(post, texto, devolvido):
    pasta = _pasta(RODADAS) / selo(post)[:16]
    with guarda.tranca(pasta):
        yield Caso(pasta / "rodadas.json", texto, devolvido())
