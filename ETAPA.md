## Pergunta

Quantas entregas da Fábrica chegam à main sem resgate, por dia? Por que as outras pararam, quem as destravou e o que fazer com o motivo mais comum?

## Método

Universo: PRs de ramo `agent/issue*` mescladas de 27/12/2026 00:00 UTC até a coleta, por volta de 05:32 UTC de 30/12. Dia em UTC, pela hora da mescla. O dia 30 está incompleto.

- **Sem resgate** (critério da issue): nenhuma etiqueta `agent:blocked` ou `needs-a-human` antes da mescla e nenhum commit de fora.
- **Commit da Fábrica:** autor e committer `agent-factory[bot]`, nome fixado em https://github.com/itsfromvinicius/home-repo/blob/3e8396d7263e29efa3fbd3eadc28aacfb7d81c29/scripts/fabrica/atualiza_git.py#L19-L22 e nos workflows. Qualquer outro par conta como de fora, inclusive trazer a main pelo botão do GitHub. Não há trailers que ajudem. Commits lidos do Git local, entre os dois pais da mescla.
- **Parada:** intervalo com ao menos uma das duas etiquetas. Trocar uma pela outra não abre outra parada.
- **Motivo:** aviso publicado de 5 s antes a 60 s depois da etiqueta, ou nota "Por que está bloqueada" durante a parada. Sem aviso baixado: "sem leitura".
- **Quem destravou:** "Fábrica" se o bot retirou a etiqueta ou comentou nos 10 s anteriores; "agente (declarado)" se, a até 60 s, entrou `equipe:externa` ou um comentário assinado por chief ou equipe; o resto é "desconhecida".

Conferência à mão contra a linha do tempo: #745 (sem parada), #851 (uma parada, porteiro não respondeu), #909 (recusa por caminho, solta pela Fábrica) e #1157 (decisão de produto). As quatro bateram.

## Comandos

Python 3.12, só biblioteca padrão e módulos do próprio repositório. API pública, sem login.

```bash
A=https://api.github.com/repos/itsfromvinicius/home-repo
mkdir -p dados
for p in 1 2 3 4; do curl -sS "$A/pulls?state=closed&base=main&sort=updated&direction=desc&per_page=100&page=$p" > pulls$p.json; done
for p in $(seq 1 40); do curl -sS "$A/issues/events?per_page=100&page=$p" > ev$p.json; done
C="$A/issues/comments?since=2026-12-26T21:00:00Z&sort=created&per_page=100"
for p in 1 2 3 4 5; do curl -sS "$C&direction=asc&page=$p" > ca$p.json; done
for p in 1 2; do curl -sS "$C&direction=desc&page=$p" > cd$p.json; done
# segunda coleta, para o trecho que faltava
G="$A/issues/comments?since=2026-12-28T21:42:00Z&sort=created&direction=asc&per_page=100"
for p in 1 2 3 4 5; do curl -sS "$G&page=$p" > g$p.json; done
jq -s 'add|unique_by(.number)' pulls?.json > dados/pulls.json
jq -s 'add|unique_by(.id)' ev*.json > dados/events.json
jq -s 'add|unique_by(.id)' ca?.json cd?.json g?.json > dados/comments.json
python3 medir.py dados <clone no commit 3e8396d7>
```

`medir.py`:

