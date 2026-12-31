import json
import os
import re
import subprocess
import sys
from html import escape
from pathlib import Path

from scripts.fabrica import entrada, etapa, rodada
from scripts.fabrica.agente import PERMISSOES
from scripts.freios.github_api import Cliente

FORM = """
<form><label>Resposta pública no ticket (sem o prefixo) <textarea required maxlength="8000"></textarea></label>
<button data-lavish-action="responder">Enviar resposta ao GitHub</button>
<output aria-live="polite"></output></form>
<script>
const form=document.querySelector('form'), button=form.querySelector('button'), statusEnvio=form.querySelector('output');
form.onsubmit=async e=>{
 e.preventDefault();
 const resposta=form.querySelector('textarea').value.trim();
 if(!resposta || button.disabled)return;
 button.disabled=true;
 try{
  await window.lavish.queuePrompt(resposta,{tag:'entrevista',element:form,text:'Resposta pública'});
  await window.lavish.sendQueuedPrompts();
  statusEnvio.textContent='Enviada à ponte. Aguarde a confirmação no ticket.';
 }catch{
  statusEnvio.textContent='Não confirmado. Confira o ticket antes de tentar novamente.';
  button.disabled=false;
 }
};
</script>"""


def html(texto, respondida):
    acao = "<strong>Esta rodada já foi respondida.</strong>" if respondida else FORM
    trecho = re.sub(r"<details>.*?</details>", "", texto, flags=re.S)
    return (
        """<!doctype html><html lang="pt-BR" data-lavish-annotate="off"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Entrevista · Fábrica</title>
<style>body{margin:4vh auto;max-width:42rem;padding:1rem;background:#fffaf0;color:#242830;font:18px/1.5 system-ui}
article{white-space:pre-wrap;overflow-wrap:anywhere;margin-bottom:2rem}textarea{width:100%;min-height:8rem;font:inherit}
button,strong{display:block;color:white;background:#075952;padding:1rem;border:none;border-radius:.5rem;font:inherit}
button:disabled{opacity:.6}</style><article>"""
        + escape(trecho.replace("**", "").replace("### ", "").replace("## ", ""))
        + "</article>"
        + acao
        + "</html>"
    )


def sincronizar(atual, pagina, enviar):
    resposta = pagina(atual.texto, bool(atual.resposta))
    if resposta and not atual.resposta:
        enviar(f"Rodada {atual.numero}: {rodada.publico(resposta)}")


def pagina_vps(arquivo, texto, respondida):
    if respondida and not arquivo.exists():
        return
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    novo = html(texto, respondida)
    if not arquivo.exists() or arquivo.read_text(encoding="utf-8") != novo:
        arquivo.write_text(novo, encoding="utf-8")
    if respondida:
        return
    aviso = arquivo.with_suffix(".avisada")
    if not aviso.exists():
        saida = subprocess.run(["lavish-axi", str(arquivo)], capture_output=True, text=True, check=True, timeout=45)
        chave = re.search(r"/session/([0-9a-f]+)", saida.stdout)[1]
        origem = os.environ["ENTREVISTA_ORIGEM"].rstrip("/")
        url = f"{origem}/session/{chave}"
        subprocess.run(
            [sys.executable, "scripts/crew.py", "tell", "chief", f"Entrevista {arquivo.parent.name}: {url}"],
            check=True,
            capture_output=True,
            timeout=120,
        )
        aviso.touch()
    return enviada(arquivo)


def enviada(arquivo):
    estado = Path(os.environ["LAVISH_AXI_STATE_DIR"]) / "state.json"
    sessoes = json.loads(estado.read_text(encoding="utf-8"))["sessions"]
    for s in sessoes.values():
        if s["file"] != str(arquivo):
            continue
        for p in s["prompts"]:
            if p.get("tag") == "entrevista":
                return p["prompt"]


def visitar(git, n, robo):
    rota = f"issues/{n}/comments"

    def pode(u):
        return entrada.permissao_confirmada(git.repositorio, u) in PERMISSOES

    atender(git, n, rodada.ler(git.todas(rota), robo, pode))


def atender(git, n, atual):
    def enviar(texto):
        etapa.privacidade([texto])
        git.pedir("POST", f"issues/{n}/comments", {"body": texto})

    if not atual:
        return
    raiz = Path(".lavish").resolve()
    for arquivo in raiz.glob(f"entrevista-{n}-*/index.html"):
        if arquivo.parent.name != f"entrevista-{n}-{atual.numero}":
            pagina_vps(arquivo, "Rodada anterior", True)
    arquivo = raiz / f"entrevista-{n}-{atual.numero}" / "index.html"
    if atual.fase != "claro":
        sincronizar(atual, lambda texto, fim: pagina_vps(arquivo, texto, fim), enviar)


def main():
    git = Cliente(os.environ)
    robo = entrada.gh("user")["id"]
    for tipo in ("grilling", "wayfinder"):
        varrer(git, robo, tipo)


def varrer(git, robo, tipo):
    pagina = 1
    while True:
        itens = git.pedir("GET", f"issues?labels=agent:{tipo}&state=all&per_page=100&page={pagina}")
        for item in itens:
            if "pull_request" not in item:
                visitar(git, int(item["number"]), robo)
        if len(itens) < 100:
            break
        pagina += 1


if __name__ == "__main__":
    main()
