import json,subprocess,sys,time,os
INICIO=time.time()
from pathlib import Path
from playwright.sync_api import Error, sync_playwright
D=Path(__file__).parent; L=str(D/"janela/login.sh"); senha=(Path.home()/".local/share/ensaio-facebook/senha").read_text().strip()
def cmd(*a):
    r=subprocess.run([L,*a],capture_output=True,text=True,timeout=120); o=(r.stdout+r.stderr).strip(); print('>',*a,'=>',o,flush=True); return o
def cookies(quando):
    import sqlite3
    f=Path.home()/".local/share/ensaio-facebook/perfil/Default/Cookies"
    c=sqlite3.connect(f"file:{f}?mode=ro",uri=True); print("cookies =>",quando,c.execute("select host_key,name,is_persistent,length(encrypted_value),expires_utc from cookies where host_key like '%facebook%'").fetchall(),flush=True)
def pedir(*a): return cmd("pedir",*a)
def tem(x,y): assert x in y,(x,y)
def main():
    with sync_playwright() as pw:
        n=pw.chromium.launch(channel="chrome"); p=n.new_page(viewport={"width":390,"height":844})
        p.goto("http://127.0.0.1:4551/")
        p.context.add_cookies([])
        p.request.post("http://127.0.0.1:4551/entrar",form={"senha":senha},max_redirects=0)
        r=p.request.post("http://127.0.0.1:4551/entrar",form={"senha":senha},max_redirects=0)
        v=r.headers["set-cookie"].split(";")[0].split("=",1)[1]
        p.context.add_cookies([{"name":"robo_facebook","value":v,"url":"http://127.0.0.1:4551"}]); p.goto("http://127.0.0.1:4551/")
        p.wait_for_function("document.getElementById('e')?.textContent.startsWith('O e-mail')",timeout=30000); time.sleep(5)
        foto=lambda x:p.screenshot(path=D/f"{x}.png")
        q=p.locator("#t canvas").bounding_box(); e=q["width"]/540
        toca=lambda x,y:(p.mouse.click(q["x"]+x*e,q["y"]+y*e),time.sleep(.7))
        def escreve(t): p.fill("#c",t); p.click("#enviar"); time.sleep(1)
        foto("1-login"); tem("não está ligado",pedir("estado")); tem("nada foi fechado",cmd("roteiro")); tem("chrome: active",cmd("estado"))
        toca(200,199); escreve("abc"); foto("2-digitou"); toca(200,273); time.sleep(3); foto("3-dentro")
        cookies("antes"); t=time.time(); aberta=cmd("roteiro"); cookies("depois"); time.sleep(3); pedir("estado"); cookies("3s"); tem("conta aberta: sim",aberta); print("reabriu em %.1fs"%(time.time()-t))
        time.sleep(1); foto("4-reaberto"); assert p.evaluate("document.getElementById('e').textContent").startswith("O e-mail"),"a página caiu na troca"
        tem("business",pedir("abrir","integracoes") + " business"); tem(".png",pedir("foto"))
        tem("explorer",pedir("abrir","explorer")); pedir("tocar","button","Meta App"); tem(".png",pedir("foto"))
        tem("RECUSADO",pedir("tocar","button","Continue"))
        tem("vez do dono",pedir("tocar","button","Generate Access Token")); time.sleep(2); foto("5-consentimento")
        for a in (("foto",),("abrir","explorer"),("tocar","button","Meta App")): tem("vez do dono",pedir(*a))
        pedir("retomar"); tem("RECUSADO",pedir("foto")); pedir("passar")
        if len(sys.argv)>1: input()
        toca(*json.loads(os.environ.get("CAMPO","[200,150]"))); escreve("abc"); foto("6-senha-no-consentimento"); toca(*json.loads(os.environ.get("CONT","[200,220]"))); time.sleep(2); foto("7-voltou")
        pedir("retomar"); o=pedir("foto"); tem("há chave",o)
        tem("combinadas, com Instagram",pedir("levar")); tem("há chave",pedir("foto")); tem("memória",pedir("estender")); tem("não parece uma chave",pedir("guardar")); tem("chave guardada, com Instagram",pedir("guardar")); tem("primeiro: estender",pedir("guardar"))
        portas=subprocess.run("ss -ltnp | grep -E 'chrome|python' | awk '{print $4}'",shell=True,capture_output=True,text=True).stdout; print("portas:",portas.split()); assert not any(x in portas for x in (":9247",":9222",":9237")),portas
        args=subprocess.run("ps -eo args | grep '^/opt/google/chrome/chrome .*ensaio-facebook' | grep -v type=",shell=True,capture_output=True,text=True).stdout; r=[a for a in args.split() if "remote" in a]; print("remote:",r); assert r==["--remote-debugging-pipe"],r
        p.on("dialog",lambda d:d.accept()); p.click("#fim"); time.sleep(6); o=cmd("estado"); assert " active" not in o,o
        casa=Path.home()/".local/share/ensaio-facebook"; corre=Path(os.environ["XDG_RUNTIME_DIR"])/"ensaio-facebook"
        sobras=[str(f) for f in (casa/"senha",corre/"entrada.html",corre/"roteiro",corre/"roteiro.sock",corre/"vnc.sock",corre/"fotos") if f.exists()]; print("sobras:",sobras); assert not sobras,sobras
        vivos=subprocess.run("pgrep -af '[e]nsaio-facebook/perfil|[r]oteiro.py|[X]vfb :96'",shell=True,capture_output=True,text=True).stdout; print("vivos:",vivos); assert not vivos,vivos
        try: p.request.get("http://127.0.0.1:4551/",timeout=2000); raise SystemExit("a página ainda responde")
        except Error: print("a página não responde mais")
        n.close()
    print("ENSAIO OK em %.0fs"%(time.time()-INICIO))

if __name__ == "__main__":
    main()
