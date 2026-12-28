import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from scripts.coletor import guarda

from . import conta, sininho_pagina, site

ARQUIVO = "x-notificacoes.jsonl"
PERFIL = Path.home() / ".config/posts-x/notificacoes-leitura"
PERFIL_LINK = re.compile(r"/([A-Za-z0-9_]{1,15})")
COMPLEMENTO = {
    "followed you": "seguidor",
    "seguiu você": "seguidor",
    "começou a seguir você": "seguidor",
    "liked your post": "curtida",
    "curtiu seu post": "curtida",
}
REPLY = re.compile(r"(?:replying to|respondendo a) @([A-Za-z0-9_]{1,15})", re.I)
INSTANTE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:Z|[+-][0-9]{2}:[0-9]{2})")
LER = """artigos => artigos.filter(no => !no.parentElement.closest('article')).map(artigo => {
  const embutido = 'article, [data-testid="quoteTweet"], [data-testid="card.wrapper"], [data-testid="tweetText"]';
  const proprio = no => {
    const dentro = no.closest(embutido);
    return dentro === artigo;
  };
  const selecionar = seletor => [...artigo.querySelectorAll(seletor)].filter(proprio);
  const ancora = no => no.closest('a[href]')?.getAttribute('href') || '';
  const texto = no => no.textContent.replace(/\\s+/g, ' ').trim();
  const atores = selecionar('a[href]').map(no => [ancora(no), texto(no)]);
  const relogios = selecionar('time[datetime]').map(no => [ancora(no), no.getAttribute('datetime')]);
  const letras = document.createTreeWalker(artigo, NodeFilter.SHOW_TEXT);
  const cabecalho = [];
  while (letras.nextNode()) {
    const pai = letras.currentNode.parentElement;
    if (proprio(pai) && !pai.closest('time, button, [role="button"]')) cabecalho.push(letras.currentNode.data);
  }
  const respostas = selecionar('a[href]').flatMap(no => {
    if (!texto(no).startsWith('@')) return [];
    return [[ancora(no), texto(no.parentElement)]];
  });
  return {tipo: artigo.dataset.testid, titulo: cabecalho.join(' '), atores, relogios, respostas};
})"""


def _perfil(link):
    achado = PERFIL_LINK.fullmatch(link)
    return achado.group(1).lower() if achado else None


def _hora(valor):
    if not INSTANTE.fullmatch(valor):
        return None
    try:
        return datetime.fromisoformat(valor.replace("Z", "+00:00")).astimezone(timezone.utc).isoformat()
    except (ValueError, OverflowError):
        return None


def _item(tipo, autor, data, post=None):
    if post:
        dono, numero = post
        link = f"{dono}/status/{numero}"
        chave = numero if tipo == "resposta" else f"{tipo}:{autor}:{numero}:{data}"
    else:
        link, chave = autor, f"{tipo}:{autor}:{data}"
    return {"id": chave, "tipo": tipo, "autor": autor, "link": f"{site.BASE}/{link}", "data": data}


def _alvos(linha):
    return {post for link, _ in linha["atores"] if (post := sininho_pagina._post_do_link(link))}


def _marca_resposta(link, texto, dono):
    alvo = REPLY.fullmatch(texto)
    return bool(alvo and alvo.group(1).lower() == dono and _perfil(link) == dono)


def _resposta(linha, dono):
    if not any(_marca_resposta(link, texto, dono) for link, texto in linha["respostas"]):
        return None
    candidatos = {
        (post[0].lower(), post[1], data)
        for link, hora in linha["relogios"]
        if (post := sininho_pagina._post_do_link(link)) and (data := _hora(hora))
    }
    if len(candidatos) != 1:
        return None
    autor, numero, data = candidatos.pop()
    if autor == dono or autor not in {_perfil(link) for link, _ in linha["atores"]}:
        return None
    return _item("resposta", autor, data, (autor, numero))


def _sem_espacos(texto):
    return "".join(texto.split()).casefold()


def _social(linha, dono):
    atores = {autor for link, _ in linha["atores"] if (autor := _perfil(link))}
    if len(atores) != 1 or dono in atores:
        return None
    autor = atores.pop()
    titulo = _sem_espacos(linha["titulo"])
    nomes = {_sem_espacos(nome) for link, nome in linha["atores"] if _perfil(link) == autor and nome.strip()}
    tipos = {tipo for nome in nomes for frase, tipo in COMPLEMENTO.items() if titulo == nome + _sem_espacos(frase)}
    if len(tipos) != 1 or len(linha["relogios"]) != 1:
        return None
    tipo = tipos.pop()
    ((ancora, hora),) = linha["relogios"]
    if ancora or not (data := _hora(hora)):
        return None
    alvos = _alvos(linha)
    if tipo == "seguidor" and not alvos:
        return _item(tipo, autor, data)
    if tipo == "curtida" and len(alvos) == 1:
        alvo, numero = alvos.pop()
        if alvo.lower() == dono:
            return _item(tipo, autor, data, (dono, numero))
    return None


def interpretar(linhas, dono):
    if any(linha["tipo"] not in sininho_pagina.TIPOS for linha in linhas):
        raise site.TelaDiferente("a lista de notificações mudou de formato")
    dono = dono.lower()
    eventos = {}
    for linha in linhas:
        evento = _resposta(linha, dono) if linha["tipo"] == "tweet" else _social(linha, dono)
        if evento:
            eventos.setdefault(evento["id"], evento)
    return list(eventos.values())


def _privado(pasta):
    caminho = pasta / "bruto" / ARQUIVO
    if caminho.is_symlink() or any((pai / ".git").exists() for pai in caminho.resolve().parents):
        raise ValueError("a coleta precisa de uma pasta privada fora do Git")
    return caminho


def _gravados(caminho):
    linhas = caminho.read_text(encoding="utf-8").splitlines() if caminho.exists() else []
    return {json.loads(linha)["id"]: linha for linha in linhas}


def _registrar(caminho, gravados, eventos):
    novos = [json.dumps(evento, ensure_ascii=False) for evento in eventos if evento["id"] not in gravados]
    if novos:
        guarda.trocar(caminho, "\n".join([*gravados.values(), *novos]) + "\n")
    return len(novos)


def rodada(pasta, perfil, *, base=site.BASE, espera=site.ESPERA_MS):
    caminho = _privado(pasta)
    with guarda.tranca(caminho.parent / ".x-notificacoes", esperar=False):
        gravados = _gravados(caminho)
        linhas = sininho_pagina.capturar(base, perfil, espera, LER)
        eventos = interpretar(linhas, conta.ARROBA)
        novos = _registrar(caminho, gravados, eventos)
    return {"cartoes": len(linhas), "eventos_unicos": len(eventos), "novos": novos}


def main():
    parser = argparse.ArgumentParser(description="Lê uma vez a página de notificações do X, sem clicar.")
    parser.add_argument("--pasta", type=Path, required=True, help="pasta privada da persona, fora do Git")
    argumentos = parser.parse_args()
    if not site.com_sessao(PERFIL):
        parser.exit(2, "Falta autenticar o perfil separado de leitura. Nenhuma página foi aberta.\n")
    try:
        resumo = rodada(argumentos.pasta, PERFIL)
    except (site.TelaDiferente, ValueError, OSError, KeyError) as erro:
        parser.exit(2, f"Captura interrompida ({type(erro).__name__}); não houve retentativa.\n")
    print(json.dumps(resumo))


if __name__ == "__main__":
    main()
