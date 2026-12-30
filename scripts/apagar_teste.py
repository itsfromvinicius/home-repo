import argparse
import html
import json
import re
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NamedTuple
from urllib.parse import quote, urlencode, urlsplit
from zoneinfo import ZoneInfo

from scripts.video.publicar.acesso import ler_segredo
from scripts.video.publicar.api import ErroDeEnvio, Pedido, trocar

TEXTO = "Testing my posting setup. Deleting this in a minute."
PROVAS = Path.home() / "video-dados/persona/teste-redes-2612/provas"
SEGREDOS = Path.home() / ".config"
FUSO = ZoneInfo("America/Fortaleza")
FOLGA = timedelta(minutes=15)
INSTANTE = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:?[0-5][0-9])"
)
ESPERAS_DA_PROVA_S = (3, 10, 30)
VERSAO_LINKEDIN = "202611"
LINK_LINKEDIN = re.compile(r"https://www\.linkedin\.com/feed/update/(urn:li:(?:share|ugcPost):\d+)/?")
LINK_INSTAGRAM = re.compile(r"https://www\.instagram\.com/(?:[\w.]+/)?(?:p|reel)/([\w-]+)/?")
POST = """query($input: PostInput!) { post(input: $input) {
 id status text sentAt externalLink channelService channel { name } } }"""
MIDIA = "id,caption,permalink,timestamp,username"
TEXTO_NO_LINKEDIN = re.compile(r'data-test-id="main-feed-activity-embed-card__commentary"[^>]*>(.*?)</p>', re.S)
NAVEGADOR = (("User-Agent", "Mozilla/5.0"), ("Accept-Language", "en-US,en"))


class NaoApago(Exception):
    pass


class Enderecos(NamedTuple):
    buffer: str = "https://api.buffer.com"
    grafo: str = "https://graph.facebook.com/v27.0"
    linkedin: str = "https://api.linkedin.com"
    publico: str = "https://www.linkedin.com"


class Ambiente(NamedTuple):
    provas: Path = PROVAS
    segredos: Path = SEGREDOS
    enderecos: Enderecos = Enderecos()
    dormir: Callable = time.sleep
    dizer: Callable = print

    @property
    def contas(self):
        return ler_segredo(self.segredos / "apagador/contas.json", "falta o arquivo local com os nomes das contas")


DE_VERDADE = Ambiente()


def exigir(certo, motivo):
    if not certo:
        raise NaoApago(motivo)


def ler_chave(caminho, falta, campo="token"):
    chave = ler_segredo(caminho, falta).get(campo)
    exigir(
        isinstance(chave, str) and re.fullmatch(r"[!-~]+", chave),
        f"a chave em {caminho} está vazia ou tem espaço ou quebra de linha",
    )
    return chave


def motivo(erro):
    return str(erro) if isinstance(erro, (NaoApago, ErroDeEnvio)) else f"erro inesperado, {type(erro).__name__}"


def ler_json(pedido, quem):
    resposta = trocar(pedido)
    try:
        dados = json.loads(resposta.corpo or b"{}")
    except ValueError:
        dados = None
    exigir(isinstance(dados, dict), f"{quem} respondeu algo que não entendi ({resposta.codigo})")
    return resposta.codigo, dados


def momento(escrito, origem="post na rede"):
    motivo = f"a hora do {origem} precisa de data completa, ano e fuso"
    exigir(isinstance(escrito, str) and INSTANTE.fullmatch(escrito), motivo)
    try:
        return datetime.fromisoformat(escrito).astimezone(UTC)
    except (ValueError, OverflowError) as erro:
        raise NaoApago(motivo) from erro


def registro(rede, ambiente):
    provas = ambiente.provas
    arquivo, diario = provas / f"ao-vivo-{rede}.id", provas / "ao-vivo.jsonl"
    exigir(arquivo.is_file() and diario.is_file(), f"não há registro de teste no ar em {rede}")
    numero = arquivo.read_text(encoding="utf-8").strip()
    linhas = [json.loads(linha) for linha in diario.read_text(encoding="utf-8").splitlines() if linha.strip()]
    linhas = [linha for linha in linhas if linha.get("rede") == rede]
    aceitos = [linha for linha in linhas if linha.get("passo") == "pedido aceito"]
    contas = {linha.get("conta") for linha in linhas if linha.get("passo") == "conta"}
    exigir(
        numero and [linha.get("numero") for linha in aceitos] == [numero],
        "o id guardado não é o que o nosso teste criou",
    )
    exigir(contas == {ambiente.contas[rede]}, "a conta do registro do teste não é a esperada")
    return numero, momento(aceitos[0].get("hora"), "registro")


