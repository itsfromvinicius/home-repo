## Pergunta

Quais workflows, scripts, segredos e regras só funcionam no home-repo, e qual a saída de cada item: configurar, mover ou remover?

## Método

Um script só com a biblioteca padrão leu os arquivos versionados do commit 3e8396d7263e29efa3fbd3eadc28aacfb7d81c29: `.github/workflows`, `.sandcastle`, `.githooks`, `scripts/fabrica`, `scripts/freios`, `scripts/observabilidade`, `docs/fabrica.md` e os módulos que eles importam ou chamam. Python foi lido pela árvore sintática; o resto, linha a linha. Testes, textos de ajuda e documentação contam à parte, como citação. Expressões comuns do GitHub, como `github.repository`, não contam.

Regra de cada saída:

- **Configurar:** o valor muda por repositório. R2 segredo ou variável; R3 nome, conta, branch ou check; J2 limite de visibilidade; J4 lista de caminhos; J5 guia ou comando citado no prompt.
- **Mover:** o código só existe neste checkout. Passa a ser chamado da central, como `agente.yml` e `fabrica.yml` já fazem (R1).
- **Remover:** só serve ao home-repo e não acompanha a Fábrica; aqui pode continuar. J1 suíte, robô e ensaio; J3 Crew, vídeo e repositório de ensaio.

R é regra mecânica. J é julgamento: o script acha o ponto, mas a saída foi escolha do estudo.

Depois, uma amostra rodou num repositório vazio criado na hora, sem rede.

## Comandos

Na raiz do repositório:

```bash
python3 -I lista.py .
bash prova.sh "$PWD"
```

`lista.py`:

