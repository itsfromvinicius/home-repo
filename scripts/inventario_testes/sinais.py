import ast

IGUALDADE = {
    "assertEqual",
    "assertNotEqual",
    "assertIs",
    "assertIsNot",
    "assertAlmostEqual",
    "assertNotAlmostEqual",
    "assertListEqual",
    "assertDictEqual",
    "assertSetEqual",
    "assertTupleEqual",
    "assertSequenceEqual",
    "assertCountEqual",
    "assertMultiLineEqual",
}
DE_UM_VALOR = {"assertTrue", "assertFalse", "assertIsNone", "assertIsNotNone"}
GENERICAS = {
    "abs",
    "bool",
    "bytes",
    "dict",
    "os.path.dirname",
    "json.dumps",
    "float",
    "int",
    "len",
    "list",
    "json.loads",
    "max",
    "min",
    "os.path.normpath",
    "os.path.realpath",
    "pathlib.Path",
    "repr",
    "round",
    "set",
    "sorted",
    "str",
    "sum",
    "tuple",
    "type",
    "os.path.join",
}
METODOS = {"get", "join", "read_bytes", "read_text"}
PULOS = {"skip", "skipIf", "skipUnless", "expectedFailure"}
MOTIVOS = {
    "assert-constante": "só há constantes na asserção; conferir se ela pode falhar",
    "mesma-expressao": "a mesma expressão dos dois lados; pode provar determinismo ou idempotência",
    "mesma-funcao": "o esperado pode vir da própria função testada; comparar duas entradas também é controle legítimo",
}


def _nome(no):
    if isinstance(no, ast.Attribute):
        return no.attr
    return no.id if isinstance(no, ast.Name) else ""


def _constante(no):
    if isinstance(no, ast.UnaryOp):
        return _constante(no.operand)
    if isinstance(no, (ast.Tuple, ast.List, ast.Set)):
        return all(_constante(item) for item in no.elts)
    if isinstance(no, ast.Dict):
        return all(_constante(item) for item in no.keys + no.values)
    if isinstance(no, ast.Compare):
        return all(_constante(item) for item in [no.left, *no.comparators])
    return isinstance(no, ast.Constant)


def _lados(teste, operadores=(ast.Eq, ast.Is)):
    if isinstance(teste, ast.Compare) and len(teste.ops) == 1 and isinstance(teste.ops[0], operadores):
        return [teste.left, teste.comparators[0]]
    return [teste]


def _comparados(no):
    if isinstance(no, ast.Assert):
        return _lados(no.test)
    if not isinstance(no, ast.Call) or not isinstance(no.func, ast.Attribute):
        return []
    if no.func.attr in IGUALDADE and len(no.args) >= 2:
        return no.args[:2]
    if no.func.attr == "assertTrue" and no.args:
        return _lados(no.args[0])
    if no.func.attr == "assertFalse" and no.args:
        return _lados(no.args[0], (ast.NotEq, ast.IsNot))
    return no.args[:1] if no.func.attr in DE_UM_VALOR else []


def _atribuidas_uma_vez(funcao):
    escritas, valores = {}, {}
    for no in ast.walk(funcao):
        if isinstance(no, ast.Name) and isinstance(no.ctx, ast.Store):
            escritas[no.id] = escritas.get(no.id, 0) + 1
        if isinstance(no, ast.Assign) and len(no.targets) == 1 and isinstance(no.targets[0], ast.Name):
            valores[no.targets[0].id] = no.value
    return {nome: valor for nome, valor in valores.items() if escritas[nome] == 1}


def _importados(arvore):
    nomes = {}
    for no in ast.walk(arvore):
        if isinstance(no, ast.ImportFrom):
            modulo = "." * no.level + (no.module or "")
            nomes.update({item.asname or item.name: f"{modulo}.{item.name}" for item in no.names})
        if isinstance(no, ast.Import):
            nomes.update({item.asname: item.name for item in no.names if item.asname})
            inteiros = [item.name for item in no.names if not item.asname]
            raizes = [nome.partition(".")[0] for nome in inteiros]
            nomes.update({nome: nome for nome in inteiros + raizes})
    return nomes


def _generica(funcao, importados):
    raiz, ponto, resto = ast.unparse(funcao).partition(".")
    if f"{importados.get(raiz, raiz)}{ponto}{resto}" in GENERICAS:
        return True
    return isinstance(funcao, ast.Attribute) and funcao.attr in METODOS and ast.unparse(funcao.value) not in importados


def _espera_diferenca(no):
    return isinstance(no, ast.Call) and "Not" in _nome(no.func)


def _sinal(no, lados, locais, importados):
    if all(_constante(lado) for lado in lados):
        return "assert-constante"
    if len(lados) != 2:
        return None
    esquerda, direita = lados
    if ast.dump(esquerda) == ast.dump(direita):
        return "mesma-expressao"
    if _espera_diferenca(no):
        return None
    origens = [locais.get(lado.id, lado) if isinstance(lado, ast.Name) else lado for lado in lados]
    if not all(isinstance(origem, ast.Call) for origem in origens) or _generica(origens[0].func, importados):
        return None
    return "mesma-funcao" if ast.dump(origens[0].func) == ast.dump(origens[1].func) else None


def assercoes(arvore):
    achados = {}
    importados = _importados(arvore)
    funcoes = [no for no in ast.walk(arvore) if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef))]
    for funcao in funcoes:
        locais = _atribuidas_uma_vez(funcao)
        for no in ast.walk(funcao):
            lados = _comparados(no)
            sinal = _sinal(no, lados, locais, importados) if lados else None
            if sinal:
                achados[(no.lineno, no.col_offset)] = (no.lineno, sinal, funcao.name, MOTIVOS[sinal])
    return [achados[chave] for chave in sorted(achados)]


def _pula(no, apelidos):
    if isinstance(no, ast.Call):
        return _pula(no.func, apelidos)
    return _nome(no) in PULOS | apelidos


def apelidos_de_pulo(arvore):
    nomes = set()
    for no in arvore.body:
        if isinstance(no, ast.Assign) and _pula(no.value, set()):
            nomes.update(_nome(alvo) for alvo in no.targets)
        if isinstance(no, ast.FunctionDef) and not no.name.startswith("test"):
            retornos = [filho.value for filho in ast.walk(no) if isinstance(filho, ast.Return) and filho.value]
            if any(_pula(valor, set()) for valor in retornos):
                nomes.add(no.name)
    return nomes


def _pulo_no_corpo(no):
    if isinstance(no, ast.Call) and _nome(no.func) == "skipTest":
        return True
    if not isinstance(no, ast.Raise) or no.exc is None:
        return False
    return _nome(no.exc.func if isinstance(no.exc, ast.Call) else no.exc) == "SkipTest"


def _pulos_do_no(no, apelidos):
    if _pulo_no_corpo(no):
        return [(no.lineno, "pulado", "", f"pode não rodar: {ast.unparse(no)}")]
    if not isinstance(no, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
        return []
    return [
        (decorador.lineno, "pulado", no.name, f"pode não rodar: @{ast.unparse(decorador)}")
        for decorador in no.decorator_list
        if _pula(decorador, apelidos)
    ]


def pulos(arvore, apelidos):
    return sorted(achado for no in ast.walk(arvore) for achado in _pulos_do_no(no, apelidos))
