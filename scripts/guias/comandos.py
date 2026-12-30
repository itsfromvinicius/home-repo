import ast

from scripts.guias.arvore import Falha

CLI = "scripts/video/cli.py"


def arquivo_do_modulo(arvore, modulo):
    base = modulo.replace(".", "/")
    for caminho in (f"{base}.py", f"{base}/__main__.py", f"{base}/__init__.py"):
        if caminho in arvore.arquivos:
            return caminho
    return None


def _importados(arvore, no):
    achados = {}
    for filho in ast.walk(no):
        if not isinstance(filho, ast.ImportFrom) or not (filho.module or "").startswith("scripts"):
            continue
        for nome in filho.names:
            arquivo = arquivo_do_modulo(arvore, f"{filho.module}.{nome.name}")
            achados[nome.asname or nome.name] = arquivo or arquivo_do_modulo(arvore, filho.module)
    return achados


class _Cli:
    def __init__(self, arvore, fonte):
        modulo = ast.parse(fonte)
        self.arvore = arvore
        self.funcoes = {no.name: no for no in modulo.body if isinstance(no, ast.FunctionDef)}
        topo = ast.Module([no for no in modulo.body if isinstance(no, ast.ImportFrom)], [])
        self.imports = _importados(arvore, topo)
        self.tabelas = {
            alvo.id: no.value
            for no in modulo.body
            if isinstance(no, ast.Assign) and isinstance(no.value, ast.Dict)
            for alvo in no.targets
            if isinstance(alvo, ast.Name)
        }

    def chamados(self, no, vistos):
        locais = {**self.imports, **_importados(self.arvore, no)}
        arquivos = set()
        for filho in ast.walk(no):
            if not isinstance(filho, ast.Call):
                continue
            alvo = filho.func
            while isinstance(alvo, ast.Attribute):
                alvo = alvo.value
            nome = getattr(alvo, "id", None)
            if nome in locais:
                arquivos.add(locais[nome])
            elif nome in self.funcoes and nome not in vistos:
                vistos.add(nome)
                arquivos |= self.chamados(self.funcoes[nome], vistos)
        return arquivos - {None}

    def do_laco(self):
        tabela = self.tabelas["DO_LACO"]
        for chave, valor in zip(tabela.keys, tabela.values):
            yield chave.value, {self.imports.get(valor.id)} - {None}

    def da_tabela(self):
        tabela = self.tabelas["COMANDOS"]
        for chave, valor in zip(tabela.keys, tabela.values):
            no = self.funcoes[valor.id] if isinstance(valor, ast.Name) else valor
            yield chave.value, self.chamados(no, set())

    def do_despacho(self):
        for no in ast.walk(self.funcoes.get("despachar", ast.Module([], []))):
            if not isinstance(no, ast.If) or not isinstance(no.test, ast.Compare):
                continue
            lista = no.test.comparators[0]
            if isinstance(lista, ast.List) and len(lista.elts) == 1:
                yield lista.elts[0].value, self.chamados(ast.Module(no.body, []), set())


def comandos(arvore):
    fonte = arvore.ler(CLI)
    if fonte is None:
        return {}
    try:
        cli = _Cli(arvore, fonte)
        return dict([*cli.do_laco(), *cli.da_tabela(), *cli.do_despacho()])
    except (SyntaxError, KeyError, AttributeError) as erro:
        raise Falha("não entendi os comandos em scripts/video/cli.py") from erro