```python
import ast, re, subprocess, sys
from collections import defaultdict
from pathlib import Path
R = Path(sys.argv[1]); fs = subprocess.check_output(["git", "-C", R, "ls-files"], text=True).split("\n")[:-1]
ler = lambda c: (R / c).read_text(encoding="utf-8", errors="replace")
teste = lambda c: bool(re.search(r"(^|/)(test_|apoio_|testes)|\.test\.ts$", c))
DONO = re.search(r'DONO_DA_FABRICA = "([^/]+)/', ler("scripts/freios/de_fora.py"))[1]
EMAIL = r"\d+\+[\w-]+@users\.noreply"
NUCLEO = ("scripts/fabrica/", "scripts/freios/", "scripts/observabilidade/")
linhas, citam = defaultdict(set), defaultdict(int)
def poe(tipo, item, saida, base, efeito, c, n): linhas[(saida, tipo, item, base, efeito)].add((c, n))
# grafo de imports
def mod(nome):
    c = nome.replace(".", "/")
    return next((x for x in (c + ".py", c + "/__main__.py", c + "/__init__.py") if x in tem), None)
tem = set(fs); arv, imp = {}, {}
def abrir(c):
    if c in imp: return
    arv[c] = ast.parse(ler(c)); imp[c] = {}
    for n in ast.walk(arv[c]):
        ns = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module, *(f"{n.module}.{a.name}" for a in n.names)] if isinstance(n, ast.ImportFrom) and n.module else [n.value] if isinstance(n, ast.Constant) and isinstance(n.value, str) else []
        for x in ns:
            if re.fullmatch(r"scripts(\.\w+)+", x) and (m := mod(x)) and not m.endswith("__init__.py"): imp[c][m] = n.lineno
    for m in list(imp[c]): abrir(m)
for c in fs:
    if c.startswith(NUCLEO) and c.endswith(".py") and not teste(c): abrir(c)
def alcance(ini):
    v, p = set(), list(ini)
    while p:
        if (x := p.pop()) not in v: v.add(x); p += imp.get(x, {})
    return v
# workflows
wf = [c for c in fs if c.startswith(".github/workflows/")]; vivos = set(); W = []
for c in wf:
    t = ler(c); mods = {m for x in re.findall(r"scripts\.(?:\w+\.)*\w+", t) if (m := mod(x)) and not teste(m)}
    mods |= {x for x in re.findall(r"scripts/[\w/]+\.py", t) if x in tem}
    vivos |= (a := alcance(mods)); chama = "workflow_call" in t
    rel = len(re.findall(r"(?:-m |[ \"/])(?:scripts[./]|\.sandcastle/)", t))
    produto = sorted({x for x in ("robo_facebook", "freios.navegador", "freios.partes") if x in t})
    W.append((c.split("/")[-1], "sim" if chama else "não", rel, len(a), ",".join(produto) or "-"))
    if not chama:
        so = bool(produto) or c.endswith("ensaio-da-fabrica.yml")
        poe("workflow", "suíte, robô ou ensaio próprios daqui" if so else "sem workflow_call; roda scripts/ e .sandcastle/ do checkout", "remover" if so else "mover", "J1" if so else "R1", "quebra", c, 1)
    for n, l in enumerate(t.split("\n"), 1):
        for x in re.findall(r"(?:secrets|vars)\.([A-Z_]+)", l): poe("segredo" if "secrets." + x in l else "variável", x, "configurar", "R2", "quebra" if "secrets." + x in l else "fica desligado ou no padrão", c, n)
        if re.search(EMAIL, l): poe("regra", "e-mail e id do dono no commit", "configurar", "R3", "assina errado só em outra conta", c, n)
        if re.search(r"branches: \[main\]|refs/heads/main", l): poe("regra", "branch main fixa", "configurar", "R3", "só quebra se a principal for outra", c, n)
        if '" = public' in l: poe("regra", "só repositório público", "configurar", "J2", "quebra em repo privado", c, n)
        if "requirements-montar" in l and "agent-" in c: poe("regra", "dependências do vídeo no preparo do agente", "remover", "J3", "quebra", c, n)
# python
FORA = re.compile(r"^(scripts/(?!fabrica|freios|observabilidade)[\w-]+|\.agents/|\.pi/|config/|docs/|wiki/|repos\.json|model_routing\.json|AGENTS\.md|CLAUDE\.md)")
CREW = re.compile(r"^scripts/crew")
for c, a in sorted(arv.items()):
    if teste(c): continue
    nu = c.startswith(NUCLEO); uso = "quebra" if c in vivos else "só ferramenta local"
    if nu:
        for m, n in imp[c].items():
            if not m.startswith(NUCLEO): poe("script", f"importa ou chama {m}", "mover", "R1", uso, c, n)
    else: continue
    doc = {id(n.value) for n in ast.walk(a) if isinstance(n, ast.Expr)}
    for n in ast.walk(a):
        if not (isinstance(n, ast.Constant) and isinstance(n.value, str)) or id(n) in doc: continue
        s, l = n.value, n.lineno
        if "\n" in s or len(s.split()) > 4: citam["texto de ajuda em .py"] += "home-repo" in s or bool(re.search("crew", s)); continue
        if re.fullmatch(rf"[\w-]+/(home-repo|fabrica-teste)", s): poe("regra", "nome do repositório no código", "configurar", "R3", uso, c, l)
        elif re.search(EMAIL, s): poe("regra", "e-mail e id do dono no commit", "configurar", "R3", "assina errado só em outra conta", c, l)
        elif re.fullmatch(r"(origin/|refs/heads/)?main|refs/remotes/origin/main.*", s): poe("regra", "branch main fixa", "configurar", "R3", "só quebra se a principal for outra", c, l)
        elif re.fullmatch(r"agent-[\w-]+\.yml|\.github/workflows/agent-[\w-]+\.yml", s): poe("regra", "nome de workflow agent-*.yml", "mover", "R1", uso, c, l)
        elif s in ("Registro da PR", "Freios", "Auditoria de dependências"): poe("regra", "nome de check exigido", "configurar", "R3", uso, c, l)
        elif CREW.match(s): poe("regra", "regra do Crew", "remover", "J3", "não casa com nada" if c in vivos else uso, c, l)
        elif FORA.match(s): poe("regra", "lista de caminhos deste repo", "configurar", "J4", "protege o que não existe e deixa passar o sensível de lá" if c in vivos else uso, c, l)
        elif s in ("scripts/", "docs/"): poe("regra", "agente só revisa scripts/ e docs/", "configurar", "J4", uso, c, l)
for n, l in enumerate(ler("scripts/freios/limites.json").split("\n"), 1):
    if re.search(EMAIL, l): poe("regra", "e-mail e id do dono no commit", "configurar", "R3", "reprova commit de outra conta", "scripts/freios/limites.json", n)
for n, l in enumerate(ler("scripts/fabrica/lista.json").split("\n"), 1):
    if f'"{DONO}/' in l: poe("regra", "lista central de repos e exceções", "configurar", "R3", "já configurável", "scripts/fabrica/lista.json", n)
# .sandcastle e ganchos
for c in fs:
    if not c.startswith((".sandcastle/", ".githooks/")) or c.endswith(("lock.json", "package.json")): continue
    if teste(c): citam["testes .ts"] += len(re.findall("home-repo|scripts/", ler(c))); continue
    for n, l in enumerate(ler(c).split("\n"), 1):
        if "fabrica-teste" in l: poe("regra", "modelo de ensaio preso a um repo", "remover", "J3", "não casa com nada", c, n)
        if c.endswith(".md") and re.search(r"GLOSSARY\.md|CODING_STANDARDS\.md|AGENTS\.md|SKILL\.md|decisions\.md|/pr skill|`pr` skill", l): poe("regra", "guia que o prompt manda ler", "configurar", "J5", "perde contexto", c, n)
        if c.endswith(".md") and re.search(r"python3 (-m unittest|scripts/)|under scripts/", l): poe("regra", "comando de prova e pasta do código no prompt", "configurar", "J5", "quebra", c, n)
        if c.startswith(".githooks") and "scripts/" in l: poe("script", "gancho roda scripts/freios local", "mover", "R1", "quebra", c, n)
for c in fs:
    if teste(c) and c.startswith(NUCLEO): citam["testes .py"] += len(re.findall(r"home-repo|scripts/crew", ler(c)))
citam["docs/fabrica.md"] = len(re.findall(r"home-repo|crew", ler("docs/fabrica.md"), re.I))
def faixas(ns):
    o = []
    for n in sorted(ns):
        if o and n == o[-1][1] + 1: o[-1][1] = n
        else: o.append([n, n])
    return ",".join(str(a) if a == b else f"{a}-{b}" for a, b in o)
curto = lambda c: c.replace(".github/workflows/", "wf/").replace("scripts/", "s/").replace(".sandcastle/", "sc/")
print("## workflows: nome | reutilizável | referências a código local | módulos alcançados | testes daqui"); [print(" | ".join(map(str, w))) for w in W]
for s in ("configurar", "mover", "remover"):
    g = {k: v for k, v in linhas.items() if k[0] == s}; print(f"\n## {s}: {len({k[1:3] for k in g})} itens, {sum(map(len, g.values()))} pontos ({sum(len(v) for k, v in g.items() if k[3][0] == 'J')} por julgamento)")
    for (_, t, i, b, e), v in sorted(g.items()):
        d = defaultdict(set); [d[curto(c)].add(n) for c, n in v]
        print(f"- [{b}] {t}: {i} ({e}) → " + "; ".join(c + ":" + faixas(n) for c, n in sorted(d.items())))
print("\n## só citação, fora da conta:", dict(citam))
```