def conferir_no_buffer(rede, numero, pedido, ambiente):
    chave = ler_chave(ambiente.segredos / "buffer/chave.json", "falta a chave da API do Buffer", "chave")
    corpo = json.dumps({"query": POST, "variables": {"input": {"id": numero}}}).encode()
    cabecalhos = (("Authorization", f"Bearer {chave}"), ("Content-Type", "application/json"))
    codigo, dados = ler_json(Pedido("POST", ambiente.enderecos.buffer, corpo, cabecalhos), "o Buffer")
    post = (dados.get("data") or {}).get("post")
    exigir(codigo == 200 and post and not dados.get("errors"), f"o Buffer não mostrou o post do teste ({codigo})")
    exigir(post["id"] == numero and post["channelService"] == rede, "o Buffer mostrou outro post")
    exigir(post["status"] == "sent", f"no Buffer o post está {post['status']}, não publicado")
    exigir((post.get("channel") or {}).get("name") == ambiente.contas[rede], "no Buffer a conta é outra")
    exigir(post["text"] == TEXTO, "no Buffer o texto não é o do teste")
    saiu = momento(post["sentAt"])
    exigir(abs(saiu - pedido) <= FOLGA, "a hora em que saiu não bate com a do nosso teste")
    return post.get("externalLink") or "", saiu


class Instagram:
    falta = "falta o acesso do Instagram: chave de pessoa com instagram_basic e instagram_manage_contents"

    def __init__(self, link, saiu, ambiente):
        self.link, self.saiu, self.grafo = link, saiu, ambiente.enderecos.grafo
        self.conta = ambiente.contas["instagram"]
        self.token = ler_chave(ambiente.segredos / "instagram-apagar/acesso.json", self.falta)
        self.numero = None

    def _pedir(self, metodo, caminho, **consulta):
        consulta["access_token"] = self.token
        return ler_json(Pedido(metodo, f"{self.grafo}/{quote(caminho)}?{urlencode(consulta)}"), "o Instagram")

    def _ler(self, caminho, **consulta):
        codigo, dados = self._pedir("GET", caminho, **consulta)
        erro = (dados.get("error") or {}).get("code")
        exigir(codigo == 200 and not erro, f"o Instagram não deixou ler ({codigo}, código {erro})")
        return dados

    def conferir(self):
        codigo_do_link = LINK_INSTAGRAM.fullmatch(self.link)
        exigir(codigo_do_link, "o link do Buffer não é de um post do Instagram")
        paginas = self._ler("me/accounts", fields="instagram_business_account{id,username}").get("data") or []
        contas = [p["instagram_business_account"] for p in paginas if p.get("instagram_business_account")]
        contas = [c["id"] for c in contas if c.get("username") == self.conta]
        exigir(len(contas) == 1, f"esperava 1 conta do Instagram com o nosso nome e achei {len(contas)}")
        midias = self._ler(f"{contas[0]}/media", fields="id,permalink", limit=50).get("data") or []
        achados = [m["id"] for m in midias if self._mesmo_post(m, codigo_do_link[1])]
        exigir(len(achados) == 1, f"esperava 1 post com o link do teste e achei {len(achados)}")
        lido = self._ler(achados[0], fields=MIDIA)
        exigir(
            lido.get("id") == achados[0] and self._mesmo_post(lido, codigo_do_link[1]), "o Instagram mostrou outro post"
        )
        exigir(lido.get("username") == self.conta, "no Instagram a conta é outra")
        exigir(lido.get("caption") == TEXTO, "no Instagram o texto não é o do teste")
        exigir(abs(momento(lido.get("timestamp")) - self.saiu) <= FOLGA, "no Instagram a hora não bate com a do teste")
        self.numero = achados[0]
        return self.numero

    @staticmethod
    def _mesmo_post(midia, codigo):
        achado = LINK_INSTAGRAM.fullmatch(midia.get("permalink") or "")
        return bool(achado) and achado[1] == codigo

    def apagar(self):
        codigo, dados = self._pedir("DELETE", self.numero)
        return f"{codigo}, success={dados.get('success')}"

    def sumiu(self):
        codigo, dados = self._pedir("GET", self.numero, fields="id")
        erro = dados.get("error") or {}
        return codigo == 400 and (erro.get("code"), erro.get("error_subcode")) == (100, 33) and self._ainda_leio()

    def _ainda_leio(self):
        return bool(self._ler("me", fields="id").get("id"))


