#!/usr/bin/env python3
import argparse, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cloudflare_compra as cloudflare  # noqa: E402
import conferir  # noqa: E402
import cotacao  # noqa: E402
import hostinger  # noqa: E402
import vps_site  # noqa: E402
import zona_cf  # noqa: E402
from domain_name import check_domain  # noqa: E402

PERGUNTADO = 5
ESPERA = float(os.environ.get("COMPRAR_ESPERA", "3"))
INICIO = time.monotonic()

USO = """Compra um domínio com o sim do dono e põe o site no ar.
Sem --decisao: cota nos dois fornecedores e manda ao dono a pergunta com botão. Com --decisao: compra só se aquele botão foi o sim, no máximo uma vez,
com a renovação desligada, e segue para DNS, HTTPS e site. Domínio que já é nosso vai direto ao site. Rodar de novo é seguro.
Saídas: 0 no ar; 2 nome inválido ou indisponível; 3 o DNS ainda não propagou (rode de novo); 4 o preço subiu (pergunta nova enviada); 5 pergunta enviada, falta o sim; 6 sem o sim do dono;
7 um passo falhou; 8 falta cartão ou dados do dono; 9 já houve um pedido de compra sem resultado conhecido; 10 certificado; 11 o fornecedor não respondeu."""


def dizer(passo, texto):
    print("[%5.1fs] %s: %s" % (time.monotonic() - INICIO, passo, texto), flush=True)


class Hostinger:
    ja_e_nosso = staticmethod(hostinger.no_portfolio)

    @staticmethod
    def preco(dominio):
        hostinger.conferir_disponivel(dominio)
        achado = hostinger.preco_ao_vivo(dominio)
        return hostinger.dinheiro(achado["first_period_price"]), achado["currency"], hostinger.dinheiro(achado["price"])

    @staticmethod
    def comprar(dominio, valor):
        return hostinger.comprar(dominio, str(valor))


FORNECEDORES = {"hostinger": Hostinger, "cloudflare": cloudflare}


def cotar(nome, dominio):
    fornecedor = FORNECEDORES[nome]
    try:
        if fornecedor.ja_e_nosso(dominio):
            return nome, True, None
        valor, moeda, renovacao = fornecedor.preco(dominio)
        total, depois = cotacao.ate(nome, valor, moeda), cotacao.ate(nome, renovacao, moeda)
        return (
            nome,
            False,
            {
                "dominio": dominio,
                "fornecedor": nome,
                "base": str(valor),
                "moeda": moeda,
                "ate": str(total),
                "renovacao": str(depois),
            },
        )
    except hostinger.Parada as parada:
        return nome, parada.codigo, str(parada)
    except (Exception, SystemExit) as erro:
        return nome, 11, "sem resposta que eu entenda (%s: %s)" % (type(erro).__name__, erro)


def mostrar(nome, situacao, dados):
    if situacao is True:
        dizer(nome, "o domínio já é nosso, sem compra")
    elif situacao is False:
        dizer(
            nome,
            "até %s no primeiro ano (%s %s sem imposto); renovação até %s"
            % (cotacao.em_texto(dados["ate"]), dados["moeda"], dados["base"], cotacao.em_texto(dados["renovacao"])),
        )
    else:
        dizer(nome, "fora: " + dados)


def cotacoes(dominio, nomes):
    with ThreadPoolExecutor() as juntos:
        achadas = list(juntos.map(lambda nome: cotar(nome, dominio), nomes))
    for achada in achadas:
        mostrar(*achada)
    return achadas


def recusar_incerta(dominio):
    if os.path.lexists(hostinger.arquivo_da_trava(dominio)):
        hostinger.parar(
            9,
            "já houve um pedido de compra de %s sem resultado conhecido. Nada foi enviado agora.\nOlhe as contas da Hostinger e da Cloudflare e a fatura do cartão. Só se não houver pedido nem cobrança, apague %s e rode de novo."
            % (dominio, hostinger.arquivo_da_trava(dominio)),
        )


def prontas(dominio, achadas):
    recusas = [(situacao, "%s: %s" % (nome, dados)) for nome, situacao, dados in achadas if situacao is not False]
    for nome, _, dados in sorted((a for a in achadas if a[1] is False), key=lambda a: Decimal(a[2]["ate"])):
        try:
            return dict(dados, cartao=cotacao.faltando(dominio, nome))
        except hostinger.Parada as parada:
            dizer(nome, "não dá para comprar: %s" % parada)
            recusas.append((parada.codigo, "%s: %s" % (nome, parada)))
    hostinger.parar(
        max(r[0] for r in recusas),
        "nenhum fornecedor pode vender %s agora. Nada foi perguntado nem comprado." % dominio,
    )


def pergunta_feita(codigo):
    hostinger.parar(
        PERGUNTADO, "pergunta %s enviada ao dono. Depois do sim: comprar.py <domínio> --decisao %s" % (codigo, codigo)
    )