`prova.sh`:

```bash
set -u; C=$1; T=$(mktemp -d); cd $T; git init -q -b main .; mkdir src; echo 'export const soma = (a, b) => a + b;' > src/app.js
DONO=$(python3 -I -c "import json,sys;print(json.load(open(sys.argv[1]))['autoria']['emails_do_dono'][1])" $C/scripts/freios/limites.json)
com() { git -c user.name=t -c user.email="$1" -c core.hooksPath=/dev/null commit -q --allow-empty -am "$2"; }
git add -A; com "$DONO" base; git tag base
echo "1 comando do agent-implement.yml no repo de fora:"; python3 -m scripts.fabrica.entrada liberar 2>&1 | tail -1
echo "2 dependências do preparo:"; python3 -m pip install --no-index --dry-run --disable-pip-version-check -r scripts/video/requirements-montar.txt 2>&1 | tail -1
echo "3 porteiro com PR que muda src/app.js:"; PYTHONPATH=$C python3 -B -c "from scripts.fabrica import porteiro as p; print(p.dos_arquivos([{'filename':'src/app.js'}])); print('scripts/app.py ->', p.dos_arquivos([{'filename':'scripts/app.py'}]))"
echo "4 agente.py conferir (agente.yml), src/app.js:"; echo 'export const dobro = (a) => a * 2;' >> src/app.js; git add -A; git diff --cached --raw -z --no-renames HEAD > ../r$$; python3 -IB $C/scripts/fabrica/agente.py conferir ../r$$; echo "saída $?"; rm ../r$$
f() { python3 -IB $C/scripts/freios/freios.py --tudo --sem-testes --raiz $T --repo exemplo/outro --base base 2>&1 | sed -E 's/[0-9]+\+[^ ]+@users[^ ,]*/<e-mail do dono>/g' | grep -vE '^\s*$' | tail -${1}; echo "saída ${PIPESTATUS[0]}"; }
com "$DONO" muda; echo "5 freios.py (fabrica.yml), autor é o dono:"; f 4 | grep -v ^aviso
com outra@exemplo.invalid muda2; echo "6 mesmo comando, commit de outra pessoa:"; f 9 | grep -vE "Conserto|^aviso"
```

