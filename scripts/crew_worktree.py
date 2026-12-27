import sys

Fail = None
crew = None


def livre(git, nome):
    numero, tentativa = 1, nome
    while git("for-each-ref", "refs/heads/" + tentativa, "refs/remotes/origin/" + tentativa).strip():
        numero += 1
        tentativa = "%s-%d" % (nome, numero)
    return tentativa


def escolher_ramo(git, meta):
    ramo, ref = meta["branch"], "refs/heads/" + meta["branch"]
    if not git("for-each-ref", ref).strip():
        return
    em_uso = git("for-each-ref", "--format=%(worktreepath)", ref).strip()
    if not em_uso and git("for-each-ref", "--merged=" + meta["base"], ref).strip():
        guardado = livre(git, "guardado/" + ramo)
        git("branch", "-m", ramo, guardado)
        sys.stderr.write("aviso: o ramo antigo %s já estava em %s e virou %s\n" % (ramo, meta["base"], guardado))
        return
    meta["branch"] = livre(git, ramo)
    motivo = "está aberto em %s" % em_uso if em_uso else "tem commit fora de %s" % meta["base"]
    meta["ramo_antigo"] = "abri no ramo %s, porque o antigo %s %s. Não mexi nele: veja se ainda serve." % (meta["branch"], ramo, motivo)


def avisar_do_ramo(meta):
    if not meta.get("ramo_antigo"):
        return
    try:
        crew.module("crew_conversa").notice(meta["name"], meta["ramo_antigo"])
    except Fail as e:
        sys.stderr.write("aviso: %s (não chegou ao chief: %s)\n" % (meta["ramo_antigo"], e.error))


def criar(path, branch, worktree, base):
    crew.run("worktree", ["git", "-C", path, "worktree", "add", "-b", branch, worktree, base])
    deu, texto = crew.module("freios/dependencias").ligar_ou_avisar(worktree)
    if not deu:
        sys.stderr.write("aviso: worktree sem o ESLint dos freios, o push de JavaScript vai ser recusado. %s\n" % texto)
    return crew.run("worktree", ["git", "-C", worktree, "rev-parse", "HEAD"]).strip()
