import base64
import binascii
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

from scripts.coletor import guarda
from scripts.posts_x import barra, caminho, destino, dono, fila, saiu, texto, vps_video

PAGINA = Path(__file__).with_name("revisar.html")
MAIOR_IMAGEM = 5 * 1024 * 1024
MAIOR_PEDIDO = 8 * 1024 * 1024
MAIS_NOTAS = 100
PNG = b"\x89PNG"
NOME = re.compile(r"[0-9a-f]{12}\.(?:png|mp4)")
SEM_REVISAO = "Texto ainda sem revisão: não dá para postar"
SO_PARA_VER = "Vídeo ainda é só para ver aqui. Nada foi enviado"
SO_PELO_ROBO = "Vídeo sai só pelo Robô. Escolha o Robô. Nada foi enviado"


class Recusa(Exception):
    pass


def _arquivo(pasta):
    return pasta / "revisar/posts.json"


def ler(pasta):
    arquivo = _arquivo(pasta)
    return json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.exists() else {"posts": []}


def gravar(pasta, dados):
    guarda.trocar(_arquivo(pasta), json.dumps(dados, ensure_ascii=False, indent=1))


def guardar_imagem(pasta, conteudo):
    if not conteudo.startswith(PNG) or len(conteudo) > MAIOR_IMAGEM:
        raise Recusa("a imagem precisa ser PNG de até 5 MB")
    return _guardar(pasta, conteudo, ".png")


def guardar_video(pasta, conteudo):
    if not caminho.eh_video(conteudo):
        raise Recusa("o vídeo precisa ser MP4")
    if defeito := vps_video.defeito_do_video(conteudo):
        raise Recusa(f"{defeito}. Nada foi guardado")
    return _guardar(pasta, conteudo, ".mp4")


def defeito_da_parte(pasta, parte):
    arquivo = pasta / "revisar/img" / parte["imagem"]
    return vps_video.defeito_do_arquivo(arquivo) if eh_video(arquivo.name) and arquivo.is_file() else ""


def eh_video(nome):
    return str(nome).endswith(".mp4")


def tem_video(versao):
    return any(parte and eh_video(parte["imagem"]) for parte in (versao, versao.get("resposta")))


def _guardar(pasta, conteudo, extensao):
    nome = hashlib.sha256(conteudo).hexdigest()[:12] + extensao
    destino = guarda.pasta_privada(pasta / "revisar/img") / nome
    destino.write_bytes(conteudo)
    destino.chmod(0o600)
    return nome


def _agora():
    return datetime.now().astimezone()


def _saiu(pasta, post):
    chaves = [texto.igual(v["texto"]) for v in post["versoes"]]
    return saiu.repetido(pasta, _agora(), chaves, post.get("peca"))


def _mesma_versao(marca, post):
    if not marca or post["estado"] != "para revisar":
        return False
    try:
        copia = json.loads(marca.with_suffix(".json").read_text(encoding="utf-8"))
        return copia["id"] == post["id"] and copia["versoes"][-1]["n"] == post["versoes"][-1]["n"]
    except (OSError, ValueError, TypeError, KeyError, IndexError):
        return False


def mostrar(pasta):
    dados = ler(pasta)
    for post in dados["posts"]:
        if _saiu(pasta, post):
            post["estado"] = "postado"
    with barra.conferir(pasta) as notas:
        for post in dados["posts"]:
            post["selo"] = selo_do_cartao(pasta, post)
            _somar_notas(post, notas)
    voltaram = {a.stem: a for a in (pasta / "guardados").glob("*.voltou") if a.is_file()}
    for post in dados["posts"]:
        post.pop("retomada", None)
        if _mesma_versao(voltaram.get(post["id"]), post):
            post["retomada"] = True
    fonte = b"".join(arquivo.read_bytes() for arquivo in (PAGINA, PAGINA.with_suffix(".js")) if arquivo.exists())
    return dados | {"pagina": hashlib.sha256(fonte).hexdigest()[:12]}