## Dados e saída bruta

Abreviações: `wf/` é `.github/workflows/`, `s/` é `scripts/`, `sc/` é `.sandcastle/`. Um ponto é uma linha de arquivo.

Saída de `lista.py`:

```text
## workflows: nome | reutilizável | referências a código local | módulos alcançados | testes daqui
agent-explore.yml | não | 23 | 374 | -
agent-implement-pr.yml | não | 24 | 39 | -
agent-implement.yml | não | 21 | 37 | -
agent-loop.yml | não | 1 | 33 | -
agent-promote-behind.yml | não | 4 | 36 | -
agent-promote-queued.yml | não | 1 | 32 | -
agent-review.yml | não | 21 | 40 | -
agent-update-branch.yml | não | 14 | 39 | -
agente.yml | sim | 2 | 1 | -
ensaio-da-fabrica.yml | não | 0 | 0 | -
fabrica.yml | sim | 5 | 40 | -
freios.yml | não | 30 | 44 | freios.navegador,freios.partes,robo_facebook
reexecutar-registro-da-pr.yml | não | 1 | 3 | -
registro-da-pr.yml | não | 2 | 11 | -
suite-a-pedido.yml | não | 7 | 3 | freios.partes,robo_facebook

## configurar: 17 itens, 263 pontos (145 por julgamento)
- [J4] regra: agente só revisa scripts/ e docs/ (quebra) → s/fabrica/porteiro.py:112
- [R3] regra: branch main fixa (só quebra se a principal for outra) → s/fabrica/__main__.py:60,62; s/fabrica/atualiza_pr.py:231; s/fabrica/entrega.py:97; s/fabrica/etiqueta.py:26; s/fabrica/passo.py:101; s/fabrica/porta.py:181; s/freios/achados.py:193; s/freios/auditoria_npm.py:40; s/freios/instalar.py:295-296,315; s/freios/principal.py:71; wf/agent-loop.yml:12; wf/agent-promote-behind.yml:5,26; wf/agent-update-branch.yml:14,25; wf/ensaio-da-fabrica.yml:7; wf/freios.yml:7
- [J5] regra: comando de prova e pasta do código no prompt (quebra) → sc/agent-workflows/explore/prompt.md:47; sc/agent-workflows/implement-pr/prompt.md:21-22; sc/agent-workflows/implement/prompt.md:9,14,16; sc/agent-workflows/review/prompt.md:43-44
- [R3] regra: e-mail e id do dono no commit (assina errado só em outra conta) → s/fabrica/atualiza_git.py:20,22; wf/agent-implement-pr.yml:168; wf/agent-implement.yml:180; wf/agent-review.yml:169; wf/agent-update-branch.yml:144
- [R3] regra: e-mail e id do dono no commit (reprova commit de outra conta) → s/freios/limites.json:154-155
- [J5] regra: guia que o prompt manda ler (perde contexto) → sc/agent-workflows/explore/prompt.md:9,44; sc/agent-workflows/implement-pr/prompt.md:11; sc/agent-workflows/implement/prompt.md:7,35; sc/agent-workflows/review/prompt.md:4,8; sc/update-branch/prompt.md:9
- [R3] regra: lista central de repos e exceções (já configurável) → s/fabrica/lista.json:25,29,33,37
- [J4] regra: lista de caminhos deste repo (protege o que não existe e deixa passar o sensível de lá) → s/fabrica/agente.py:16,18,22-23; s/fabrica/ensaio.py:37; s/fabrica/porteiro.py:17-23,26-27,32,103,112; s/freios/entrega_do_dono.py:9,11,52; s/freios/graves.py:31-46,49-73; s/freios/instalar.py:30; s/freios/navegador.py:11,13,15-19,21-22,24,26-29,31-34,37; s/freios/pasta_pessoal.py:9; s/freios/registro_da_pr.py:44-49; s/freios/skills.py:16,18
- [J4] regra: lista de caminhos deste repo (só ferramenta local) → s/fabrica/porta.py:39-59,62-77
- [R3] regra: nome de check exigido (quebra) → s/fabrica/etiqueta.py:11-12; s/fabrica/laco.py:5-6; s/freios/instalar.py:52
- [R3] regra: nome do repositório no código (quebra) → s/freios/de_fora.py:5-6
- [R3] regra: nome do repositório no código (só ferramenta local) → s/fabrica/porta.py:89
- [J2] regra: só repositório público (quebra em repo privado) → wf/agent-explore.yml:54
- [R2] segredo: CLAUDE_CODE_OAUTH_TOKEN (quebra) → wf/agent-explore.yml:153; wf/agent-implement-pr.yml:184; wf/agent-implement.yml:198; wf/agent-review.yml:176; wf/agent-update-branch.yml:157; wf/agente.yml:73
- [R2] segredo: FACTORY_PAT (quebra) → wf/agent-explore.yml:61,220,358; wf/agent-implement-pr.yml:59,70,263,279,375; wf/agent-implement.yml:60,74,88,327,340,395,406; wf/agent-loop.yml:51; wf/agent-promote-behind.yml:50; wf/agent-promote-queued.yml:63; wf/agent-review.yml:59,70,266,292,314,354,372,384-385,419; wf/agent-update-branch.yml:57,59,243,266,276,283
- [R2] variável: FABRICA_AGENTES (fica desligado ou no padrão) → wf/agent-explore.yml:16,44; wf/agent-implement-pr.yml:16,51; wf/agent-implement.yml:17,52; wf/agent-loop.yml:26,61; wf/agent-promote-queued.yml:23,35; wf/agent-review.yml:16,51
- [R2] variável: FABRICA_ATUALIZA (fica desligado ou no padrão) → wf/agent-promote-behind.yml:22,26,43; wf/agent-update-branch.yml:21,25
- [R2] variável: FABRICA_FILA (fica desligado ou no padrão) → wf/agent-explore.yml:46; wf/agent-implement-pr.yml:53; wf/agent-implement.yml:19,54,62,76,89; wf/agent-promote-queued.yml:23,35; wf/agent-review.yml:53
- [R2] variável: FABRICA_REVISAO (fica desligado ou no padrão) → wf/agent-implement-pr.yml:16; wf/agent-implement.yml:77; wf/agent-loop.yml:26,61; wf/agent-promote-queued.yml:66; wf/agent-review.yml:382
- [R2] variável: FABRICA_TETO (fica desligado ou no padrão) → wf/agent-explore.yml:45; wf/agent-implement-pr.yml:52; wf/agent-implement.yml:53; wf/agent-promote-queued.yml:65; wf/agent-review.yml:52

## mover: 4 itens, 28 pontos (0 por julgamento)
- [R1] regra: nome de workflow agent-*.yml (quebra) → s/fabrica/atualiza_pr.py:108; s/fabrica/entrada.py:15,66,88-89,128; s/fabrica/passo.py:170; s/fabrica/porteiro.py:84
- [R1] script: gancho roda scripts/freios local (quebra) → .githooks/commit-msg:4,6,8; .githooks/pre-applypatch:4-5; .githooks/pre-commit:3-4; .githooks/prepare-commit-msg:5-6
- [R1] script: importa ou chama scripts/aprender/vazamento.py (quebra) → s/fabrica/etapa.py:72
- [R1] workflow: sem workflow_call; roda scripts/ e .sandcastle/ do checkout (quebra) → wf/agent-explore.yml:1; wf/agent-implement-pr.yml:1; wf/agent-implement.yml:1; wf/agent-loop.yml:1; wf/agent-promote-behind.yml:1; wf/agent-promote-queued.yml:1; wf/agent-review.yml:1; wf/agent-update-branch.yml:1; wf/reexecutar-registro-da-pr.yml:1; wf/registro-da-pr.yml:1

## remover: 4 itens, 19 pontos (19 por julgamento)
- [J3] regra: dependências do vídeo no preparo do agente (quebra) → wf/agent-explore.yml:122; wf/agent-implement-pr.yml:136; wf/agent-implement.yml:153; wf/agent-review.yml:139
- [J3] regra: modelo de ensaio preso a um repo (não casa com nada) → sc/agent-workflows/shared/common.ts:24
- [J3] regra: regra do Crew (não casa com nada) → s/fabrica/agente.py:14; s/fabrica/porteiro.py:9,11-13,97; s/freios/graves.py:47-48; s/freios/navegador.py:23; s/freios/registro_da_pr.py:43
- [J3] regra: regra do Crew (só ferramenta local) → s/fabrica/porta_crew.py:109
- [J1] workflow: suíte, robô ou ensaio próprios daqui (quebra) → wf/ensaio-da-fabrica.yml:1; wf/freios.yml:1; wf/suite-a-pedido.yml:1

## só citação, fora da conta: {'texto de ajuda em .py': 12, 'testes .ts': 5, 'testes .py': 71, 'docs/fabrica.md': 11}
```

