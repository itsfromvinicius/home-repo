import fcntl
import json
import re
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable
from contextlib import contextmanager, suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NamedTuple

from scripts.coletor import guarda, refs_x_pagina, vps_trava

TRANCA_DO_CHROME = Path.home() / ".local/state/robo-vps/chrome.lock"
LOGIN_SH = Path.home() / "video-dados/robo-vps/login.sh"
PORTA = 9227
ABAS_FIXAS = {"notifications": "notifications", "i/bookmarks": "i/history"}
CONTA = "/fromvinicius"
VOLTAS = 40
ESPERAS_DA_TELA = 4
SEM_NOVIDADE = 3
SEM_ANDAR = 2
POSICAO = "() => [window.scrollY, document.documentElement.scrollHeight - window.innerHeight]"
ENTRE_ROLAGENS = 5
MEMORIA_MINIMA_MB = 1536
LIMITE_DO_NAVEGADOR_MS = 5000
PAGINA_DE_MEDIDA = "<button onclick=\"this.textContent='pronto'\">medir</button>"
ESPERA_DA_VEZ = 1800
LONGE_DO_POST = timedelta(minutes=10)
ALERTA = re.compile(
    r"captcha|arkose|verification challenge|authenticate your account|verify your identity|are you (a )?human|rate limit|limite de taxa|"
    r"temporarily limited|atividade incomum|unusual activity|account (has been )?(locked|suspended)|conta (foi )?(bloqueada|suspensa)",
    re.IGNORECASE,
)
ERRO_DO_X = re.compile(r"something went wrong|algo deu errado", re.IGNORECASE)
INEXISTENTE = re.compile(r"account suspended|conta suspensa|doesn.t exist|não existe", re.IGNORECASE)
PAREI = {
    "alerta": "o X mostrou aviso ou limite",
    "captcha": "o X pediu captcha ou verificação",
    "login": "o X pediu login",
    "conta": "não confirmei a conta dele",
    "caixa": "apareceu uma caixa por cima da página",
    "tela": "tela desconhecida",
    "erro": "o leitor quebrou",
}


class Parar(Exception):
    pass


class QuebrouNoX(Parar):
    pass


class Adiar(Exception):
    pass


def login_sh(comando):
    return subprocess.run([str(LOGIN_SH), comando], capture_output=True, text=True, timeout=120, check=True).stdout


def _marca_da_aba(posse):
    return posse.caminho.with_name("aba-do-leitor")


def _fechar_sobra(contexto, posse):
    marca = _marca_da_aba(posse)
    if not marca.exists():
        return
    alvo, chrome_inteiro = marca.read_text(encoding="ascii"), contexto.browser.new_browser_cdp_session()
    if any(aba["targetId"] == alvo for aba in chrome_inteiro.send("Target.getTargets")["targetInfos"]):
        chrome_inteiro.send("Target.closeTarget", {"targetId": alvo})
    marca.unlink()


@contextmanager
def _aba_propria(contexto, posse):
    aba = contexto.new_page()
    alvo = contexto.new_cdp_session(aba).send("Target.getTargetInfo")["targetInfo"]["targetId"]
    _marca_da_aba(posse).write_text(alvo, encoding="ascii")
    try:
        yield aba
    finally:
        if posse.arquivo:
            with suppress(Exception):
                aba.close()
                _marca_da_aba(posse).unlink()


def porta_aberta():
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORTA}/json/version", timeout=10):
            return True
    except OSError:
        return False


def _conferir_porta():
    estado = login_sh("estado")
    if "página: inactive" not in estado:
        raise Adiar("a página de login está ligada")
    if "logado no X: sim" not in estado:
        raise Parar("login")
    if not porta_aberta():
        raise Adiar("o Chrome da VPS não respondeu na porta")


@contextmanager
def _aba(contexto, endereco, posse):
    if endereco in ABAS_FIXAS:
        alvo = f"https://x.com/{ABAS_FIXAS[endereco]}"
        fixa = next((aba for aba in contexto.pages if aba.url.split("?")[0] == alvo), None)
        if fixa:
            yield fixa
            if fixa.url.split("?")[0] != alvo:
                fixa.goto(f"https://x.com/{endereco}", wait_until="domcontentloaded")
            return
    with _aba_propria(contexto, posse) as aba:
        yield aba