_barra = barra.configuracao


def com_barra(pasta, pagina):
    script = _barra(pasta).get("script")
    if not script:
        return pagina
    return pagina.replace(b"</body>", f'<script src="{script}" defer></script>\n</body>'.encode())


def _notas_da_barra(pasta):
    with barra.conferir(pasta) as notas:
        return notas


SEM_NOTAS = hashlib.sha256(b"").hexdigest()


def _versao_da_barra(nota, numero):
    onde, _, versao = nota["ponto"].get("versao", "").partition("@")
    if onde != numero:
        return None
    if re.fullmatch("[0-9a-f]{12}", versao):
        return versao
    if re.fullmatch("[1-9][0-9]*", versao):
        return int(versao)
    raise ValueError("versão da barra inválida para o post")


def selo_da_barra(pasta, numero):
    minhas = []
    for nota in _notas_da_barra(pasta):
        if _versao_da_barra(nota, numero) is not None:
            minhas.append(
                json.dumps(
                    [nota.get("evento"), nota.get("texto"), nota.get("imagens"), nota["ponto"]],
                    sort_keys=True,
                    ensure_ascii=False,
                )
            )
    return hashlib.sha256("\n".join(sorted(minhas)).encode()).hexdigest()


def _somar_notas(post, notas):
    for nota in notas:
        versao = _versao_da_barra(nota, post["id"])
        if versao is None:
            continue
        ponto = nota["ponto"]
        trecho = ponto.get("imagem") or ponto.get("trecho")
        item = {"versao": versao, "alvo": "barra", "trecho": trecho, "comentario": nota["texto"]}
        if isinstance(versao, str):
            item["origem"] = "manual"
        if nota.get("imagens") and not nota["texto"].strip():
            item["so_imagem"] = True
        post["comentarios"].append(item | {"quando": nota.get("hora")})


def registrar(pasta, **fato):
    arquivo = guarda.pasta_privada(pasta / "revisar") / "registro.jsonl"
    linha = {"quando": _agora().isoformat(timespec="seconds")} | {k: str(v)[:2000] for k, v in fato.items()}
    with open(arquivo, "a", encoding="utf-8") as saida:
        saida.write(json.dumps(linha, ensure_ascii=False) + "\n")
    arquivo.chmod(0o600)


def _achar(dados, numero):
    for post in dados["posts"]:
        if post["id"] == numero:
            return post
    raise Recusa("não achei este post")


def _resumo(pasta, parte):
    if not parte or not parte["imagem"]:
        return None
    arquivo = pasta / "revisar/img" / parte["imagem"]
    if not arquivo.is_file():
        return parte["imagem"]
    with arquivo.open("rb") as aberto:
        return hashlib.file_digest(aberto, "sha256").hexdigest()


def selo_da_ideia(pasta, post):
    versao = post["versoes"][-1]
    fonte = fila.PRIVADA if post.get("marca") else "aberta"
    origem = fila.origem_da_ideia(post, fonte, (post["id"], versao["n"]), selo_da_barra(pasta, post["id"]))
    partes = [texto.composto(frase) for frase in textos_de(versao)]
    return fila.selo_dos_resumos(partes, _resumo(pasta, versao), origem, _resumo(pasta, versao.get("resposta")))


def tem_comentario(post):
    n = post["versoes"][-1]["n"]
    return any(c.get("alvo") != "barra" and c.get("versao") == n for c in post.get("comentarios", []))


def selo_do_cartao(pasta, post):
    if "ideia_id" in post:
        return selo_da_ideia(pasta, post)
    visto = selo_da_tela(pasta, post["versoes"][-1])
    notas = selo_da_barra(pasta, post["id"])
    if notas == SEM_NOTAS and not post.get("revogacao") and not tem_comentario(post):
        return visto
    locais = [c for c in post.get("comentarios", []) if c.get("alvo") != "barra"]
    return hashlib.sha256(
        json.dumps([visto, notas, post.get("revogacao"), locais], sort_keys=True).encode()
    ).hexdigest()