Saída de `prova.sh`:

```text
1 comando do agent-implement.yml no repo de fora:
/opt/hostedtoolcache/Python/3.12.16/x64/bin/python3: Error while finding module specification for 'scripts.fabrica.entrada' (ModuleNotFoundError: No module named 'scripts')
2 dependências do preparo:
ERROR: Could not open requirements file: [Errno 2] No such file or directory: 'scripts/video/requirements-montar.txt'
3 porteiro com PR que muda src/app.js:
a PR mexe na própria Fábrica; a revisão é manual: src/app.js
scripts/app.py -> None
4 agente.py conferir (agente.yml), src/app.js:
saída 0
5 freios.py (fabrica.yml), autor é o dono:
✓ autoria
nada reprovou, mas NÃO conferi nomes de pessoa
saída 0
6 mesmo comando, commit de outra pessoa:
✓ skills
✓ links
✓ orcamento
✗ autoria: Os commits da branch têm o e-mail do dono como autor e nenhum Co-authored-by (1)
    c2a42a2 muda2: autor outra@exemplo.invalid, committer outra@exemplo.invalid
1 verificação(ões) falharam: autoria
saída 1
```

## Resultado

São 25 itens em 310 pontos: 17 a configurar (263), 4 a mover (28) e 4 a remover (19). Em 164 pontos a saída é julgamento.