def comprar_aprovado(dominio, codigo):
    guardada = cotacao.ler(dominio)
    cotacao.exigir_sim(guardada, codigo)
    nome = guardada["fornecedor"]
    atual = cotar(nome, dominio)
    mostrar(*atual)
    if atual[1] is True:
        return nome, False
    recusar_incerta(dominio)
    if atual[1] is not False:
        hostinger.parar(atual[1], "a %s não vende %s agora. Nada foi comprado." % (nome, dominio))
    agora = dict(atual[2], cartao=guardada.get("cartao"))
    subiu = any(Decimal(agora[c]) > Decimal(guardada[c]) for c in ("base", "ate"))
    if subiu or agora["moeda"] != guardada["moeda"]:
        dizer(nome, "o preço subiu depois do sim. Nada foi comprado.")
        hostinger.parar(4, "o preço subiu; pergunta nova %s enviada ao dono." % cotacao.perguntar(agora))
    cotacao.exigir_sim(guardada, codigo)
    cotacao.exigir_chave_do_dns()
    try:
        cobrado = cotacao.cobrado(FORNECEDORES[nome].comprar(dominio, Decimal(agora["base"])))
    except hostinger.Recusada as parada:
        novo = cotacao.perguntar(agora, cotacao.TENTAR)
        hostinger.parar(
            parada.codigo,
            "%s\nNada foi cobrado. Pergunta %s (tentar de novo) enviada ao dono." % (parada, novo),
            parada.situacao,
        )
    if cobrado and cobrado > Decimal(guardada["ate"]):
        dizer(
            "atenção",
            "cobrado %s, acima do até %s que o dono aprovou. Avise o dono com os dois números."
            % (cotacao.em_texto(cobrado), cotacao.em_texto(guardada["ate"])),
        )
    return nome, True


def resolver(dominio, opcoes):
    nomes = [opcoes.fornecedor] if opcoes.fornecedor else list(FORNECEDORES)
    if opcoes.decisao:
        return comprar_aprovado(dominio, opcoes.decisao)
    achadas = cotacoes(dominio, nomes)
    if opcoes.so_preco:
        return None, False
    nossos = [a[0] for a in achadas if a[1] is True]
    if nossos:
        return nossos[0], False
    recusar_incerta(dominio)
    cotacao.exigir_chave_do_dns()
    pergunta_feita(cotacao.perguntar(prontas(dominio, achadas)))


def publicar(dominio, pasta):
    extra = ["--site-dir", pasta] if pasta else []
    for _ in range(100):
        feito = subprocess.run(
            [sys.executable, "-I", os.path.join(HERE, "vps_site.py"), dominio, *extra], capture_output=True, text=True
        )
        for linha in (feito.stdout + feito.stderr).splitlines():
            dizer("site", linha)
        if feito.returncode != 3:
            break
        time.sleep(ESPERA)
    if feito.returncode:
        hostinger.parar(feito.returncode, "o domínio está comprado, mas o site não subiu; o motivo está acima.")


def fechar_o_https(dominio):
    zona_cf.estrito(dominio)
    for nome in (dominio, "www." + dominio):
        codigo = vps_site.espera_resposta("https://%s/" % nome, "200", nome, verificar=True)
        if codigo != "200":
            hostinger.parar(
                7,
                "https://%s/ respondeu %s com o certificado conferido; rode o mesmo comando daqui a pouco"
                % (nome, codigo),
            )


def dns_incerto(dominio):
    return (
        "DNS: NÃO CONFIRMADO. O domínio %s é nosso; rodar o mesmo comando de novo é seguro e não compra outra vez."
        % dominio
    )


def tudo(opcoes):
    try:
        dominio = check_domain(opcoes.dominio)
    except ValueError as erro:
        hostinger.parar(2, erro)
    if opcoes.pasta and not os.path.isdir(opcoes.pasta):
        hostinger.parar(7, "a pasta %s não existe. Nada foi comprado." % opcoes.pasta)
    if opcoes.conferir:
        sys.exit(conferir.conferir(dominio, dizer))
    ip = None
    if not opcoes.so_preco:
        ip = vps_site.ip_desta_vps()
        vps_site.enderecos_do_nginx()
    nome, comprou = resolver(dominio, opcoes)
    if opcoes.so_preco:
        return
    fornecedor = FORNECEDORES[nome]
    if not comprou:
        fornecedor.comprar(dominio, None)
    dizer("compra", "%s é nosso na %s" % (dominio, nome))
    guardada = cotacao.ler(dominio)
    novo = guardada is not None and hostinger.por_fechar(dominio)
    with hostinger.momento(dns_incerto, dominio):
        zona_cf.apontar(dominio, ip, nome, novo)
    dizer("dns", "%s e www apontam para %s" % (dominio, ip))
    publicar(dominio, opcoes.pasta)
    with hostinger.momento(dns_incerto, dominio):
        fechar_o_https(dominio)
    if os.path.lexists(hostinger.arquivo_da_trava(dominio)):
        hostinger.anotar_na_trava(dominio, publicado=True)
    dizer("pronto", "https://%s/ no ar" % dominio)


def main():
    leitor = argparse.ArgumentParser(description=USO, formatter_class=argparse.RawDescriptionHelpFormatter)
    leitor.add_argument("dominio")
    leitor.add_argument("--pasta", help="pasta com o site; sem ela sobe uma página provisória")
    leitor.add_argument("--fornecedor", choices=FORNECEDORES, help="sem isto, o mais barato dos dois")
    leitor.add_argument("--decisao", metavar="Dnn", help="a pergunta que o dono respondeu; sem isto, só pergunta")
    leitor.add_argument("--so-preco", action="store_true", help="mostra os preços e não compra")
    leitor.add_argument("--conferir", action="store_true", help="só lê as duas contas e mostra o que achou; não compra")
    try:
        tudo(leitor.parse_args())
    except hostinger.Parada as parada:
        dizer("PAROU %d" % parada.codigo, str(parada))
        if parada.situacao:
            print(parada.situacao)
        sys.exit(parada.codigo)


if __name__ == "__main__":
    main()
