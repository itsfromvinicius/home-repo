import json
from datetime import datetime, timezone
from hashlib import sha256

from scripts.coletor import guarda
from scripts.posts_x import escrita_historico as historico
from scripts.posts_x import escrita_pecas as fonte
from scripts.posts_x import revisar


def avaliar(entrada, cache):
    try:
        from scripts.video.escrita import avaliacao
    except ImportError as erro:
        raise revisar.Recusa("Avaliação de escrita indisponível nesta versão.") from erro
    return avaliacao.relatorio(entrada, cache=cache)


def _hash(dados):
    return sha256(json.dumps(dados, sort_keys=True).encode()).hexdigest()


def _ler(arquivo):
    if not arquivo.exists():
        return {"notas": {}, "metas": {}, "atendidas": {}}
    try:
        dados = json.loads(arquivo.read_bytes())
    except ValueError:
        dados = None
    if not isinstance(dados, dict) or not all(isinstance(dados.get(k), dict) for k in ("notas", "metas", "atendidas")):
        raise revisar.Recusa("Não consegui ler as notas de escrita. Não sobrescrevi o histórico.")
    return dados


def entrada(post, formato, versao):
    numero = str(versao["n"])
    contexto = [
        post["id"],
        post.get("texto"),
        versao.get("imagem"),
        (versao.get("resposta") or {}).get("imagem"),
        versao.get("texto"),
        (versao.get("resposta") or {}).get("texto"),
        versao.get("contexto_escrita"),
    ]
    return {
        "item": post["id"],
        "versao": numero,
        "formato": formato,
        "contexto": _hash(contexto),
        "regras": versao.get("regras_escrita") or "posts-v1",
        "pecas": fonte.pecas(versao),
        "codigo": "post",
        "papel": versao.get("revisao_escrita"),
        "avaliacoes": versao.get("avaliacoes", []),
        "notas": [],
    }


def _versao(base, versao, dados, cache):
    numero = base["versao"]
    grupo = _hash([base["item"], base["formato"]])
    base["notas"] = [n for n in dados["notas"].get(grupo, {}).values() if n.get("versao") == numero]
    try:
        relatorio = avaliar(base, cache)
    except (ValueError, KeyError, TypeError, AttributeError) as erro:
        raise revisar.Recusa("Revisão de escrita incompleta. Confira a origem das notas.") from erro
    for peca in relatorio["pecas"]:
        nota = dados["notas"].get(grupo, {}).get(peca["chave"])
        peca["humana"] = nota["nota"] if nota else None
    return relatorio | {
        "versao": numero,
        "leitura": fonte.inteiro(versao) or versao.get("texto_arte") or "",
        "rotulo": versao.get("rotulo", f"Versão {numero}"),
        "mudou": versao.get("mudou", ""),
    }


def _ultimo_pedido(post, anteriores, meta):
    origens = {v["n"] for v in anteriores if type(v["n"]) is int}
    fila = post.get("comentarios", [])
    if not fila or fila[-1].get("versao") not in origens:
        return None, [], None
    origem = fila[-1]["versao"]
    quando = fila[-1].get("quando")
    inicio = len(fila) - 1
    while quando and inicio:
        anterior = fila[inicio - 1]
        if anterior.get("versao") != origem or anterior.get("quando") != quando:
            break
        inicio -= 1
    lote = fila[inicio:]
    pedidos = [n["comentario"] for n in lote if n.get("comentario")]
    return origem, pedidos, _hash([meta, origem, inicio, lote]) if pedidos else None


