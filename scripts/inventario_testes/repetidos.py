import ast

FUNCOES = (ast.FunctionDef, ast.AsyncFunctionDef)


def _e_teste(no):
    return isinstance(no, FUNCOES) and no.name.startswith("test")


def _classe_sem_testes(classe, classes, vistas):
    vistas = vistas | {classe.name}
    partes = [ast.dump(no) for no in classe.bases + classe.keywords + classe.decorator_list]
    partes += [ast.dump(no) for no in classe.body if not _e_teste(no)]
    for base in classe.bases:
        if isinstance(base, ast.Name) and base.id in classes and base.id not in vistas:
            partes.append(_classe_sem_testes(classes[base.id], classes, vistas))
    return "|".join(partes)


def _corpo(funcao):
    corpo = funcao.body[1:] if ast.get_docstring(funcao) is not None else funcao.body
    partes = [funcao.args, *funcao.decorator_list, *corpo]
    return "|".join(ast.dump(no) for no in partes)


def _muda_o_contexto(no):
    if isinstance(no, ast.ClassDef):
        return not any(_e_teste(filho) for filho in no.body)
    return not (isinstance(no, ast.If) and "'__name__'" in ast.dump(no.test))


def _lugar(arquivo, arvore):
    nos = list(ast.walk(arvore))
    if any(isinstance(no, ast.Name) and no.id == "__file__" for no in nos):
        return arquivo
    return arquivo.rpartition("/")[0] if any(getattr(no, "level", 0) for no in nos) else ""


def _testes(arquivo, arvore):
    classes = {no.name: no for no in arvore.body if isinstance(no, ast.ClassDef)}
    modulo = "|".join(ast.dump(no) for no in arvore.body if _muda_o_contexto(no))
    lugar = _lugar(arquivo, arvore)
    for classe in classes.values():
        contexto = (lugar, modulo, _classe_sem_testes(classe, classes, set()))
        for no in classe.body:
            if _e_teste(no):
                yield (_corpo(no), *contexto), (arquivo, no.lineno, no.name)


def repetidos(arvores):
    grupos = {}
    for arquivo, arvore in arvores.items():
        for chave, onde in _testes(arquivo, arvore):
            grupos.setdefault(chave, []).append(onde)
    achados = []
    for primeiro, *outros in grupos.values():
        for arquivo, linha, nome in outros:
            motivo = f"mesmo corpo e mesmo contexto que {primeiro[2]} em {primeiro[0]}:{primeiro[1]}"
            achados.append((arquivo, linha, "corpo-repetido", nome, motivo))
    return sorted(achados)
