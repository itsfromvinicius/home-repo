import json, os, sqlite3, subprocess, sys, time
from datetime import datetime, timedelta
from pathlib import Path
from playwright.sync_api import sync_playwright
D = Path(__file__).parent; NOVA = str(D / "janela/login.sh"); USO = str(D / "em-uso-teste/login.sh"); CASA = Path.home(); CORRE = Path(os.environ["XDG_RUNTIME_DIR"])
POSTS = CASA / "video-dados/persona/posts/robo-pc.json"; AVISOS = CASA / "avisos"
def sh(c): return subprocess.run(c, shell=True, capture_output=True, text=True).stdout.strip()
def cmd(*a):
    r = subprocess.run(a, capture_output=True, text=True, timeout=200); o = (r.stdout + r.stderr).strip()
    print(">", *[x.split("/")[-2] + "/login.sh" if x.endswith("login.sh") else x for x in a], "=>", r.returncode, o.replace("\n", " | "), flush=True); return r.returncode, o
def post(minutos):
    POSTS.write_text(json.dumps({"novo": {"fase": "marcado", "quando": (datetime.now().astimezone() + timedelta(minutes=minutos)).isoformat()}} if minutos else {}))
def ativo(u): return sh(f"systemctl --user is-active {u}") == "active"
def limpo(quando):
    fim = time.time() + 25
    while True:
        s = [str(f) for rede in ("facebook", "tiktok") for f in (CASA / f".local/share/robo-{rede}/senha", CORRE / f"robo-{rede}/entrada.html") if f.exists()]
        v = sh("pgrep -af '[s]hare/robo-(facebook|tiktok)/perfil|[X]vfb :9[78]|[v]igia.sh'"); p = sh("ss -ltnH 'sport = :9237 or sport = :9238 or sport = :4541 or sport = :4542'")
        if not (s or v or p) or time.time() > fim: break
        time.sleep(.5)
    print("limpo,", quando, "=>", not (s or v or p), s, v[:300], p, flush=True); assert not (s or v or p), quando
def cookies(rede):
    c = sqlite3.connect(f"file:{CASA}/.local/share/robo-{rede}/perfil/Default/Cookies?mode=ro", uri=True); return {h for (h,) in c.execute("select host_key from cookies")}
def tiktok():
    limpo("antes do TikTok"); post(59); c, o = cmd(NOVA, "tiktok", "ligar"); assert c == 1 and "novo sai" in o; limpo("post em 59 min"); post(0)
    c, o = cmd(NOVA, "tiktok", "ligar"); assert c == 0 and ":8475/" in o, o
    c, o = cmd(NOVA, "ligar"); assert c == 1 and "JÁ EM USO" in o; c, o = cmd(NOVA, "abrir-porta"); assert c == 1 and "JÁ EM USO" in o
    c, o = cmd(NOVA, "tiktok", "roteiro"); assert c == 1 and "RECUSADO" in o; assert ativo("robo-tiktok-vigia")
    senha = (CASA / ".local/share/robo-tiktok/senha").read_text().strip(); u = "http://127.0.0.1:4542"
    with sync_playwright() as pw:
        n = pw.chromium.launch(channel="chrome"); p = n.new_page(viewport={"width": 390, "height": 844}); p.goto(u); assert "Login no TikTok" in p.content()
        r = p.request.post(u + "/entrar", form={"senha": senha}, max_redirects=0); v = r.headers["set-cookie"].split(";")[0].split("=", 1); assert v[0] == "robo_tiktok"
        p.context.add_cookies([{"name": v[0], "value": v[1], "url": u}]); p.goto(u)
        p.wait_for_function("document.getElementById('e')?.textContent.startsWith('Toque no campo')", timeout=30000); assert "Facebook" not in p.content(); time.sleep(5)
        q = p.locator("#t canvas").bounding_box(); e = q["width"] / 540
        def toca(x, y): p.mouse.click(q["x"] + x * e, q["y"] + y * e); time.sleep(.7)
        p.screenshot(path=D / "t1-login.png"); toca(200, 199); p.fill("#c", "abc"); p.click("#enviar"); time.sleep(1); toca(200, 273); time.sleep(3); p.screenshot(path=D / "t2-dentro.png")
        p.on("dialog", lambda d: d.accept()); p.click("#fim"); time.sleep(5); n.close()
    limpo("depois do Terminei"); print("cookies tiktok:", cookies("tiktok"), "| facebook:", cookies("facebook")); assert not any("facebook" in h for h in cookies("tiktok")) and not any("tiktok" in h for h in cookies("facebook"))
    robo = f'''
import sys; sys.path.insert(0, {str(D.parent)!r})
from pathlib import Path
from scripts.robo_facebook import chrome
chrome.LOGIN = Path({NOVA!r})
with chrome.navegador(9000, "tiktok") as p:
    p.goto("https://www.tiktok.com/"); print(p.title())
'''
    r = subprocess.run([sys.executable, "-c", robo], capture_output=True, text=True); print("robô no TikTok, conta ainda aberta =>", r.stdout.strip(), r.stderr[-300:]); assert r.stdout.strip() == "HOME"; limpo("depois do robô")
def fechou(nome, chrome, t):
    while ativo(f"robo-{nome}-login") or ativo(f"robo-{nome}-chrome") or sh(f"pgrep -f '[s]hare/robo-{nome}/perfil'"): time.sleep(.1); assert time.time() - t < 200
    s = time.time() - t; a = AVISOS.read_text().count("FECHEI") if AVISOS.exists() else 0; print(f"{chrome}: página e Chrome fechados em {s:.1f}s; avisos começados até aí: {a}", flush=True); return s, a
def vigia(nome):
    AVISOS.unlink(missing_ok=True); assert cmd(NOVA, nome, "ligar")[0] == 0; post(30); time.sleep(14); assert "Continua aberta" in AVISOS.read_text() and ativo(f"robo-{nome}-chrome"); print("post em 30: avisou, aberta")
    time.sleep(62); post(19); t = time.time(); fechou(nome, f"{nome}, post em 19", t); time.sleep(65); limpo(f"vigia do {nome}"); assert AVISOS.read_text().count("FECHEI") == 2; post(0)
def mistura(lento):
    AVISOS.unlink(missing_ok=True); assert cmd(USO, "ligar")[0] == 0; assert (CASA / ".local/share/robo-facebook/senha").exists(); assert not ativo("robo-facebook-vigia")
    if lento: tranca = subprocess.Popen(["flock", str(CORRE / "robo-facebook/tranca"), "sleep", "60"]); time.sleep(1)
    lanca = ["systemd-run", "--user", "--collect", "--quiet", "--unit=robo-facebook-vigia", f"--setenv=PATH={os.environ['PATH']}", "--", str(D / "janela/vigia.sh"), "facebook", "robo-facebook-login.service", "robo-facebook-chrome.service", "99999999", "60", USO, "parar"]
    t = time.time(); assert subprocess.run(lanca).returncode == 0; assert subprocess.run(lanca, capture_output=True).returncode != 0; print("segundo vigia: recusado pelo systemd")
    s, a = fechou("facebook", f"pasta em uso + vigia do ramo, comando lento={lento}", t); assert a == 0 and s < 20
    if lento: tranca.wait()
    time.sleep(70); assert AVISOS.read_text().count("FECHEI") == 2; limpo("mistura")
if __name__ == "__main__":
    tiktok(); vigia("tiktok"); vigia("facebook"); mistura(False); mistura(True); print("ENSAIO DAS REDES OK")
