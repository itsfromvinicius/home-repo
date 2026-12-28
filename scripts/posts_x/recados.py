import argparse
import fcntl
import json
import math
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

from scripts.coletor import guarda
from scripts.posts_x import fila, problemas, revisar
from scripts.posts_x.recebidos import PASTA, chave

CREW = Path.home() / "home-repo/scripts/crew.py"
COTAS = Path.home() / ".local/share/crew/agy-cotas"
RECUSA_VALE = 20 * 60
DO_ESCRITOR = ("recusar", "recuperar", "editar", "salvar", "novos")
DEMORA = timedelta(minutes=15)
TENTATIVAS = 3
PEDE_O_DONO = re.compile(r"não sei|dúvida|pela metade|\b[1-9]\d* de \d+ no ar", re.IGNORECASE)
CALADAS = ("agendar", "tirar", "agora", "mao", "postei", "caminho", "aprovar", "recusar", "recuperar")
SAIU = re.compile(r"o dono mandou POSTAR AGORA \S+ (pelo ROBÔ da VPS|\(publicado\)|(pela API|pelo robô)\. Saiu\.)")
VIVOS = ("starting", "working", "idle", "blocked", "done")
O_QUE_FAZER = (
    "Refaça pela nota, sem perguntar ao chief: Neon reescreve, check VOLTA confere, versão nova no app. "
    "Não aprove nem agende por ele. Os dados estão em revisar/posts.json."
)
NOMES = {
    "recusar": "RECUSOU",
    "recuperar": "RECUPEROU",
    "editar": "MUDOU ELE MESMO o texto ou a imagem de",
    "salvar": "MUDOU ELE MESMO o texto ou a imagem de",
    "novos": "PEDIU POSTS NOVOS",
    "agendar": "AGENDOU",
    "agora": "MANDOU POSTAR AGORA",
    "tirar": "TIROU DA AGENDA",
    "mao": "vai postar À MÃO",
    "postei": "disse que JÁ POSTOU",
    "caminho": "trocou o CAMINHO de",
    "aprovar": "APROVOU",
}


def _crew(*argumentos):
    comando = [sys.executable, str(CREW), *argumentos]
    try:
        feito = subprocess.run(comando, capture_output=True, text=True, timeout=60, check=False)
        return json.loads(feito.stdout) if feito.returncode == 0 else {}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {}


def vivo(nome):
    meta = CREW.parents[1] / "state/crew" / nome / "meta.json"
    try:
        fechado = json.loads(meta.read_text(encoding="utf-8")).get("closed")
    except (OSError, ValueError):
        return False
    return not fechado and _crew("read", nome, "--lines", "1").get("state") in VIVOS


