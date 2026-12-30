import contextlib
import json
import re
import socket
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error, sync_playwright

APP = "canal-envio"
GUARDAR = ("python3", "-m", "scripts.chave_pagina")
CASAS_DO_GUARDAR = (Path.home() / "home-repo", Path.home() / "worktrees" / "home-repo-apagador-redes")
LUGARES = {
    "integracoes": "https://www.facebook.com/settings/?tab=business_tools",
    "explorer": "https://developers.facebook.com/tools/explorer/",
}
PERMISSOES = ("pages_show_list", "pages_read_engagement", "pages_manage_posts")
DO_INSTAGRAM = ("instagram_basic", "instagram_manage_contents")
TOCAVEIS = {
    APP,
    "Meta App",
    "User or Page",
    "Get User Access Token",
    "Add a Permission",
    "Generate Access Token",
    *PERMISSOES,
    *DO_INSTAGRAM,
}
PAPEIS = {"button", "combobox", "option", "menuitem", "checkbox", "textbox"}
CONSENTIMENTO = re.compile(
    r"/(dialog/|privacy/consent|login|checkpoint|two_step_verification|two_factor|recover)", re.IGNORECASE
)
TAMPAR = "input, textarea, pre, code, [contenteditable=true]"
DEPURADOR = "https://developers.facebook.com/tools/debug/accesstoken/"
CHAVE = re.compile(r"EAA\w+")
TEM_SENHA = "() => [...document.querySelectorAll('input[type=password]')].some(e => e.offsetParent)"
CHAVES = """() => [...new Set((document.body.innerText + ' ' + [...document.querySelectorAll('input, textarea')].map(e => e.value).join(' '))
  .match(/EAA[A-Za-z0-9]{20,}/g) || [])]"""


class Recusado(RuntimeError):
    pass


def _casa_do_guardar():
    casa = next((c for c in CASAS_DO_GUARDAR if (c / "scripts" / "chave_pagina.py").is_file()), None)
    if not casa:
        raise Recusado("não achei nesta máquina o comando que guarda a chave (scripts/chave_pagina.py)")
    return casa


