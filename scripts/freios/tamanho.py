from pathlib import Path

from scripts.freios import divisao
from scripts.freios.contexto import Achado
from scripts.freios.orcamento import BYTES_POR_TOKEN, tokens

ID = "tamanho"
TITULO = "Nenhum arquivo de texto acima do teto de tokens (bytes ÷ 4) nem arquivo de código acima do teto de linhas"
CONSERTO = """Separe o arquivo em arquivos menores antes de commitar:
    1. Liste os grupos do arquivo: funções, componentes ou testes que mudam juntos.
    2. Mova primeiro o grupo que menos depende do resto.
    3. Dê ao arquivo novo o nome do assunto do grupo, na mesma pasta (precos.py, não parte2.py).
    4. Divida os testes junto: os testes do grupo vão para o arquivo de teste dele.
    5. Confira os imports, no arquivo novo e em quem usava o antigo, e rode os testes dos dois.
    6. Repita com o próximo grupo até o arquivo caber no teto.
    Em .md: separe por assunto, um arquivo para cada, e deixe no original um índice com o link de cada um.
    Não esprema linhas nem apague código para caber."""


def contar_linhas(dados):
    if not dados:
        return 0
    return dados.count(b"\n") + (0 if dados.endswith(b"\n") else 1)


def verificar(ctx):
    teto = ctx.limites["tamanho"]
    codigo = set(teto["extensoes_de_codigo"])
    achados = []
    for entrada in ctx.alvos:
        if ctx.excecao(ID, entrada.caminho):
            continue
        dados = ctx.ler(entrada)
        if dados is None or ctx.texto(entrada) is None:
            continue
        achados += _achados_do_arquivo(entrada.caminho, dados, teto, codigo)
    return achados


def propor(ctx, achado):
    try:
        return divisao.propor(ctx, achado.arquivo)
    except Exception:
        return None


def _com_ponto(numero):
    return f"{numero:,}".replace(",", ".")


def _detalhe_em_tokens(dados, teto):
    contagem = f"{_com_ponto(tokens(dados))} tokens, teto {_com_ponto(teto // BYTES_POR_TOKEN)}"
    return f"{contagem} ({len(dados)} bytes, acima do teto de {teto})"


def _achados_do_arquivo(caminho, dados, teto, codigo):
    achados = []
    if len(dados) > teto["bytes_maximos"]:
        achados.append(Achado(ID, caminho, _detalhe_em_tokens(dados, teto["bytes_maximos"]), medida=len(dados)))
    linhas = contar_linhas(dados)
    if Path(caminho).suffix.lower() in codigo and linhas > teto["linhas_maximas"]:
        detalhe = f"{linhas} linhas, acima do teto de {teto['linhas_maximas']}"
        achados.append(Achado(ID, caminho, detalhe, medida=linhas, grupo=caminho + "#linhas"))
    return achados