def aceita_urgente():
    comando = [sys.executable, str(CREW), "tell", "--help"]
    try:
        return "--urgente" in subprocess.run(comando, capture_output=True, text=True, timeout=60, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return False


def mandar(nome, mensagem, urgente=False):
    marca = ["--urgente"] if urgente and aceita_urgente() else []
    resposta = _crew("tell", nome, mensagem, *marca)
    return bool(resposta.get("ok") or resposta.get("guardado"))


def _notas(dados):
    for post in dados["posts"]:
        for nota in post["comentarios"]:
            trecho = f" em «{nota['trecho']}»" if nota.get("trecho") else ""
            ponto = f" no ponto {nota['x']}%, {nota['y']}%" if nota.get("x") is not None else ""
            onde = f"versão {nota.get('versao')}, {nota.get('alvo')}{trecho}{ponto}"
            frase = f"PEDIU MUDANÇA em {post['id']} ({onde}): «{nota['comentario']}»"
            yield {
                "chave": chave(post, nota),
                "quando": nota["quando"],
                "papel": "escritor",
                "post": post["id"],
                "frase": frase,
            }


def _do_dono(linha):
    acao = str(linha.get("acao"))
    return (
        acao != "comentar"
        and str(linha.get("ok")) == "True"
        and (bool(linha.get("aparelho")) or acao.startswith("toque "))
    )


def _resolvido(acao, frase):
    if acao not in CALADAS or PEDE_O_DONO.search(frase) or (acao == "aprovar" and "SAIU DA AGENDA" in frase):
        return False
    return acao != "agora" or bool(SAIU.fullmatch(frase))


def _urgente(acao, frase):
    return bool(PEDE_O_DONO.search(frase)) or (acao == "agora" and not _resolvido(acao, frase))


def _toques(pasta):
    arquivo = pasta / "revisar/registro.jsonl"
    linhas = arquivo.read_text(encoding="utf-8").splitlines(keepends=True) if arquivo.exists() else []
    for linha in (json.loads(texto) for texto in linhas if texto.endswith("\n")):
        if _do_dono(linha):
            acao, post = linha["acao"], linha.get("post") or ""
            papel = "escritor" if acao in DO_ESCRITOR else "saida"
            frase = (
                linha.get("aviso", f"{NOMES.get(acao, f'tocou em «{acao}» em')} {post}")
                .removeprefix("x-posts: ")
                .strip()
            )
            if not frase:
                continue
            marcas = {"resolvido": _resolvido(acao, frase), "urgente": _urgente(acao, frase)}
            yield {
                "chave": f"toque|{acao}|{post}|{linha['quando']}",
                "quando": linha["quando"],
                "papel": papel,
                "post": post,
                "frase": frase,
            } | marcas


def _hora(texto):
    return datetime.fromisoformat(texto)


def ler_marca(marca):
    try:
        numero, gravada = float(marca.read_text(encoding="utf-8")), marca.stat().st_mtime
    except (OSError, ValueError):
        return 0, 0
    return (numero, gravada) if math.isfinite(numero) else (0, 0)


class Relogio:
    def __init__(self, pasta, estado, agora, crew=(vivo, mandar)):
        self.pasta, self.arquivo, self.agora = pasta, estado / "recibos.json", agora
        self.papeis = json.loads((estado / "papeis.json").read_text(encoding="utf-8"))
        self.vivo, self.mandar = crew
        self.estado = self._ler()

    def _ler(self):
        if self.arquivo.exists():
            return json.loads(self.arquivo.read_text(encoding="utf-8"))
        return {"desde": self.agora.isoformat(timespec="seconds"), "entregues": {}, "falhas": {}, "avisados": []}

    def gravar(self):
        guarda.trocar(self.arquivo, json.dumps(self.estado, ensure_ascii=False, indent=1))

    def nome(self, papel):
        return self.papeis.get(papel, self.papeis["chefe"])

    def ao_chief(self, chave, mensagem, urgente=False):
        self._avisar(self.papeis["chefe"], chave, mensagem, urgente)

    def a_frente(self, chave, mensagem, urgente=False):
        nome, falhas = self.nome("frente"), self.estado["falhas"]
        self._avisar(nome, chave, mensagem, urgente)
        if chave not in self.estado["avisados"]:
            falhas[chave] = falhas.get(chave, 0) + 1
            if falhas[chave] >= TENTATIVAS:
                self.ao_chief(chave, f"{nome} não recebe. {mensagem}", urgente)
        if chave in self.estado["avisados"]:
            falhas.pop(chave, None)

    def _avisar(self, nome, chave, mensagem, urgente):
        if chave not in self.estado["avisados"] and self.mandar(nome, f"relógio dos posts: {mensagem}", urgente):
            self.estado["avisados"].append(chave)
            self.gravar()

    def passar(self):
        dados = revisar.ler(self.pasta)
        desde = _hora(self.estado["desde"])
        todos = [r for r in [*_notas(dados), *_toques(self.pasta)] if _hora(r["quando"]) > desde]
        for r in todos:
            if r["papel"] == "saida" and PEDE_O_DONO.search(r["frase"]):
                self._incerto(r)
        self._calar(todos)
        for papel in ("escritor", "saida"):
            novos = [r for r in todos if r["papel"] == papel and r["chave"] not in self.estado["entregues"]]
            if novos:
                self._entregar(papel, sorted(novos, key=lambda r: _hora(r["quando"])))
        self._demoradas(dados, todos)
        self._problemas(dados)
        self.gravar()

    def _calar(self, todos):
        hora = self.agora.isoformat(timespec="seconds")
        calados = [r["chave"] for r in todos if r.get("resolvido") and r["chave"] not in self.estado["entregues"]]
        self.estado["entregues"] |= {chave: {"para": "código", "quando": hora} for chave in calados}

    def _problemas(self, dados):
        achados = problemas.ver(self.pasta, dados, self.agora)
        antes = self.estado.get("problemas", {})
        self.estado["problemas"] = {p.chave: antes.get(p.chave, {"avisados": [], "falhas": {}}) for p in achados}
        for problema in achados:
            papeis = ("saida", "frente", "chefe") if problema.grave else ("saida", "frente")
            for nome in dict.fromkeys(map(self.nome, papeis)):
                self._contar(nome, problema, self.estado["problemas"][problema.chave])

    def _contar(self, nome, problema, ficha):
        if nome in ficha["avisados"]:
            return
        mensagem = f"PROBLEMA em {problema.frase}"
        if self.mandar(nome, f"relógio dos posts: {mensagem}", True):
            ficha["avisados"].append(nome)
            self.gravar()
            return
        ficha["falhas"][nome] = ficha["falhas"].get(nome, 0) + 1
        chefe = self.papeis["chefe"]
        if ficha["falhas"][nome] >= TENTATIVAS and chefe not in ficha["avisados"]:
            if self.mandar(chefe, f"relógio dos posts: {nome} não recebe. {mensagem}", True):
                ficha["avisados"] += [chefe, nome]
                self.gravar()

    def _incerto(self, r):
        mensagem = f"pode pedir ação do dono: {r['quando'][11:16]} {r['frase']}. Foi também a {self.papeis['saida']}."
        self.ao_chief(f"incerto|{r['chave']}", mensagem, True)
        if self.nome("frente") != self.papeis["chefe"]:
            self.a_frente(f"incerto|{r['chave']}|frente", mensagem, True)

    def _entregar(self, papel, novos):
        nome = self.papeis[papel]
        vive = self.vivo(nome)
        lista = " | ".join(f"{i}) {r['quando'][11:16]} {r['frase']}" for i, r in enumerate(novos, 1))
        fazer = f" {O_QUE_FAZER}" if any(r["chave"].startswith("nota|") for r in novos) else ""
        urgente = any(r.get("urgente") for r in novos)
        if vive and self.mandar(nome, f"relógio dos posts, toques do dono no app: {lista}.{fazer}", urgente):
            hora = self.agora.isoformat(timespec="seconds")
            self.estado["entregues"] |= {r["chave"]: {"para": nome, "quando": hora} for r in novos}
            self.estado["falhas"].pop(nome, None)
            self.estado["avisados"] = [a for a in self.estado["avisados"] if a != f"fechado|{nome}"]
            self.gravar()
            return
        falhas = self.estado["falhas"][nome] = self.estado["falhas"].get(nome, 0) + 1
        if falhas >= TENTATIVAS:
            self.ao_chief(
                f"fechado|{nome}",
                f"{nome} não recebe ({'o recado falhou' if vive else 'está fechado'}). {len(novos)} toque(s) do dono guardado(s); entrego quando ele voltar.",
                urgente,
            )

    def _volta_da_cota(self, agora):
        vistas, novas = self.estado.get("cotas", {}), {}
        for conta in ("1", "2"):
            numero, gravada = ler_marca(COTAS / f"agy-{conta}.reset")
            antes, recusa = vistas.get(conta, (numero, 0))
            novas[conta] = [numero, recusa if numero == antes else gravada]
        self.estado["cotas"] = novas
        volta = min(numero for numero, _ in novas.values())
        recusadas = all(agora - recusa < RECUSA_VALE for _, recusa in novas.values())
        return volta if recusadas or volta <= agora else 0

    def _demoradas(self, dados, todos):
        agora = self.agora.timestamp()
        volta = self._volta_da_cota(agora)
        mudando = [p["id"] for p in dados["posts"] if p["estado"] == "mudando"]
        for post in mudando:
            notas = [
                r
                for r in todos
                if r["post"] == post and r["chave"].startswith("nota|") and r["chave"] in self.estado["entregues"]
            ]
            ultima = max(notas, key=lambda r: _hora(r["quando"]), default=None)
            if (
                ultima
                and agora - max(volta, _hora(self.estado["entregues"][ultima["chave"]]["quando"]).timestamp())
                >= DEMORA.total_seconds()
            ):
                self.a_frente(
                    f"demora|{ultima['chave']}",
                    f"{post} está há 15 min sem versão nova. A nota foi entregue a {self.papeis['escritor']}.",
                )


def rodar(pasta, estado, crew=(vivo, mandar)):
    guarda.pasta_privada(estado)
    with open(estado / ".tranca", "w", encoding="utf-8") as trava:
        fcntl.flock(trava, fcntl.LOCK_EX)
        relogio = Relogio(pasta, estado, datetime.now().astimezone(), crew)
        try:
            relogio.passar()
        except Exception as erro:
            relogio.ao_chief(
                f"erro|{type(erro).__name__}",
                f"quebrou ({type(erro).__name__}); as notas novas não estão chegando. Veja journalctl --user -u posts-recados.",
                True,
            )
            raise
        relogio.estado["avisados"] = [a for a in relogio.estado["avisados"] if not a.startswith("erro|")]
        relogio.gravar()


if __name__ == "__main__":
    pedido = argparse.ArgumentParser()
    pedido.add_argument("--pasta", type=Path, default=fila.PASTA)
    pedido.add_argument("--estado", type=Path, default=PASTA)
    lido = pedido.parse_args()
    rodar(lido.pasta, lido.estado)