def cabecalhos_do_linkedin(chave, proprio):
    return (
        ("Authorization", f"Bearer {chave}"),
        ("LinkedIn-Version", VERSAO_LINKEDIN),
        ("X-Restli-Protocol-Version", "2.0.0"),
        proprio,
    )


class LinkedIn:
    falta = "falta o acesso do LinkedIn: chave de pessoa com w_member_social"

    def __init__(self, link, _saiu, ambiente):
        self.link, self.enderecos = link, ambiente.enderecos
        self.conta = ambiente.contas["linkedin"]
        self.token = ler_chave(ambiente.segredos / "linkedin-apagar/acesso.json", self.falta)
        self.numero = None

    def _pagina(self):
        resposta = trocar(Pedido("GET", f"{self.enderecos.publico}/embed/feed/update/{self.numero}", b"", NAVEGADOR))
        return resposta.codigo, resposta.corpo.decode("utf-8", "replace")

    def conferir(self):
        achado = LINK_LINKEDIN.fullmatch(self.link)
        exigir(achado, "o link do Buffer não traz o número que o LinkedIn aceita para apagar")
        self.numero = achado[1]
        codigo, pagina = self._pagina()
        exigir(codigo == 200, f"a página pública do post não abriu ({codigo})")
        autores = re.findall(r'href="([^"]+feed-actor-name[^"]*)"', pagina)
        exigir([urlsplit(a).path.rstrip("/") for a in autores] == [f"/in/{self.conta}"], "no LinkedIn o autor é outro")
        textos = [html.unescape(texto).strip() for texto in TEXTO_NO_LINKEDIN.findall(pagina)]
        exigir(textos == [TEXTO], "no LinkedIn o texto não é o do teste")
        return self.numero

    def apagar(self):
        cabecalhos = cabecalhos_do_linkedin(self.token, ("X-RestLi-Method", "DELETE"))
        alvo = f"{self.enderecos.linkedin}/rest/posts/{quote(self.numero, safe='')}"
        return str(trocar(Pedido("DELETE", alvo, b"", cabecalhos)).codigo)

    def sumiu(self):
        return self._pagina()[0] == 404


REDES = {"instagram": Instagram, "linkedin": LinkedIn}


def provar(post, dormir):
    for espera in ESPERAS_DA_PROVA_S:
        dormir(espera)
        try:
            if post.sumiu():
                return True
        except Exception:
            continue
    return False


def apagar_e_provar(post, link, ambiente):
    dizer = ambiente.dizer
    try:
        dizer(f"Resposta ao pedido de apagar: {post.apagar()}")
    except Exception as erro:
        dizer(f"Sem resposta clara ao pedido de apagar: {motivo(erro)}")
    if provar(post, ambiente.dormir):
        dizer("APAGADO: a rede não mostra mais o post")
        return 0
    dizer(f"NÃO SEI se apagou: abra {link} e confira. Não repeti o pedido")
    return 2


def rodar(rede, apagar=False, ambiente=DE_VERDADE):
    dizer = ambiente.dizer
    try:
        exigir(rede in REDES, "o TikTok não documenta como apagar pela API; este teste se apaga no app")
        numero, hora = registro(rede, ambiente)
        link, saiu = conferir_no_buffer(rede, numero, hora, ambiente)
        post = REDES[rede](link, saiu, ambiente)
        alvo = post.conferir()
    except Exception as erro:
        dizer(f"NÃO APAGUEI: {motivo(erro)}")
        return 1
    dizer(f"Conferido: {rede}, {ambiente.contas[rede]}, {saiu.astimezone(FUSO).isoformat()}, {alvo}, {link}")
    if not apagar:
        dizer("Só conferi. Para apagar, repita com --apagar")
        return 0
    return apagar_e_provar(post, link, ambiente)


def main(argv=None):
    argumentos = argparse.ArgumentParser(description="Apaga da rede só o post que o nosso teste criou.")
    argumentos.add_argument("rede", choices=[*REDES, "tiktok"])
    argumentos.add_argument("--apagar", action="store_true", help="sem isto, só confere")
    args = argumentos.parse_args(argv)
    return rodar(args.rede, args.apagar)


if __name__ == "__main__":
    sys.exit(main())