def selo_da_tela(pasta, versao):
    vistas = [versao["n"]]
    for parte in filter(None, (versao, versao.get("resposta"))):
        imagem = _resumo(pasta, parte) or parte["imagem"]
        vistas.append([texto.composto(parte["texto"]), imagem])
    return hashlib.sha256(json.dumps(vistas).encode()).hexdigest()


def conferir_sim(pasta, post, pedido):
    if "ideia_id" not in post:
        visto = pedido.get("selo")
        if (
            visto is None
            and not post.get("revogacao")
            and not tem_comentario(post)
            and selo_da_barra(pasta, post["id"]) == SEM_NOTAS
        ):
            return
        if visto != selo_do_cartao(pasta, post):
            raise Recusa("o post mudou. Confira de novo antes de confirmar")
        return
    if not dono.pelo_aparelho():
        raise Recusa("só o dono pode aprovar este texto em Meus Posts")
    if post["estado"] not in ("aprovado", "para revisar") or pedido.get("selo") != selo_da_ideia(pasta, post):
        raise Recusa("abra o cartão e confira de novo a versão atual antes de confirmar")


def ainda_aprovado(pasta, entrada):
    post = next((p for p in ler(pasta)["posts"] if p["id"] == entrada["revisao"]), None)
    if not post or post["estado"] != "aprovado" or post["versoes"][-1]["n"] != entrada["versao"]:
        return False
    if post.get("revogacao") != entrada.get("revogacao"):
        return False
    if "ideia_id" not in post:
        if "ideia_id" in entrada or aviso_texto(post["versoes"][-1]):
            return False
        confirmado = entrada.get("selo_cartao")
        if not confirmado:
            return not tem_comentario(post)
        return confirmado == selo_do_cartao(pasta, post)
    return not aviso_texto(post["versoes"][-1]) and selo_da_ideia(pasta, post) == entrada["selo"]


def aviso_texto(versao):
    return "" if versao.get("checado") is True else SEM_REVISAO


def textos_de(versao):
    return [parte["texto"] for parte in (versao, versao.get("resposta")) if parte]


def _ja_revisado(post, versao):
    return any(not aviso_texto(antiga) and textos_de(antiga) == textos_de(versao) for antiga in post["versoes"])


def nova_versao(post, frase, imagem, mudou):
    n = post["versoes"][-1]["n"] + 1 if post["versoes"] else 1
    post["versoes"].append({"n": n, "texto": frase, "imagem": imagem, "mudou": mudou})
    post["estado"] = "para revisar"
    return n


def _ja_recebido(itens, uid):
    return next((item for item in itens if uid and item.get("uid") == uid), None)


def _segurar(pasta, post):
    atual = _na_pagina_de_postar(pasta)
    if atual and atual.get("revisao") == post["id"]:
        guarda.trocar(pasta / "na-mao.json", json.dumps(atual | {"segurado": True}, ensure_ascii=False))


def _largar_agenda(pasta, numero):
    estado = fila.ler(pasta)
    marcados = [p for p in estado["posts"] if p.get("revisao") == numero and p["estado"] == "aprovado"]
    for item in marcados:
        fila.largar(estado, item)
        fila.gravar(estado, pasta)
    return bool(marcados)


def conferir_que_nao_saiu(pasta, post):
    antigas = [p for p in fila.ler(pasta)["posts"] if p.get("revisao") == post["id"]]
    pela_metade = antigas and 0 < len(antigas[-1]["enviados"]) < len(antigas[-1]["partes"])
    if not pela_metade and _saiu(pasta, post):
        raise Recusa("este post já saiu")
    return bool(pela_metade)


def _conferir_vivo(post):
    if post["estado"] == "recusado":
        raise Recusa("este post está recusado: toque em Recuperar antes")