```python
# uso: python3 medir.py <pasta com pulls.json events.json comments.json> <clone>
import collections, json, re, subprocess, sys
from datetime import datetime as D
from pathlib import Path
pasta, repo = Path(sys.argv[1]), sys.argv[2]
sys.path.insert(0, repo); sys.dont_write_bytecode = True
from scripts.fabrica import porteiro
from scripts.freios.graves import grave
ler = lambda n: json.loads((pasta / n).read_text())
git = lambda *a: subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True, check=True).stdout.splitlines()
seg = lambda t: D.fromisoformat(t.replace("Z", "+00:00")).timestamp()
PARADA, BOT, MARCA = {"agent:blocked", "needs-a-human"}, "github-actions[bot]", "A Fábrica parou aqui: "
CONFERIDA = "caminho/risco reservado: mescla só com conferência manual"
GRUPOS = [("mexe na própria Fábrica", "caminho reservado: revisão automática recusada"),
  ("caminho reservado|risco é ALTA|Porta pede", CONFERIDA), ("cartão não confirma", "cartão da PR sem prova confirmada"),
  ("teto de", "teto de rodadas"), ("não entregou um commit", "conserto sem commit"),
  ("não terminou|porteiro não respondeu", "falha de execução"), ("Motivo: espera decisão", "decisão de produto"),
  ("Motivo: falta revisão|Por que está bloqueada|Mescla bloqueada", "falta revisão ou conferência")]
prs = {p["number"]: p for p in ler("pulls.json") if (p["merged_at"] or "") >= "2026-12-27" and p["head"]["ref"].startswith("agent/issue")}
evs, coms = collections.defaultdict(list), collections.defaultdict(list)
for e in ler("events.json"): evs[e["issue"]["number"]].append(e)
for c in ler("comments.json"): coms[int(c["issue_url"].rsplit("/", 1)[1])].append(c)
perto = lambda n, t, antes, depois: [c for c in coms[n] if -antes <= seg(c["created_at"]) - seg(t) <= depois]

def episodios(n, fim):
    ligadas, lista, revisou = set(), [], False
    for e in sorted(evs[n], key=lambda e: (e["created_at"], e["event"])):  # labeled antes de unlabeled
        nome, t = (e.get("label") or {}).get("name"), e["created_at"]
        if t >= fim: break
        revisou |= nome == "agent:in-progress"
        if nome not in PARADA: continue
        if e["event"] == "labeled":
            if not ligadas: lista.append(dict(ini=t, fim=None, antes=not revisou, ator=None))
            ligadas.add(nome)
        else:
            ligadas.discard(nome)
            if not ligadas and lista: lista[-1].update(fim=t, ator=e["actor"]["login"])
    return lista

def motivo(n, ep):
    for c in perto(n, ep["ini"], 5, 60):
        if MARCA in c["body"] or "Motivo:" in c["body"] or "bloquead" in c["body"]:
            return next((g for r, g in GRUPOS if re.search(r, c["body"])), "outro")
    # aviso escrito depois da etiqueta, ainda durante a parada
    for c in coms[n]:
        if "Por que está bloqueada" in c["body"] and ep["ini"] < c["created_at"] < (ep["fim"] or "9"): return GRUPOS[-1][1]
    return "sem leitura"

def quem(n, ep):
    if not ep["fim"]: return "desconhecida (mesclada com a etiqueta)"
    if ep["ator"] == BOT or any(c["user"]["login"] == BOT for c in perto(n, ep["fim"], 10, 0)): return "Fábrica"
    ext = any(e["event"] == "labeled" and e["label"]["name"] == "equipe:externa" and abs(seg(e["created_at"]) - seg(ep["fim"])) <= 60 for e in evs[n])
    if ext or any(re.search("(?i)equipe técnica|do chief|home-", c["body"]) for c in perto(n, ep["fim"], 60, 60)): return "agente (declarado)"
    return "desconhecida"

def conta(titulo, c):
    print(titulo); [print(f"  {v:3} {k}") for k, v in c.most_common()]

dias, linhas, eps = collections.defaultdict(collections.Counter), [], []
for n, p in sorted(prs.items()):
    m, f = p["merge_commit_sha"], p["merged_at"]
    fora = [l for l in git("log", "--format=%an|%cn|%h", f"{m}^1..{m}^2") if not l.startswith("agent-factory[bot]|agent-factory[bot]|")]
    arq = git("diff", "--name-only", f"{m}^1", m)
    es = [dict(e, n=n, m=motivo(n, e), q=quem(n, e), arq=arq) for e in episodios(n, f)]
    issue = int(p["head"]["ref"].split("-")[1])
    d = dias[f[:10]]; sem = int(not es and not fora)
    d.update(total=1, sem=sem, so_etiqueta=int(bool(es) and not fora), so_commit=int(bool(fora) and not es), ambos=int(bool(es and fora)))
    d["issue_parou"] += any(e["event"] == "labeled" and e["label"]["name"] in PARADA and e["created_at"] < f for e in evs[issue])
    eps += es; linhas.append((n, f[:10], len(es), len(fora), sem))
print("dia UTC     total sem  com  | só etiqueta, só commit, ambos | issue de origem também parou")
for k, d in [*sorted(dias.items()), ("TOTAL     ", sum(dias.values(), collections.Counter()))]:
    print(f"{k}  {d['total']:4} {d['sem']:3} {d['total']-d['sem']:4}  | {d['so_etiqueta']}, {d['so_commit']}, {d['ambos']} | {d['issue_parou']}")
print("sem resgate:", [l[0] for l in linhas if l[4]])
print("armadas no auto-merge:", sorted(n for n in prs if any(e["event"] == "auto_merge_enabled" for e in evs[n])))
print("paradas:", len(eps), "em", len({e["n"] for e in eps}), "PRs")
conta("motivo (paradas)", collections.Counter(e["m"] for e in eps))
conta("motivo (PRs distintas)", collections.Counter(m for _, m in {(e["n"], e["m"]) for e in eps}))
conta("quem destravou (paradas)", collections.Counter(e["q"] for e in eps))
R = GRUPOS[0][1]
lidas = [e for e in eps if e["m"] != "sem leitura"]; mudas = [e for e in eps if e["m"] == "sem leitura"]
print("calibração, parada antes de qualquer revisão -> recusa por caminho:", sum(e["m"] == R for e in lidas if e["antes"]), "de", sum(e["antes"] for e in lidas))
print("sem leitura com esse mesmo sinal:", sum(e["antes"] for e in mudas), "de", len(mudas))
print("regra de hoje (porteiro.dos_arquivos, ramo do repositório) nas PRs com recusa lida:")
for n, arq in sorted({e["n"]: e["arq"] for e in eps if e["m"] == R}.items()):
    r = porteiro.dos_arquivos([{"filename": a} for a in arq], lambda: True, ramo_do_repo=True)
    print(f"  #{n} {'ainda para: ' + r.split(': ')[-1] if r else 'passa'}{'; grave' if grave(arq) else ''}")
print("por PR (paradas/commits de fora):", " ".join(f"{n}:{a}/{b}" for n, _, a, b, _ in linhas))
if "-v" in sys.argv: [print(e["n"], e["ini"], e["fim"], e["m"], "|", e["q"]) for e in eps]
```

