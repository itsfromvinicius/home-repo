import ast
from collections import Counter

PULOS = ("skip", "skipIf", "skipUnless", "skipTest", "SkipTest", "expectedFailure", "xfail", "skipif", "importorskip")
DESVIOS = (ast.Return, ast.If, ast.IfExp, ast.Try, ast.With, ast.While, ast.For, ast.Raise, ast.Lambda)
GANCHOS = ("load_tests", "setUpModule", "run", "__unittest_skip__", "__test__")
FUNCOES = (ast.FunctionDef, ast.AsyncFunctionDef)


def nome_de(no):
    return getattr(no, "id", None) or getattr(no, "attr", None) or getattr(no, "name", None) or ""


def eh_assercao(no):
    if isinstance(no, ast.Assert):
        return True
    return isinstance(no, ast.Call) and nome_de(no.func).startswith(("assert", "fail"))


def testes_de(arvore):
    achados = []

    def andar(corpo, caminho):
        for no in corpo:
            if isinstance(no, ast.ClassDef):
                andar(no.body, (*caminho, no.name))
            elif isinstance(no, FUNCOES) and no.name.startswith("test"):
                achados.append(((*caminho, no.name), no))

    andar(arvore.body, ())
    return achados


def assercoes(no):
    return Counter(ast.dump(filho) for filho in ast.walk(no) if eh_assercao(filho))


def desvios(no):
    achados = [filho for filho in ast.walk(no) if isinstance(filho, DESVIOS)]
    return Counter((type(filho).__name__, _condicao(filho)) for filho in achados)


def _condicao(no):
    condicao = getattr(no, "test", None) or getattr(no, "iter", None)
    return ast.dump(condicao) if condicao else ""


def enfeites(no):
    return [ast.dump(enfeite) for enfeite in no.decorator_list]


def pulos(arvore):
    usados = [nome_de(no) for no in ast.walk(arvore) if isinstance(no, (ast.Name, ast.Attribute, ast.alias))]
    criados = [nome_de(no) for no in ast.walk(arvore) if isinstance(no, FUNCOES)]
    trocados = [no.id for no in ast.walk(arvore) if isinstance(no, ast.Name) and isinstance(no.ctx, ast.Store)]
    return Counter([n for n in usados if n in PULOS] + [n for n in criados + trocados if n in GANCHOS])


def classes(arvore):
    return {
        no.name: [ast.dump(base) for base in no.bases] + enfeites(no)
        for no in ast.walk(arvore)
        if isinstance(no, ast.ClassDef)
    }


def teste_piorou(velho, novo):
    return bool(
        assercoes(velho) - assercoes(novo) or desvios(novo) - desvios(velho) or enfeites(velho) != enfeites(novo)
    )


def enfraqueceu(antes, depois):
    try:
        velha, nova = ast.parse(antes), ast.parse(depois)
    except (SyntaxError, ValueError):
        return True
    novos = testes_de(nova)
    por_nome = dict(novos)
    if len(por_nome) != len(novos) or pulos(nova) - pulos(velha):
        return True
    if any(not assercoes(no) for caminho, no in novos if caminho not in dict(testes_de(velha))):
        return True
    de_antes, de_agora = classes(velha), classes(nova)
    if any(de_agora.get(nome) != valor for nome, valor in de_antes.items()):
        return True
    return any(caminho not in por_nome or teste_piorou(no, por_nome[caminho]) for caminho, no in testes_de(velha))