def notas_novas(post, pedido):
    notas = pedido.get("notas", [pedido])
    if not isinstance(notas, list) or not 0 < len(notas) <= MAIS_NOTAS or not all(isinstance(n, dict) for n in notas):
        raise Recusa("notas ilegíveis")
    novas = []
    for nota in notas:
        if not _ja_recebido([*post["comentarios"], *novas], nota.get("uid")):
            novas.append(nota)
    return novas


def _nota(pedido, quando):
    frase = str(pedido.get("comentario") or "").strip()[:2000]
    if not frase:
        raise Recusa("o comentário está vazio")
    nota = {chave: pedido.get(chave) for chave in ("versao", "alvo", "trecho", "x", "y", "uid")}
    return nota | {"comentario": frase, "quando": quando}


def _no_aviso(nota):
    trecho = f" em «{nota['trecho']}»" if nota["trecho"] else ""
    return f"versão {nota['versao']} ({nota['alvo']}){trecho}: {nota['comentario']}"


def _comentar(pasta, post, pedido):
    novas = notas_novas(post, pedido)
    if not novas:
        return {}, None
    _conferir_vivo(post)
    quando = _agora().isoformat(timespec="seconds")
    notas = [_nota(nova, quando) for nova in novas]
    _segurar(pasta, post)
    post["comentarios"].extend(notas)
    post["revogacao"] = post.get("revogacao", 0) + 1
    post.pop("selo_aprovado", None)
    post["estado"] = "mudando"
    quantas = f", {len(notas)} notas:" if len(notas) > 1 else ""
    return {}, f"x-posts: o dono PEDIU MUDANÇA em {post['id']}{quantas} {' | '.join(map(_no_aviso, notas))}"


def _conferir_base(post, pedido):
    if pedido.get("versao") != post["versoes"][-1]["n"]:
        raise Recusa("chegou uma versão nova. Recarregue a página")
    return post["versoes"][-1]


def _imagem_do_pedido(pasta, post, pedido):
    if pedido.get("imagem_nova"):
        try:
            conteudo = base64.b64decode(str(pedido["imagem_nova"]), validate=True)
        except binascii.Error as erro:
            raise Recusa("imagem ilegível") from erro
        return guardar_imagem(pasta, conteudo)
    conhecidas = ["", *post["opcoes"]["imagens"], *(v["imagem"] for v in post["versoes"])]
    if pedido.get("imagem") not in conhecidas:
        raise Recusa("imagem desconhecida")
    return pedido["imagem"]


def _resposta(base, pedido):
    antiga = base.get("resposta")
    if not antiga:
        return {}
    frase = str(pedido.get("texto2", antiga["texto"])).replace("\r", "").strip()
    if not frase or len(frase) > 1000:
        raise Recusa("o texto da resposta está vazio ou grande demais")
    return {"resposta": antiga | {"texto": frase}}


def _salvar(pasta, post, pedido):
    repetido = _ja_recebido(post["versoes"], pedido.get("uid"))
    if repetido:
        return {"n": repetido["n"]}, None
    _conferir_vivo(post)
    base = post["versoes"][-1] if pedido.get("mesmo_assim") is True else _conferir_base(post, pedido)
    frase = str(pedido.get("texto", base["texto"])).replace("\r", "").strip()
    if not frase or len(frase) > 1000:
        raise Recusa("o texto está vazio ou grande demais")
    imagem = _imagem_do_pedido(pasta, post, pedido) if "imagem" in pedido or "imagem_nova" in pedido else base["imagem"]
    resposta = _resposta(base, pedido)
    mudancas = (("texto", frase != base["texto"]), ("imagem", imagem != base["imagem"]))
    mudancas += (("resposta", resposta.get("resposta") != base.get("resposta")),)
    trocas = [nome for nome, mudou in mudancas if mudou]
    if not trocas:
        raise Recusa("nada mudou")
    _segurar(pasta, post)
    n = nova_versao(post, frase, imagem, "você trocou: " + " e ".join(trocas))
    post["versoes"][-1] |= resposta | {"uid": pedido.get("uid")}
    if _ja_revisado(post, post["versoes"][-1]):
        post["versoes"][-1]["checado"] = True
    return {"n": n}, f"x-posts: o dono SALVOU {' e '.join(trocas)} na versão {n} de {post['id']} (página de revisar)"


