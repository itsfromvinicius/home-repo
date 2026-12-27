import asyncio
import secrets
import subprocess
import sys
from pathlib import Path

from aiohttp import WSMsgType, web

AQUI = Path(__file__).resolve().parent
NOVNC = Path("/usr/share/novnc")
SOQUETE, SENHA, PORTA, UNIDADE = sys.argv[1], Path(sys.argv[2]).read_text().strip(), int(sys.argv[3]), sys.argv[4]
NOME = sys.argv[5]
BOLACHA = f"robo_{NOME.lower()}"
COM_EMAIL = "O e-mail já está escrito. Você digita a senha e o código, se pedirem."
SEM_EMAIL = "Toque no campo, escreva aqui em cima e toque em Enviar."
ENTRADAS = set()
ERROS = []
MAXIMO_DE_ERROS = 15
CABECALHOS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY"}


def dentro(pedido):
    return pedido.cookies.get(BOLACHA) in ENTRADAS


def escrito(nome):
    texto = (AQUI / nome).read_text(encoding="utf-8")
    return texto if NOME == "Facebook" else texto.replace("Facebook", NOME).replace(COM_EMAIL, SEM_EMAIL)


def pagina(nome):
    return web.Response(text=escrito(nome), content_type="text/html", headers=CABECALHOS)


async def inicio(pedido):
    return pagina("tela.html" if dentro(pedido) else "entrar.html")


async def entrar(pedido):
    if len(ERROS) >= MAXIMO_DE_ERROS:
        return web.Response(status=429, text="Muitas tentativas. Peça para ligar a página de novo.", charset="utf-8")
    dado = str((await pedido.post()).get("senha", "")).strip().lower()
    if not secrets.compare_digest(dado.encode(), SENHA.encode()):
        ERROS.append(1)
        await asyncio.sleep(2)
        raise web.HTTPSeeOther("./?errada")
    ficha = secrets.token_urlsafe(32)
    ENTRADAS.add(ficha)
    resposta = web.HTTPSeeOther("./")
    resposta.set_cookie(BOLACHA, ficha, httponly=True, secure=True, samesite="Strict", max_age=4 * 3600)
    return resposta


async def novnc(pedido):
    if not dentro(pedido):
        raise web.HTTPForbidden
    alvo = (NOVNC / pedido.match_info["resto"]).resolve()
    if not alvo.is_file() or not any(alvo.is_relative_to((NOVNC / p).resolve()) for p in ("core", "vendor")):
        raise web.HTTPNotFound
    return web.FileResponse(alvo, headers={"Content-Type": "text/javascript; charset=utf-8"})


async def tela(pedido):
    origem = pedido.headers.get("Origin", "")
    if not dentro(pedido) or origem.split("://")[-1] != pedido.headers.get("Host", ""):
        raise web.HTTPForbidden
    para_fora = web.WebSocketResponse(protocols=("binary",), max_msg_size=0, heartbeat=20)
    await para_fora.prepare(pedido)
    leitor, escritor = await asyncio.open_unix_connection(SOQUETE)

    async def da_tela():
        while dados := await leitor.read(65536):
            await para_fora.send_bytes(dados)
        await para_fora.close()

    tarefa = asyncio.create_task(da_tela())
    try:
        async for recado in para_fora:
            if recado.type is WSMsgType.BINARY:
                escritor.write(recado.data)
                await escritor.drain()
    finally:
        tarefa.cancel()
        escritor.close()
    return para_fora


async def desligar(pedido):
    if not dentro(pedido) or pedido.headers.get("X-Pedido") != "desligar":
        raise web.HTTPForbidden
    asyncio.get_running_loop().call_later(1, subprocess.Popen, ["systemctl", "--user", "--no-block", "stop", UNIDADE])
    return web.Response(text="ok")


app = web.Application()
app.add_routes(
    [
        web.get("/", inicio),
        web.post("/entrar", entrar),
        web.get("/novnc/{resto:.+}", novnc),
        web.get("/ws", tela),
        web.post("/desligar", desligar),
    ]
)
web.run_app(app, host="127.0.0.1", port=PORTA, access_log=None, print=None, shutdown_timeout=2)