def _salvar(dados, pedido, versoes, estado):
    selo, comentario, meta, formato, numero = estado
    if not isinstance(pedido, dict) or pedido.get("selo") != selo:
        raise revisar.Recusa("O texto ou as notas mudaram. Reabra a comparação.")
    if "nota" in pedido:
        alvo = pedido.get("versao", versoes[0]["versao"])
        peca = next(
            (p for v in versoes if v["versao"] == alvo for p in v["pecas"] if p["id"] == pedido.get("peca")), None
        )
        nota = pedido["nota"]
        if not peca or (nota is not None and (type(nota) is not int or not 0 <= nota <= 5)):
            raise revisar.Recusa("A nota da peça precisa ser um inteiro entre zero e cinco.")
        grupo = dados["notas"].setdefault(_hash([numero, formato]), {})
        grupo[peca["chave"]] = {
            "versao": alvo,
            "peca": peca["id"],
            "chave": peca["chave"],
            "nota": nota,
            "origem": "dono",
            "criterio": "escolha",
        }
    if "atendida" in pedido:
        if not comentario or pedido["atendida"] is not None and type(pedido["atendida"]) is not bool:
            raise revisar.Recusa("Confira o pedido anterior.")
        dados["atendidas"][comentario] = pedido["atendida"]
    if "acao" in pedido:
        acao = pedido["acao"]
        if not isinstance(acao, str) or acao and acao not in historico.ACOES:
            raise revisar.Recusa("Ação desconhecida.")
        dados["metas"][meta] = {
            "formato": formato,
            "acao_pedida": acao,
            "quando": datetime.now(timezone.utc).isoformat(),
        }


def _montar(pasta, pedido):
    post, formato, base, anteriores = fonte.abrir(pasta, pedido)
    arquivo = pasta / "revisar/escrita.json"
    dados = _ler(arquivo)
    cache = {}

    def emitir(v):
        return _versao(entrada(post, formato, v), v, dados, cache)

    versoes = [emitir(v) for v in [base, *anteriores]]
    meta = historico.identidade(post["id"], base["n"], fonte.inteiro(base))
    origem, pedidos, comentario = _ultimo_pedido(post, anteriores, meta)

    def revisao():
        return _hash(
            [
                post["id"],
                formato,
                versoes,
                comentario,
                dados["metas"].get(meta),
                dados["atendidas"].get(comentario),
            ]
        )

    selo = revisao()
    if "salvar" in pedido:
        _salvar(dados, pedido["salvar"], versoes, (selo, comentario, meta, formato, post["id"]))
        versoes = [emitir(v) for v in [base, *anteriores]]
        selo = revisao()
    atual, *outras = versoes
    acao = dados["metas"].get(meta, base).get("acao_pedida", "")
    recorte = historico.Recorte(formato, bool(base.get("imagem")), acao)
    historico_atual = historico.ler(pasta, post["id"], recorte, dados["metas"])
    _rotulos(post, atual, outras, historico_atual)
    for outra in outras:
        outra["diferencas"] = fonte.diferencas(outra["leitura"], atual["leitura"])
    if "salvar" in pedido:
        guarda.trocar(arquivo, json.dumps(dados, ensure_ascii=False))
    return {
        "atual": atual,
        "outras": outras,
        "historico": historico_atual,
        "origem_pedido": origem,
        "pedidos": pedidos,
        "atendida": dados["atendidas"].get(comentario),
        "selo": selo,
        "acoes": historico.ACOES,
    }


def _rotulos(post, atual, outras, passado):
    versoes = post.get("versoes", [])
    for v in [atual, *outras]:
        if not v["versao"].isdecimal():
            continue
        n = int(v["versao"])
        if n == 1:
            v["rotulo"] += " · original"
        versao = next((x for x in versoes if x["n"] == n), None)
        if versao and (
            v is atual
            and post.get("estado") == "aprovado"
            or any(
                x.get("decisao") == "aprovou" and x.get("versao") == n and x.get("texto") == fonte.inteiro(versao)
                for x in passado["escolhas"]
            )
        ):
            v["rotulo"] += " · aprovada"


def relatorio(pasta, pedido):
    if "salvar" not in pedido:
        return _montar(pasta, pedido)
    with guarda.tranca(pasta):
        return _montar(pasta, pedido)