class Roteiro:
    def __init__(self, contexto, fotos):
        self.contexto, self.fotos, self.do_dono, self.curta, self.longa, self.instagram = (
            contexto,
            fotos,
            False,
            "",
            "",
            False,
        )
        contexto.set_default_timeout(15000)
        contexto.on("dialog", lambda _: None)
        self.pagina = contexto.pages[0] if contexto.pages else contexto.new_page()

    def logado(self):
        return any(c["name"] == "c_user" for c in self.contexto.cookies("https://www.facebook.com"))

    def _minha_vez(self):
        if self.do_dono:
            raise Recusado("é a vez do dono")
        if not self.logado():
            raise Recusado("a conta não está aberta")
        if any(CONSENTIMENTO.search(urlsplit(p.url).path) for p in self.contexto.pages):
            raise Recusado("a tela é do dono: consentimento, senha ou código")
        for pagina in self.contexto.pages:
            if any(q.evaluate(TEM_SENHA) for q in pagina.frames):
                raise Recusado("há senha na tela: a vez é do dono")

    def _livre(self):
        self._minha_vez()
        if any(p.evaluate(CHAVES) for p in self.contexto.pages):
            raise Recusado("há chave na tela")

    def _no(self, lugar):
        certo, aqui = urlsplit(LUGARES[lugar]), urlsplit(self.pagina.url)
        return (certo.netloc, certo.path.rstrip("/")) == (aqui.netloc, aqui.path.rstrip("/"))

    def passar(self):
        self.do_dono = True
        return "é a vez do dono: não leio, não toco e não fotografo"

    def retomar(self):
        self.do_dono = False
        return self.estado()

    def estado(self):
        if self.do_dono:
            return "é a vez do dono"
        abertas = [f"{u.netloc}{u.path}" for u in (urlsplit(p.url) for p in self.contexto.pages)]
        return f"conta aberta: {'sim' if self.logado() else 'não'}; telas: {', '.join(abertas)}"

    def abrir(self, lugar):
        if lugar not in LUGARES:
            raise Recusado(f"só abro {' ou '.join(LUGARES)}")
        self._livre()
        self.pagina.goto(LUGARES[lugar], wait_until="domcontentloaded")
        self.pagina.bring_to_front()
        self._livre()
        return self.estado()

    def tocar(self, papel, nome):
        if papel not in PAPEIS or nome not in TOCAVEIS:
            raise Recusado("esse botão não está na lista do roteiro")
        self._livre()
        if not self._no("explorer"):
            raise Recusado("só toco no Explorer")
        botao = self.pagina.get_by_role(papel, name=nome, exact=True)
        if nome == "Generate Access Token":
            _casa_do_guardar()
            passei = self.passar()
            try:
                botao.click()
            except Error as erro:
                raise Recusado(f"o clique não respondeu ({type(erro).__name__}) e a vez já é do dono") from None
            return passei
        botao.click()
        self.pagina.wait_for_timeout(1500)
        return self.estado()

    def levar(self):
        self.curta = self.longa = ""
        self._minha_vez()
        chaves = self.pagina.evaluate(CHAVES)
        if not self._no("explorer") or len(chaves) != 1:
            raise Recusado("não achei uma chave só no Explorer")
        self.pagina.goto(DEPURADOR, wait_until="domcontentloaded")
        self._minha_vez()
        self.pagina.get_by_role("textbox").first.fill(chaves[0])
        self.pagina.get_by_role("button", name="Debug", exact=True).click()
        self.pagina.get_by_text(APP).first.wait_for()
        achadas = set(
            re.findall(
                r"\b(?:pages|instagram|business|ads|publish|user|public|email|read|manage)_[a-z_]+\b",
                self.pagina.inner_text("body"),
            )
        )
        self.instagram = achadas >= set(DO_INSTAGRAM)
        if achadas - {"public_profile"} != {*PERMISSOES, *(DO_INSTAGRAM if self.instagram else ())}:
            raise Recusado(f"as permissões não são as combinadas: {', '.join(sorted(achadas))}")
        self.curta = chaves[0]
        return f"app {APP} e só as permissões combinadas, {'com' if self.instagram else 'SEM'} Instagram"

    def estender(self):
        self._minha_vez()
        if not self.curta or not self.pagina.url.startswith(DEPURADOR.rstrip("/")):
            raise Recusado("primeiro: levar")
        self.pagina.get_by_role("button", name="Extend Access Token", exact=True).click()
        for _ in range(20):
            self.pagina.wait_for_timeout(500)
            self._minha_vez()
            novas = [c for c in self.pagina.evaluate(CHAVES) if c != self.curta]
            if len(novas) == 1:
                self.longa = novas[0]
                return "chave longa na memória"
        raise Recusado("a chave longa não apareceu")

    def guardar(self):
        self._minha_vez()
        if not self.longa:
            raise Recusado("primeiro: estender")
        casa = _casa_do_guardar()
        try:
            comando = (*GUARDAR, "--instagram") if self.instagram else GUARDAR
            feito = subprocess.run(
                comando, input=self.longa, cwd=casa, capture_output=True, text=True, timeout=50, check=False
            )
        except (OSError, subprocess.SubprocessError) as erro:
            raise Recusado(
                f"o comando que guarda não respondeu ({type(erro).__name__}): conferir a chave guardada antes de repetir"
            ) from None
        if feito.returncode:
            dito = CHAVE.sub("[chave]", feito.stdout.strip())[:200]
            raise Recusado(f"o comando que guarda saiu com {feito.returncode}: {dito}")
        self.curta = self.longa = ""
        self.pagina.goto("about:blank")
        return f"chave guardada, {'com' if self.instagram else 'SEM'} Instagram"

    def foto(self):
        self._livre()
        corte = None
        if self._no("integracoes"):
            caixa = self.pagina.get_by_text(APP, exact=True).first.bounding_box()
            corte = {
                "x": max(caixa["x"] - 60, 0),
                "y": max(caixa["y"] - 20, 0),
                "width": 420,
                "height": caixa["height"] + 60,
            }
        elif not self._no("explorer"):
            raise Recusado("só fotografo as duas telas do roteiro")
        destino = self.fotos / f"{datetime.now():%Y%m%d-%H%M%S}.png"
        self.pagina.screenshot(path=destino, clip=corte, mask=[self.pagina.locator(TAMPAR)])
        destino.chmod(0o600)
        return str(destino)

    def atender(self, pedido):
        acoes = {
            ("estado", 1): self.estado,
            ("abrir", 2): self.abrir,
            ("tocar", 3): self.tocar,
            ("levar", 1): self.levar,
            ("estender", 1): self.estender,
            ("guardar", 1): self.guardar,
            ("foto", 1): self.foto,
            ("passar", 1): self.passar,
            ("retomar", 1): self.retomar,
        }
        acao = acoes.get((pedido[0], len(pedido))) if pedido else None
        if not acao:
            return "RECUSADO: peça estado, abrir <lugar>, tocar <papel> <nome>, foto, levar, estender, guardar, passar ou retomar"
        try:
            return acao(*pedido[1:])
        except Recusado as erro:
            return f"RECUSADO: {erro}"
        except Error as erro:
            return f"NÃO DEU: {type(erro).__name__}"


def _ouvir(roteiro, porta):
    conversa, _ = porta.accept()
    with conversa:
        conversa.settimeout(2)
        resposta = roteiro.atender(json.loads(conversa.recv(4096)))
        conversa.sendall(resposta.encode())


def servir(roteiro, porta):
    with contextlib.suppress(Error):
        while roteiro.contexto.pages:
            roteiro.contexto.pages[0].wait_for_timeout(100)
            with contextlib.suppress(TimeoutError, OSError, ValueError):
                _ouvir(roteiro, porta)


def main(perfil, pasta, *opcoes):
    fotos = Path(pasta) / "fotos"
    fotos.mkdir(mode=0o700, exist_ok=True)
    caminho = Path(pasta) / "roteiro.sock"
    caminho.unlink(missing_ok=True)
    argumentos = [f"--user-data-dir={perfil}", "--remote-debugging-pipe", *opcoes, "about:blank"]
    with sync_playwright() as pw, socket.socket(socket.AF_UNIX) as porta:
        contexto = pw.chromium.launch_persistent_context(
            perfil,
            executable_path="/usr/bin/google-chrome",
            headless=False,
            no_viewport=True,
            ignore_default_args=True,
            args=argumentos,
        )
        porta.bind(str(caminho))
        caminho.chmod(0o600)
        porta.listen(1)
        porta.settimeout(0.2)
        servir(Roteiro(contexto, fotos), porta)


if __name__ == "__main__":
    main(*sys.argv[1:])