## Dados e saída bruta

Fontes: https://api.github.com/repos/itsfromvinicius/home-repo/pulls, https://api.github.com/repos/itsfromvinicius/home-repo/issues/events (3.997 eventos) e https://api.github.com/repos/itsfromvinicius/home-repo/issues/comments (972 comentários).

```text
dia UTC     total sem  com  | só etiqueta, só commit, ambos | issue de origem também parou
2026-12-27     1   1    0  | 0, 0, 0 | 0
2026-12-28    30   3   27  | 18, 0, 9 | 15
2026-12-29    15   0   15  | 11, 0, 4 | 6
2026-12-30    12   2   10  | 2, 0, 8 | 4
TOTAL         58   6   52  | 31, 0, 21 | 25
sem resgate: [745, 824, 830, 850, 1088, 1094]
armadas no auto-merge: [960, 1094, 1102]
paradas: 77 em 52 PRs
motivo (paradas)
   26 caminho reservado: revisão automática recusada
   16 cartão da PR sem prova confirmada
   11 caminho/risco reservado: mescla só com conferência manual
    6 teto de rodadas
    5 falta revisão ou conferência
    4 conserto sem commit
    4 sem leitura
    2 falha de execução
    2 outro
    1 decisão de produto
motivo (PRs distintas)
   24 caminho reservado: revisão automática recusada
   11 cartão da PR sem prova confirmada
    8 caminho/risco reservado: mescla só com conferência manual
    5 falta revisão ou conferência
    4 conserto sem commit
    4 sem leitura
    3 teto de rodadas
    2 falha de execução
    2 outro
    1 decisão de produto
quem destravou (paradas)
   33 desconhecida
   27 desconhecida (mesclada com a etiqueta)
   14 agente (declarado)
    3 Fábrica
calibração, parada antes de qualquer revisão -> recusa por caminho: 22 de 25
sem leitura com esse mesmo sinal: 4 de 4
regra de hoje (porteiro.dos_arquivos, ramo do repositório) nas PRs com recusa lida:
  #832 passa; grave
  #834 passa
  #835 passa
  #836 passa
  #839 passa
  #844 passa
  #847 ainda para: .pi/extensions/crew-aviso.ts
  #848 passa
  #854 passa
  #868 passa; grave
  #871 ainda para: repos.json; grave
  #909 ainda para: .sandcastle/agent-workflows/explore/plan-schema.test.ts; grave
  #913 passa; grave
  #914 passa
  #920 ainda para: .pi/extensions/crew-cota.ts
  #935 passa
  #945 passa
  #958 ainda para: docs/agents/selecao-por-dependencia.md
  #973 ainda para: docs/agents/passo-do-mapa.md
  #975 ainda para: .agents/skills/mutation-testing/SKILL.md
  #976 ainda para: .sandcastle/agent-workflows/explore/plan-schema.test.ts; grave
  #982 ainda para: docs/agents/retro-diaria.md
  #983 ainda para: docs/agents/poda.md; grave
  #1021 passa
por PR (paradas/commits de fora): 745:0/0 761:1/0 824:0/0 829:1/0 830:0/0 832:2/3 834:1/0 835:1/0 836:1/1 839:1/2 840:5/3 842:1/0 844:1/0 847:1/2 848:1/0 850:0/0 851:1/0 854:1/0 868:1/0 871:1/1 872:3/6 898:1/0 909:1/0 912:1/2 913:1/5 914:1/4 920:1/0 927:1/0 928:2/0 935:1/1 940:1/0 945:1/0 957:2/0 958:3/3 959:1/0 960:2/2 973:3/3 975:2/2 976:2/3 982:2/2 983:3/2 988:2/0 989:2/0 993:1/2 1005:2/0 1006:2/0 1008:1/0 1021:1/0 1026:3/0 1027:1/6 1034:1/0 1041:1/0 1042:1/1 1050:1/0 1088:0/0 1094:0/0 1102:1/0 1157:1/0
```