1. **Dois workflows já servem a outros repositórios:** `agente.yml` e `fabrica.yml`. Na amostra, a conferência de um e os freios do outro aceitaram uma mudança em `src/app.js`. Os freios só aceitam commits da conta do dono: o de outra pessoa reprovou em `autoria` (https://github.com/itsfromvinicius/home-repo/blob/3e8396d7263e29efa3fbd3eadc28aacfb7d81c29/scripts/freios/limites.json#L152-L156).
2. **Os oito `agent-*.yml` não servem.** Nenhum tem `workflow_call`, e todos rodam código do próprio checkout. Fora daqui, o primeiro comando falha com `No module named 'scripts'`. `registro-da-pr.yml` e `reexecutar-registro-da-pr.yml` têm o mesmo problema.
3. **Mover os workflows não basta.** O porteiro só deixa revisar `scripts/` e `docs/`; uma PR em `src/app.js` foi recusada como se mexesse na própria Fábrica (https://github.com/itsfromvinicius/home-repo/blob/3e8396d7263e29efa3fbd3eadc28aacfb7d81c29/scripts/fabrica/porteiro.py#L112).
4. **As listas de caminhos sensíveis são daqui.** Em outro projeto elas protegem arquivos que não existem e não conhecem os sensíveis de lá. É o ponto de maior risco.
5. **Segredos:** `CLAUDE_CODE_OAUTH_TOKEN` e `FACTORY_PAT`. **Variáveis:** as cinco `FABRICA_*`. Segredos precisam ser passados por quem chama; `secrets: inherit` vale na mesma organização ou empresa, segundo https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows.

Ordem sugerida para a spec: listas de caminhos por projeto, depois workflows reutilizáveis, depois a retirada das dependências do vídeo e das regras do Crew.

## Limites

- A análise é estática. "Quebra" num módulo Python quer dizer que algum workflow o alcança, não que aquela linha roda sempre.
- O alcance segue também nomes de módulo escritos em texto, então a contagem de módulos é um teto. Nomes montados na hora escapam.
- A busca usa padrões conhecidos. Uma regra daqui escrita em prosa no prompt, sem citar arquivo ou comando, pode ter escapado.
- A amostra não rodou no GitHub Actions: `workflow_call`, segredos e permissões entre repositórios não foram exercitados. Os freios avisaram que não conferiram nomes de pessoa.
- As configurações do GitHub (proteção da main, valores das variáveis, quais segredos existem) não foram lidas.
- Os números valem para o commit citado.