def demora_do_navegador(contexto, relogio=time.monotonic):
    inicio = relogio()
    aba = contexto.new_page()
    try:
        aba.set_content(PAGINA_DE_MEDIDA, timeout=LIMITE_DO_NAVEGADOR_MS)
        aba.click("button", timeout=LIMITE_DO_NAVEGADOR_MS)
        aba.wait_for_selector("text=pronto", timeout=LIMITE_DO_NAVEGADOR_MS)
    finally:
        aba.close()
    return round((relogio() - inicio) * 1000)


@contextmanager
def chrome(endereco, posse):
    from playwright.sync_api import Error, sync_playwright

    _conferir_porta()
    with sync_playwright() as motor:
        try:
            contexto = motor.chromium.connect_over_cdp(f"http://127.0.0.1:{PORTA}", timeout=20_000).contexts[0]
            _fechar_sobra(contexto, posse)
            posse.navegador_ms = demora_do_navegador(contexto)
        except Error as erro:
            raise Adiar("o Chrome da VPS não respondeu a tempo") from erro
        if posse.navegador_ms > LIMITE_DO_NAVEGADOR_MS:
            raise Adiar(f"o Chrome da VPS está lento: {posse.navegador_ms} ms")
        with _aba(contexto, endereco, posse) as aba:
            yield aba


def ao_chief(texto):
    crew = Path.home() / "home-repo/scripts/crew.py"
    try:
        subprocess.run([sys.executable, str(crew), "tell", "chief", texto], timeout=120, check=True)
    except (OSError, subprocess.SubprocessError) as erro:
        sys.stderr.write(f"não consegui avisar o chief ({type(erro).__name__}): {texto}\n")