## Resultado

**6 de 58 sem resgate (10%).** O número da issue se confirma: #745, #824, #830, #850, #1088 e #1094. Por dia: 1 de 1, 3 de 30, 0 de 15 e 2 de 12.

**A definição da issue é otimista.** Das 6, só a #1094 tem registro de mescla automática armada. Nas outras 5 não dá para saber se alguém clicou: a mescla sai sempre pela conta compartilhada.

**Motivos.** 77 paradas em 52 PRs; 73 têm aviso lido, 2 deles em "outro": PRs com prova adiada, cuja mescla o aviso reserva ao dono (#1008 e #1027). O mais comum é a recusa da revisão automática por caminho reservado: 26 de 73. Depois vêm cartão da PR sem prova confirmada (16), mescla só com conferência manual (11) e teto de rodadas (6). Só uma parada pedia decisão de produto (#1157); as duas de "outro" pediam autorização de mescla.

**Quem destravou.** Fábrica 3, agente declarado 14, desconhecida 60. Em 27 das 60 a PR entrou com a etiqueta ainda posta. Nenhuma pôde ser atribuída ao dono com prova.

**De onde vem a parada.** O workflow de revisão põe `agent:blocked` e escreve o motivo só no log: https://github.com/itsfromvinicius/home-repo/blob/3e8396d7263e29efa3fbd3eadc28aacfb7d81c29/.github/workflows/agent-review.yml#L62-L64. O caminho reservado é decidido em https://github.com/itsfromvinicius/home-repo/blob/3e8396d7263e29efa3fbd3eadc28aacfb7d81c29/scripts/fabrica/porteiro.py#L118. As demais passam por `parar`, em https://github.com/itsfromvinicius/home-repo/blob/3e8396d7263e29efa3fbd3eadc28aacfb7d81c29/scripts/fabrica/paradas.py#L156.

**Proposta para o motivo mais comum.** Não afrouxar mais a regra agora. Ela mudou em 30/12 (https://github.com/itsfromvinicius/home-repo/commit/96f7401b e https://github.com/itsfromvinicius/home-repo/commit/cd8a2243): aplicada às 24 PRs com essa recusa, 14 passariam. As 10 restantes tocam `docs/agents/` (4), `.pi/` (2), `.sandcastle/` (2), `.agents/skills/` (1) e `repos.json` (1), que são instruções, travas ou configuração. O que falta é medir o efeito.

**Por que falta medir.** O aviso da PR é um comentário só, reescrito a cada mudança (https://github.com/itsfromvinicius/home-repo/blob/3e8396d7263e29efa3fbd3eadc28aacfb7d81c29/scripts/fabrica/paradas.py#L137-L153). O motivo anterior some e quem destravou não é gravado. O comando diário pode reaproveitar `mescladas` e `paginas` de https://github.com/itsfromvinicius/home-repo/blob/3e8396d7263e29efa3fbd3eadc28aacfb7d81c29/scripts/fabrica/medicao.py#L100; `retro` já aceita motivos e intervenções, mas de um arquivo preenchido por fora.

## Limites

- Quatro paradas seguem "sem leitura" (#958, #973, #975 e #976): não há aviso na janela usada. Mesmo se todas fossem do segundo motivo, o primeiro continuaria à frente. Os comentários foram lidos em duas coletas, a segunda às 05:37 UTC.
- "Agente (declarado)" vem do texto ou da etiqueta, não de identidade provada.
- "Passaria hoje" cobre só a recusa por caminho, sobre os arquivos que entraram na main. Não prova que a revisão aprovaria. Três das 14 são de caminho grave e ainda pedem prova completa para mesclar.
- Trazer a main pelo botão conta como commit de fora. Isso não muda os 6: não há PR com commit de fora e sem parada.
- Em 25 das 58, a issue de origem também parou. Isso fica fora do número, como na issue.
- PRs abertas, fechadas sem mescla ou refeitas em outro ramo não entram. São três dias e meio, com regras mudando no meio: não é tendência.
