## Pergunta

Quanto do trabalho da Fábrica volta, por qual motivo e em qual frente? (issue #1170)

## Método

Git local completo, main em 3e8396d7263e, mais a API pública sem login (máximo de 60 chamadas por hora). Entram as PRs mescladas de 27/12 até a abertura da issue (30/12, 05:01 UTC).

- **Conserto:** linha `Categoria: conserto` no corpo da PR. O título serviu só de comparação.
- **Linha trocada:** linha antiga apagada ou alterada, comparando a mescla com o primeiro pai. Testes e lockfiles ficam fora. A idade vai da autoria da linha até a mescla.
- **Origem:** `git blame` no primeiro pai diz qual PR pôs a linha na main. É "provável" (P) com 3 linhas ou mais e pelo menos metade delas vindas da mesma PR. O resto é incerto (I).
- **Conferência da origem:** comparada com a PR citada no achado da revisão que o conserto fecha (R). Também li cinco diffs à mão.
- **Frente:** a que tem mais linhas alteradas, pelos caminhos em `FRENTES`.
- **Causa:** leitura minha dos 80 títulos, em `MAO`. É a única parte que não sai do código.

## Comandos

```bash
R=https://api.github.com/repos/itsfromvinicius/home-repo
# em $TMPDIR/gh, páginas unidas com jq em events.json, pulls.json e issues.json
curl -sS "$R/issues/events?per_page=100&page=1"   # páginas 1 a 40
curl -sS "$R/pulls?state=closed&base=main&sort=updated&direction=desc&per_page=100&page=1"   # 1 a 4
curl -sS "$R/issues?state=all&sort=created&direction=desc&per_page=100&page=1"   # 1 a 4; a 4 em e1170/iss4.json
# em $TMPDIR/e1170/runs-<status>-<página>.json; status failure (1 página) e success (5)
curl -sS "$R/actions/workflows/freios.yml/runs?status=failure&event=pull_request&created=2026-12-27..2026-12-30&per_page=100&page=1"
python3 r.py <repo>   # cerca de 3 s
```

`r.py`:

```python
import collections as C, concurrent.futures as F, datetime as D, glob, json, os, re, statistics as S, subprocess, sys
T, REPO = os.environ["TMPDIR"], sys.argv[1]
def git(*a): return subprocess.run(["git", "-C", REPO, *a], capture_output=True, text=True, errors="replace", check=True).stdout
def le(p): return json.load(open(p))
def t(s): return D.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
G = T + "/gh/"; E = T + "/e1170/"
pulls = {p["number"]: p for p in le(G + "pulls.json")}
iss = {i["number"]: i for i in le(G + "issues.json") + le(E + "iss4.json") if "pull_request" not in i}
ev = le(G + "events.json")
CORTE = "2026-12-30T05:01:24Z"  # abertura da issue
PRS = sorted(n for n, p in pulls.items() if p["merged_at"] and "2026-12-27" <= p["merged_at"] <= CORTE)
TESTE = re.compile(r"(^|/)test_|\.test\.|(^|/)(tests?|testes)/|(^|/)testes?_|inventario-testes|-lock\.(json|yaml)$|\.lock$")
# commit -> PR que o levou a main (caminho de primeiros pais)
pais, assunto = {}, {}
for l in git("log", "--format=%H%x09%P%x09%s", "origin/main").splitlines():
    h, p, s = l.split("\t", 2); pais[h] = p.split(); assunto[h] = s
linha, h = [], git("rev-parse", "origin/main").strip()
while h: linha.append(h); h = (pais.get(h) or [None])[0]
dono, merge = {}, {}
for m in reversed(linha):
    a = re.match(r"Merge pull request #(\d+)", assunto[m]) or re.search(r"\(#(\d+)\)$", assunto[m]); n = int(a[1]) if a else None
    if n: merge[n] = m
    pilha = [m]
    while pilha:
        c = pilha.pop()
        if c in dono: continue
        dono[c] = n; pilha += pais.get(c, [])
def cat(p):
    a = re.search(r"(?im)^\W*categoria\W*:\W*([\wçãõé]+)", p["body"] or ""); return a[1].lower() if a else "sem categoria"
TIT = re.compile(r"(?i)\b(corrig|consert|falha|erro|não |cai |perde|trava os|preserva|recupera|estabiliz|bug|fix)")
def blame(par, f, faixas):
    a = [x for i, n in faixas for x in ("-L", f"{i},+{n}")]
    saida, c, quando = [], None, {}
    for l in git("blame", "-w", "--porcelain", *a, par, "--", f).split("\n"):
        k = re.match(r"([0-9a-f]{40}) \d+ \d+", l)
        if k: c = k[1]
        elif l.startswith("author-time "): quando[c] = int(l[12:])
        elif l.startswith("\t"): saida.append((c, f))
    return [(c, f, quando[c]) for c, f in saida]
def analisa(n):
    m = merge.get(n) or pulls[n]["merge_commit_sha"]
    if m not in pais: return n, None, []
    par = pais[m][0]; velho, faixas, arqs, tarefas = None, C.defaultdict(list), C.Counter(), []
    for l in git("diff", "-U0", "-M", "--no-color", "--no-ext-diff", par, m).split("\n"):
        if l.startswith("--- "): velho = l[6:] if l[4:5] == "a" else None
        elif l.startswith("+++ "): novo = l[6:] if l[4:5] == "b" else velho
        elif l.startswith("@@"):
            a = re.match(r"@@ -(\d+)(?:,(\d+))? \+\d+(?:,(\d+))?", l); q = int(a[2] or 1)
            arqs[novo] += q + int(a[3] or 1)
            if q and velho and not TESTE.search(velho): faixas[velho].append((int(a[1]), q))
    return n, arqs, [x for f, r in faixas.items() for x in blame(par, f, r)]
FRENTES = [("Fábrica", r"scripts/(fabrica|observabilidade|rodadas|ensaio)|\.github/|\.sandcastle/|docs/fabrica"), ("Posts e X", r"scripts/(posts_x|coletor|robo|imagem_post|linkedin|radar|apagar|chave|pesquisa)|docs/post|docs/agents/(x-|rastreio|respond|tela)"),
  ("Freios e provas", r"scripts/(freios|mutar|prova|poda|inventario|testes|aprender|guias)|\.githooks|docs/(freios|inventario)|public-skills"), ("Equipe (crew)", r"scripts/(crew|test_crew|decisoes|secondmate|firstmate|agy|test_agy|historico)|\.pi/|docs/(chefes|decisoes)"), ("Vídeo", r"scripts/video|docs/video")]
def frente(arqs):
    c = C.Counter()
    for f, q in (arqs or {}).items(): c[next((n for n, r in FRENTES if re.match(r, f)), "Outros")] += q
    return c.most_common(1)[0][0] if c else "Outros"
with F.ThreadPoolExecutor(8) as ex: dados = {n: (a, b) for n, a, b in ex.map(analisa, PRS)}
C_ = {n: cat(pulls[n]) for n in PRS}; fix = [n for n in PRS if C_[n] == "conserto"]
titulo = [n for n in PRS if TIT.search(pulls[n]["title"])]
print("PRs", len(PRS), "sem merge no Git", [n for n in PRS if dados[n][0] is None])
print("categoria", dict(C.Counter(C_.values())))
print("conserto por Categoria", len(fix), "| por título", len(titulo), "| ambos", len(set(fix) & set(titulo)))
def recentes(ns):
    v = r = maioria = com = 0
    for n in ns:
        m = t(pulls[n]["merged_at"]); b = dados[n][1]; q = sum(m - x[2] < 7 * 86400 for x in b)
        v += len(b); r += q; com += bool(b); maioria += bool(b) and q * 2 > len(b)
    return f"{r}/{v} linhas ({100*r/max(v,1):.0f}%), {maioria} de {com} PRs com maioria recente, {len(list(ns))-com} sem linha trocada"
for nome, g in (("todas", PRS), ("consertos", fix), ("outras", [n for n in PRS if n not in fix]), ("por título", titulo)): print("menos de 7 dias |", nome, "|", recentes(g))
def declarada(n):
    s = set()
    for i in re.findall(r"(?i)(?:closes|fixes|refs)\W+(?:\S*issues/|#)(\d+)", pulls[n]["body"] or ""):
        b = (iss.get(int(i)) or {}).get("body") or ""
        a = re.match(r"PR: \S+/pull/(\d+)", b)
        if a and "achado:" in b: s.add(int(a[1]))
    return s - {n}
origem, acordo, lista = {}, C.Counter(), []
SIGLA = {"provável": "P", "incerta: só acrescenta": "I-acr", "incerta: sem PR": "I-sem", "incerta: poucas linhas": "I-pou", "incerta: dividida": "I-div"}
for n in fix:
    b = dados[n][1]; b = [x for x in b if not x[1].endswith(".md")] or b
    c = C.Counter(dono.get(x[0]) for x in b).most_common(1); d = declarada(n)
    if not b: o, q, por = None, 0, "incerta: só acrescenta"
    else:
        o, q = c[0]; por = "provável" if o and q * 2 >= len(b) and q >= 3 else "incerta: " + ("sem PR" if not o else "poucas linhas" if q < 3 else "dividida")
    origem[n] = (o, por)
    if d and o: acordo[("igual" if o in d else "diferente") + " | " + por.split(":")[0]] += 1
    if d and not o: acordo["só a revisão aponta"] += 1
    h = f"{(t(pulls[n]['merged_at']) - t(pulls[o]['merged_at']))/3600:.0f}h" if o in pulls and pulls[o]["merged_at"] else "-"
    lista.append(f"#{n}<{'#%d' % o if o else '-'} {q}/{len(b)} {SIGLA[por]} {h}" + (f" R{sorted(d)}" if d else ""))
print("; ".join(lista)); print("origem", dict(C.Counter(p for _, p in origem.values()))); print("blame contra origem escrita pela revisão", dict(acordo))
prov = [(n, o) for n, (o, p) in origem.items() if p == "provável"]
hs = [(t(pulls[n]["merged_at"]) - t(pulls[o]["merged_at"])) / 3600 for n, o in prov if o in pulls and pulls[o]["merged_at"]]
print("horas entre origem provável e conserto: mediana %.0f, n=%d" % (S.median(hs), len(hs)))
print("categoria da origem provável", dict(C.Counter(cat(pulls[o]) if o in pulls else "fora do cache" for _, o in prov)))
print("origens com 2+ consertos", [x for x in C.Counter(o for _, o in prov).most_common() if x[1] > 1])
dev, blo = C.Counter(), C.Counter()
for e in ev:
    n = e["issue"]["number"]
    if e["event"] == "labeled" and n in C_:
        if e["label"]["name"] == "agent:implement": dev[n] += 1
        if e["label"]["name"] == "agent:blocked": blo[n] += 1
rec = [n for n in fix if (b := dados[n][1]) and 2 * sum(t(pulls[n]["merged_at"]) - x[2] < 604800 for x in b) > len(b)]
print("== classes"); print("conserto de código recente", len(rec)); print("PR devolvida ao implementador (agent:implement na PR)", len(dev), "PRs mescladas,", sum(dev.values()), "vezes; com as não mescladas, PRs:", len({e["issue"]["number"] for e in ev if e["event"] == "labeled" and e["label"]["name"] == "agent:implement" and "pull_request" in e["issue"]})); print("PR com agent:blocked", len(blo))
run = {s: {r["id"]: r for p in glob.glob(E + f"runs-{s}-*.json") for r in le(p)["workflow_runs"]}.values() for s in ("failure", "success")}
ok_sha = {r["head_sha"] for r in run["success"]}; ok = C.defaultdict(list)
for r in run["success"]: ok[r["head_branch"]].append(r["created_at"])
k = C.Counter()
for r in run["failure"]: k["verde no mesmo commit" if r["head_sha"] in ok_sha else "verde só com commit novo" if any(x > r["created_at"] for x in ok[r["head_branch"]]) else "sem verde depois"] += 1
print("Freios em PR: vermelho", len(run["failure"]), dict(k), "em", len({r["head_branch"] for r in run["failure"]}), "ramos | verdes", len(run["success"]), "| verdes só na 2ª tentativa ou depois", sum(r["run_attempt"] > 1 for r in run["success"]))
print("tarefa repetida: issues fechadas como duplicate", sum(i.get("state_reason") == "duplicate" for i in iss.values()), "de", len(iss))
rev = [m for m in linha if re.match(r'(?i)revert|reverte', assunto[m])]; revc = [c for c in dono if re.match(r'(?i)revert\b|reverte\b|desfaz\b', assunto[c]) and dono[c] in C_]
print("reversão pelo título: na linha da main", len(rev), "| commits dentro das PRs do período", len(revc), sorted({dono[c] for c in revc}))
ap, antes, vistos = [], 0, set()
for i in iss.values():
    a = re.match(r"PR: \S+/pull/(\d+)", i["body"] or "")
    if a and "achado:" in i["body"] and int(a[1]) in C_:
        if i["created_at"] > pulls[int(a[1])]["merged_at"]: ap.append(i["number"]); vistos.add(int(a[1]))
        else: antes += 1
print("achado da revisão aberto depois da mescla", len(ap), "sobre", len(vistos), "PRs | aberto antes da mescla", antes)
print("== frente: PRs / consertos / devolvidas")
fr = {n: frente(dados[n][0]) for n in PRS}
for f, q in C.Counter(fr.values()).most_common(): print(f, q, sum(fr[n] == f for n in fix), sum(fr[n] == f for n in dev))
print("== tipo: PRs / devolvidas"); [print(c, q, sum(C_[n] == c for n in dev)) for c, q in C.Counter(C_.values()).most_common()]
print("== modelo: PRs com marca da Fábrica", sum("Built unattended by" in (pulls[n]["body"] or "") for n in PRS), "| com linha 'Modelo:'", sum(bool(re.search(r"(?im)^\W*modelo\W*:", pulls[n]["body"] or "")) for n in PRS))
print("consertos sem arquivo de teste alterado", len(x := [n for n in fix if not any(re.search(r"(^|/)test_|\.test\.", f) for f in dados[n][0])]), x)
MAO = {"regra da Fábrica ou dos Freios": "759 762 829 840 846 852 853 854 868 873 879 880 899 913 928 959 975 976 1058 1068 1069 1077 1082 1083 1092 1093 1094 1100 1101 1104 1105 1157",
  "estado, ordem ou retomada": "670 777 835 836 839 844 847 850 856 876 891 940 943 952 1008 1027 1067 1095 1098",
  "erro, prazo ou valor vazio mal tratado": "745 761 822 830 842 848 871 872 1042 1050 1064 1088", "teste fraco, instável ou que não limpa": "753 817 824 834 927 945 1005 1041 1066", "tela ou comportamento": "645 768 772 775 809 818 864 920"}
print("== causa lida à mão pelo título")
mao = {int(n): c for c, ns in MAO.items() for n in ns.split()}
assert sorted(mao) == fix, set(mao) ^ set(fix)
print(dict(C.Counter(mao.values())))
```

## Dados e saída bruta

Lista: `#conserto<#origem linhas-da-origem/linhas-trocadas certeza horas-entre-mesclas R[PR citada na revisão]`. `I-acr`: só acrescenta. `I-pou`: menos de 3 linhas. `I-div`: nenhuma PR chega à metade. `I-sem`: linha sem PR. `-` nas horas: origem fora do cache.

```text
PRs 186 sem merge no Git []
categoria {'recurso': 71, 'plano': 2, 'freio': 28, 'conserto': 80, 'limpeza': 3, 'pesquisa': 1, 'refatoração': 1}
conserto por Categoria 80 | por título 34 | ambos 25
menos de 7 dias | todas | 5185/7965 linhas (65%), 125 de 155 PRs com maioria recente, 31 sem linha trocada
menos de 7 dias | consertos | 1020/1218 linhas (84%), 56 de 68 PRs com maioria recente, 12 sem linha trocada
menos de 7 dias | outras | 4165/6747 linhas (62%), 69 de 87 PRs com maioria recente, 19 sem linha trocada
menos de 7 dias | por título | 414/499 linhas (83%), 24 de 28 PRs com maioria recente, 6 sem linha trocada
#645<#578 9/23 I-div 30h; #670<#587 1/1 I-pou 28h; #745<#286 2/2 I-pou -; #753<#690 50/50 P 4h; #759<#527 2/2 I-pou 30h; #761<#469 2/2 I-pou 85h; #762<#525 14/26 P 33h; #768<#735 60/60 P 3h; #772<- 30/54 I-sem -; #775<#735 58/90 P 8h; #777<#624 27/28 P 55h; #809<#286 12/12 P -; #817<- 0/0 I-acr -; #818<#805 30/30 P 2h; #822<#286 5/5 P -; #824<- 0/0 I-acr -; #829<#690 2/2 I-pou 40h; #830<#695 17/17 P 30h; #834<- 0/0 I-acr -; #835<#474 2/3 I-pou 69h; #836<#474 1/2 I-pou 69h; #839<#551 2/2 I-pou 39h; #840<#580 11/15 P 72h; #842<#735 3/3 P 39h; #844<#756 1/3 I-pou 38h; #846<#828 4/5 P 15h; #847<#522 21/65 I-div 49h; #848<#706 12/12 P 37h; #850<#735 2/2 I-pou 38h; #852<#828 10/19 P 16h; #853<#683 12/12 P 41h; #854<- 0/0 I-acr -; #856<#683 23/52 I-div 42h; #864<#735 8/12 P 41h; #868<#649 41/63 P 47h; #871<#297 25/38 P - R[833]; #872<#735 11/12 P 72h R[842]; #873<#855 43/43 P 1h; #876<#831 5/8 P 1h R[831]; #879<#683 12/12 P 42h; #880<#683 1/1 I-pou 43h; #891<#855 47/52 P 5h; #899<- 0/0 I-acr -; #913<#853 4/5 P 3h; #920<#769 6/6 P 40h R[769]; #927<- 0/0 I-acr -; #928<#811 6/6 P 1h R[811]; #940<#370 5/5 P -; #943<#351 6/7 P -; #945<- 0/0 I-acr - R[899]; #952<#390 11/12 P -; #959<#578 6/11 P 95h; #975<#690 15/21 P 74h; #976<#909 2/3 I-pou 27h; #1005<#989 2/2 I-pou 1h R[989]; #1008<#773 5/10 P 64h; #1027<#110 38/53 P -; #1041<- 0/0 I-acr -; #1042<#706 19/19 P 66h; #1050<- 0/0 I-acr - R[1034]; #1058<#989 13/13 P 24h R[957, 989]; #1064<#289 11/13 P -; #1066<- 0/0 I-acr -; #1067<#14 13/18 P -; #1068<#12 2/2 I-pou -; #1069<#89 5/5 P -; #1077<#1063 2/2 I-pou 1h; #1082<#891 6/10 P 29h; #1083<#1063 12/17 P 2h; #1088<#983 2/2 I-pou 3h R[983]; #1092<#683 19/38 P 76h; #1093<#828 4/7 P 51h; #1094<- 0/0 I-acr - R[960]; #1095<- 0/0 I-acr -; #1098<#735 4/6 P 75h; #1100<#1057 12/14 P 6h; #1101<#856 1/1 I-pou 34h; #1104<#1092 2/2 I-pou 0h; #1105<#615 25/25 P 33h; #1157<#852 3/9 I-div 37h
origem {'incerta: dividida': 4, 'incerta: poucas linhas': 18, 'provável': 45, 'incerta: sem PR': 1, 'incerta: só acrescenta': 12}
blame contra origem escrita pela revisão {'diferente | provável': 2, 'igual | provável': 4, 'só a revisão aponta': 3, 'igual | incerta': 2}
horas entre origem provável e conserto: mediana 33, n=35
categoria da origem provável {'freio': 7, 'recurso': 25, 'conserto': 3, 'fora do cache': 10}
origens com 2+ consertos [(735, 6), (828, 3), (683, 3), (690, 2), (286, 2), (706, 2), (855, 2)]
== classes
conserto de código recente 56
PR devolvida ao implementador (agent:implement na PR) 8 PRs mescladas, 9 vezes; com as não mescladas, PRs: 13
PR com agent:blocked 65
Freios em PR: vermelho 67 {'sem verde depois': 9, 'verde só com commit novo': 58} em 42 ramos | verdes 403 | verdes só na 2ª tentativa ou depois 12
tarefa repetida: issues fechadas como duplicate 1 de 222
reversão pelo título: na linha da main 0 | commits dentro das PRs do período 0 []
achado da revisão aberto depois da mescla 0 sobre 0 PRs | aberto antes da mescla 42
== frente: PRs / consertos / devolvidas
Fábrica 46 24 0
Equipe (crew) 45 20 1
Freios e provas 39 16 2
Posts e X 37 14 3
Outros 12 2 2
Vídeo 7 4 0
== tipo: PRs / devolvidas
conserto 80 1
recurso 71 6
freio 28 0
limpeza 3 0
plano 2 0
pesquisa 1 1
refatoração 1 0
== modelo: PRs com marca da Fábrica 45 | com linha 'Modelo:' 1
consertos sem arquivo de teste alterado 0 []
== causa lida à mão pelo título
{'regra da Fábrica ou dos Freios': 32, 'estado, ordem ou retomada': 19, 'erro, prazo ou valor vazio mal tratado': 12, 'teste fraco, instável ou que não limpa': 9, 'tela ou comportamento': 8}
```

Leitura à mão de cinco origens:

- #753 (origem #690) e #818 (#805): mesmos arquivos e trechos, mas parecem evolução da entrega, não defeito.
- #876 (#831): o achado da revisão aponta a mesma PR.
- #1083 (#1063): troca, duas horas depois, a regra recém-criada em `scripts/fabrica/paradas.py`.
- #871 (#297): origem errada como causa. O motivo foi a mudança de nome da conta, e a revisão cita a #833.

## Resultado

**Volta:** 80 de 186 PRs (43%) se declaram conserto. A issue contou 64 de 185 à mão. Pelo título, minha regra acha só 34: título não serve de fonte.

**Código recente:** 84% das linhas trocadas nos consertos tinham menos de sete dias, contra 65% em todas as PRs e 62% nas que não são conserto. A direção da issue se confirma; os 91% e 73% não se repetiram com esta regra. A maioria das linhas era recente em 56 consertos (a issue dizia 42 de 64).

**Origem:** 45 de 80 têm PR provável (56%) e 35 ficam incertas. Onde a revisão também cita outra PR, 6 de 8 comparáveis coincidem. O Git mostra quem mexeu por último na linha, não quem causou o defeito. A #735 concentra 6 consertos.

| Classe pedida | Leitura |
|---|---|
| Conserto de código recente | 56 PRs |
| PR devolvida pela revisão | pelo menos 8 PRs mescladas (9 vezes), pela etiqueta que `scripts/fabrica/passo.py:85` põe |
| CI vermelho por defeito | sem leitura. Há 67 execuções vermelhas dos Freios em 42 ramos; 58 só ficaram verdes com commit novo |
| Falha de ambiente | sem leitura. Indício: 12 execuções verdes só depois de repetir |
| Tarefa repetida | só 1 issue fechada como duplicada, entre 222; repetição não marcada fica sem leitura |
| Reversão | nenhuma pelo título; reversão com outro nome fica sem leitura |
| Bug aberto depois da mescla | sem leitura. Os 42 achados com PR de origem no período foram abertos antes da mescla |

**Frente:** Fábrica 24 consertos em 46 PRs (52%), Equipe 20 em 45, Freios e provas 16 em 39, Posts e X 14 em 37, Vídeo 4 em 7. **Modelo:** sem leitura; só uma PR tem linha `Modelo:`.

**Três causas mais comuns (leitura à mão) e o check proposto:**

1. Regra da Fábrica ou dos Freios que barra ou libera errado (32): repassar as decisões das últimas PRs mescladas pela regra nova e listar as que mudam.
2. Estado, ordem ou retomada (19): em módulo que grava estado, exigir um teste com dois eventos fora de ordem e um com interrupção no meio.
3. Erro, prazo ou valor vazio mal tratado (12): exigir um caso com a leitura externa falhando ou vazia.

Exigir "um teste no conserto" acrescentaria pouco: 80 dos 80 já mexem em teste.

## Limites

- São pouco mais de três dias, não uma semana: serve de base, não de tendência.
- `Categoria` é declarada por quem abre a PR; parte dos consertos é mudança de regra ou melhoria.
- Conserto que só acrescenta linhas (12) não tem origem pelo Git.
- A etiqueta de devolução também pode ser posta à mão, e revisões fora da Fábrica não aparecem nela: 8 não é o total.
- Separar defeito de ambiente exige ler o log de cada execução, o que não foi feito.
- Os checks são hipóteses: nenhum foi testado contra estes consertos.
- Fontes: https://github.com/itsfromvinicius/home-repo/issues/1170, https://github.com/itsfromvinicius/home-repo/pull/735, https://github.com/itsfromvinicius/home-repo/pull/871, https://github.com/itsfromvinicius/home-repo/blob/main/scripts/freios/categorias.json e https://git-scm.com/docs/git-blame