def _na_pagina_de_postar(pasta):
    arquivo = pasta / "na-mao.json"
    return json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.exists() else None


def _ocupada(pasta, post):
    atual = _na_pagina_de_postar(pasta)
    if not atual or atual.get("revisao") in (None, post["id"]):
        return False
    return not saiu.repetido(pasta, _agora(), [texto.igual(atual["texto"])], atual.get("peca"))


def _para_postar(parte):
    return {"texto": parte["texto"], "imagem": parte["imagem"] and "revisar/img/" + parte["imagem"]}


def _conferir_que_pode_sair(pasta, versao):
    if tem_video(versao) and not destino.aceita_video(pasta):
        raise Recusa(SO_PARA_VER)
    if aviso_texto(versao):
        raise Recusa(SEM_REVISAO)
    for parte in filter(None, (versao, versao.get("resposta"))):
        if texto.tamanho(parte["texto"]) > texto.LIMITE:
            raise Recusa(f"tem {texto.tamanho(parte['texto'])} caracteres e o X só aceita {texto.LIMITE}")
        if defeito := defeito_da_parte(pasta, parte):
            raise Recusa(f"{defeito}. Nada foi enviado")


def registrar_sim(pasta, post):
    post["estado"] = "aprovado"
    post["selo_aprovado"] = selo_do_cartao(pasta, post)


def _aprovar(pasta, post, pedido):
    conferir_sim(pasta, post, pedido)
    _conferir_vivo(post)
    pela_metade = conferir_que_nao_saiu(pasta, post)
    versao = _conferir_base(post, pedido)
    _conferir_que_pode_sair(pasta, versao)
    saiu_da_agenda = post["estado"] != "aprovado" and _largar_agenda(pasta, post["id"])
    registrar_sim(pasta, post)
    na_fila = _ocupada(pasta, post)
    if tem_video(versao):
        _segurar(pasta, post)
    elif not na_fila and not pela_metade:
        novo = _para_postar(versao) | {"peca": post.get("peca")}
        if versao.get("resposta"):
            novo["resposta"] = _para_postar(versao["resposta"])
        novo["selo_aprovado"] = post["selo_aprovado"]
        guarda.trocar(pasta / "na-mao.json", json.dumps(novo | {"revisao": post["id"]}, ensure_ascii=False))
    resposta = {"na_fila": na_fila} | ({"tirado_da_agenda": True} if saiu_da_agenda else {})
    agenda = ", SAIU DA AGENDA: marcar de novo" if saiu_da_agenda else ""
    return resposta, f"x-posts: o dono APROVOU a versão {versao['n']} de {post['id']} (nada publicado{agenda})"


def _recusar(pasta, post, pedido):
    _conferir_base(post, pedido)
    if _saiu(pasta, post):
        raise Recusa("este post já saiu")
    _segurar(pasta, post)
    post["revogacao"] = post.get("revogacao", 0) + 1
    post.pop("selo_aprovado", None)
    post["estado"] = "recusado"
    return {}, f"x-posts: o dono RECUSOU {post['id']}"


def _recuperar(pasta, post, pedido):
    if post["estado"] != "recusado":
        raise Recusa("este post não está recusado")
    post["estado"] = "para revisar"
    return {}, f"x-posts: o dono RECUPEROU {post['id']}"


ACOES = {"comentar": _comentar, "salvar": _salvar, "aprovar": _aprovar, "recusar": _recusar, "recuperar": _recuperar}


def agir(pasta, acao, pedido):
    if acao not in ACOES:
        raise Recusa("não existe")
    with guarda.tranca(pasta), barra.conferir(pasta):
        dados = ler(pasta)
        post = _achar(dados, pedido.get("id"))
        resposta = ACOES[acao](pasta, post, pedido)
        gravar(pasta, dados)
    return resposta