def memoria_livre_mb():
    with open("/proc/meminfo", encoding="ascii") as arquivo:
        return next(int(linha.split()[1]) // 1024 for linha in arquivo if linha.startswith("MemAvailable:"))


class Mundo(NamedTuple):
    avisar: Callable = ao_chief
    dormir: Callable = time.sleep
    agora: Callable = lambda: datetime.now(UTC)
    memoria: Callable = memoria_livre_mb
    tranca: Path = TRANCA_DO_CHROME
    navegador: Callable = chrome
    servico: Callable = vps_trava.sistema


def _marcados_para_postar(persona):
    fila = json.loads((persona / "posts/fila.json").read_text(encoding="utf-8"))
    horas = [post["quando"] for post in fila["posts"]]
    with suppress(FileNotFoundError):
        robo = json.loads((persona / "posts/robo-pc.json").read_text(encoding="utf-8"))
        horas += [pedido["quando"] for pedido in robo.values() if pedido.get("quando")]
    return horas


def post_perto(persona, agora):
    try:
        return any(abs(guarda.momento(hora) - agora) <= LONGE_DO_POST for hora in _marcados_para_postar(persona))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return True


def impedimento(persona, mundo):
    if any((persona / "posts" / nome).exists() for nome in ("PARAR", "PARADO-site", "PARADO-vps")):
        raise Adiar("o Robô de posts está parado")
    if (persona / "referencias-x/PAUSA").exists():
        return "pediram pausa"
    if mundo.memoria() < MEMORIA_MINIMA_MB:
        return "há pouca memória na VPS"
    if post_perto(persona, mundo.agora()):
        return "há post na hora, ou não achei a fila"
    return ""


@contextmanager
def _chrome_livre(caminho):
    caminho.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(caminho, "a", encoding="utf-8") as arquivo:
        try:
            fcntl.flock(arquivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


def _motivo_para_esperar(persona, mundo):
    if motivo := impedimento(persona, mundo):
        return motivo
    with _chrome_livre(mundo.tranca) as livre:
        return "" if livre else "o Chrome está em uso para postar"


def _conferir_o_texto(estado):
    if INEXISTENTE.search(estado["vazio"]):
        return
    if ALERTA.search(estado["fora"]):
        raise Parar("alerta")
    if ERRO_DO_X.search(estado["fora"]):
        raise QuebrouNoX("tela")


class Sessao(NamedTuple):
    aba: object
    persona: Path
    mundo: Mundo
    limitado: list
    posse: vps_trava.Posse

    def respirar(self, limite=vps_trava.SEGURAR):
        if not self.posse.respirar(limite):
            raise Adiar("o Chrome está em uso para postar")

    def conferir(self):
        estado = self.aba.evaluate(refs_x_pagina.PAGINA)
        if estado["captcha"] or "/account/access" in self.aba.url:
            raise Parar("captcha")
        if self.limitado:
            raise Parar("alerta")
        if estado["login"] or re.search(r"x\.com/(i/flow|login|logout)", self.aba.url):
            raise Parar("login")
        if estado["caixa"]:
            raise Parar("caixa")
        if estado["conta"].lower() != CONTA:
            raise Parar("conta")
        _conferir_o_texto(estado)
        if motivo := impedimento(self.persona, self.mundo):
            raise Adiar(motivo)
        return estado

    def esperar_tela(self):
        for _ in range(ESPERAS_DA_TELA):
            self.respirar()
            with suppress(Exception):
                self.aba.wait_for_selector(refs_x_pagina.CARREGOU, timeout=15_000)
                break
        self.mundo.dormir(ENTRE_ROLAGENS)

    def abrir(self, endereco):
        self.respirar(15)
        self.aba.goto(f"https://x.com/{endereco}", wait_until="domcontentloaded", timeout=40_000)
        self.esperar_tela()
        return self.conferir()

    def rolar(self, colher):
        parado = preso = 0
        for _ in range(VOLTAS):
            self.respirar()
            estado = self.conferir()
            novos, basta = colher(self.aba.evaluate(refs_x_pagina.ARTIGOS))
            parado = 0 if novos else parado + 1
            if basta or parado >= SEM_NOVIDADE:
                break
            antes, fundo = self.aba.evaluate(POSICAO)
            self.aba.mouse.wheel(0, 1600)
            self.mundo.dormir(ENTRE_ROLAGENS)
            preso = preso + 1 if antes < fundo - 1 and self.aba.evaluate(POSICAO)[0] == antes else 0
            if preso >= SEM_ANDAR:
                raise Parar("tela")
        return estado


def _esperar_a_vez(persona, mundo, espera):
    for minuto in range(espera // 60, -1, -1):
        motivo = _motivo_para_esperar(persona, mundo)
        if not motivo:
            return
        if minuto:
            mundo.dormir(60)
    raise Adiar(motivo)


@contextmanager
def _limite_para_tudo(limitado):
    try:
        yield
    except Exception as erro:
        if limitado:
            raise Parar("alerta") from erro
        raise
    if limitado:
        raise Parar("alerta")


@contextmanager
def vez(persona, mundo, endereco="", espera=ESPERA_DA_VEZ):
    _esperar_a_vez(persona, mundo, espera)
    posse = vps_trava.Posse(mundo.tranca, mundo.dormir, mundo.servico)
    try:
        minha = posse.pegar()
    except (OSError, subprocess.SubprocessError) as erro:
        raise Adiar("não consegui ver ou descongelar o Chrome") from erro
    if not minha:
        raise Adiar("o Chrome está em uso para postar")
    try:
        with mundo.navegador(endereco, posse) as aba:
            limitado = []
            aba.on("response", lambda r: limitado.append(r.url) if r.status == 429 and "x.com/" in r.url else None)
            with _limite_para_tudo(limitado):
                yield Sessao(aba, persona, mundo, limitado, posse)
    except Parar:
        try:
            posse.largar()
        except (OSError, subprocess.SubprocessError) as erro:
            sys.stderr.write(f"não consegui congelar o Chrome de volta ({type(erro).__name__})\n")
        raise
    finally:
        posse.largar()
