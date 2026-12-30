## Pergunta

Como gerar o changelog por projeto, frente e tipo a cada dia, sem modelo e sem formulário novo, ligado à intenção de origem? (issue #1165)

## Método

- **Fonte:** API pública de busca do GitHub, sem login, mais o Git local. Uma linha por PR; as três vistas são somas das mesmas linhas.
- **Janela:** PRs mescladas de 2026-12-27T00:00:00Z até a abertura da issue, 2026-12-30T04:48:37Z. Os dias aparecem no horário de Brasília, por isso a primeira noite sai como 26/12.
- **Frente:** o grupo de caminhos com mais linhas alteradas, testes incluídos. Reaproveita a tabela do estudo da #1170 e acrescenta Skills.
- **Tipo:** parte da linha Categoria e aplica regras de título e caminho para velocidade, polimento, segurança, arquitetura e teste. A categoria declarada fica guardada ao lado.
- **Tamanho:** linhas somadas e apagadas, com testes à parte e sem lockfiles. "Código" inclui documentação.
- **Entrega sem intenção:** PR do home-repo que não cita issue com Closes, Fixes, Resolves ou Refs.
- **Intenção sem entrega:** issue criada na janela, ainda aberta, que nenhuma PR mesclada lida cita dessa forma. É uma aproximação pública e inclui tickets de planejamento e achados de revisão.
- **Estados:** mesclado vem do GitHub. Instalado, usado e efeito observado ficam "sem dado" sem fonte pública que os prove.
- **Amostra substituta:** 40 PRs, semente 1165, sorteadas das 196 PRs reunidas pelas duas consultas (janela UTC e janela de Brasília). O agente rotulou só pelos títulos, antes de rodar a regra nelas. Não é a classificação do dono.

## Comandos

```bash
# na raiz do repositório; $TMPDIR/d e $TMPDIR/s são pastas temporárias
Q=https://api.github.com/search/issues
# d/prs1.json e d/prs2.json: mesma busca, com a janela em horário de Brasília
for p in 1 2; do curl -sS -G "$Q" --data-urlencode "q=repo:itsfromvinicius/home-repo is:pr merged:2026-12-27T00:00:00-03:00..2026-12-30T23:59:59-03:00" -d per_page=100 -d page=$p -d sort=created -d order=asc -o $TMPDIR/d/prs$p.json; done
# d/PerpetualMiner.json: a mesma janela em repo:itsfromvinicius/PerpetualMiner is:pr
# d/maps.json: repo:itsfromvinicius/home-repo is:issue label:wayfinder:map
for p in 1 2; do curl -s -A generic-client "$Q?q=repo:itsfromvinicius/home-repo+is:pr+merged:2026-12-27T00:00:00Z..2026-12-30T04:48:37Z&per_page=100&page=$p" -o $TMPDIR/s/u$p.json; done
for p in 1 2 3; do curl -s -A generic-client "$Q?q=repo:itsfromvinicius/home-repo+is:issue+created:2026-12-27T00:00:00Z..2026-12-30T04:48:37Z&per_page=100&page=$p" -o $TMPDIR/s/i$p.json; done
git log -m --first-parent --numstat --since=2026-12-26T22:00:00Z --format='@%H|%cI|%s' main > $TMPDIR/s/numstat.txt
cd $TMPDIR/s
python3 -I gera.py $TMPDIR/d $TMPDIR/s > saida.txt   # rodado de novo; saída e HTML idênticos
```

`gera.py` lê também `mao.json` (rótulos da amostra, na seção de dados) e `modelo.html`, que é o prototipo.html com o JSON embutido trocado por `/*DADOS*/`. A conferência no Chrome usou um script à parte, não reproduzido aqui.

```python
"""Changelog por projeto, frente e tipo. Uso: python3 -I gera.py <pasta d> <pasta s>. Sem rede e sem modelo."""
import collections as C, datetime as D, json, re, sys
from pathlib import Path
DADOS, SAIDA = Path(sys.argv[1]), Path(sys.argv[2])
INICIO, FIM = "2026-12-27T00:00:00Z", "2026-12-30T04:48:37Z"  # recorte da issue, em UTC
SEM = "sem dado"
BASE = ("freio", "conserto", "recurso", "limpeza", "refatoração", "plano", "pesquisa")
# as cinco primeiras vêm do estudo da #1170; Skills entra antes de Outros
FRENTES = [("Fábrica", r"scripts/(fabrica|observabilidade|rodadas|ensaio)|\.github/|\.sandcastle/|docs/fabrica"),
  ("Posts", r"scripts/(posts_x|coletor|robo|imagem_post|linkedin|radar|apagar|chave|pesquisa)|docs/post|docs/agents/(x-|rastreio|respond|tela)"),
  ("Freios", r"scripts/(freios|mutar|prova|poda|inventario|testes|aprender|guias)|\.githooks|docs/(freios|inventario)|public-skills"),
  ("Equipe", r"scripts/(crew|test_crew|decisoes|secondmate|firstmate|agy|test_agy|historico)|\.pi/|docs/(chefes|decisoes)"),
  ("Vídeo", r"scripts/video|docs/video"), ("Skills", r"scripts/pagina_skills|\.agents/skills")]
TRAVA = re.compile(r"-lock\.(json|yaml)$|\.lock$")
TESTE = re.compile(r"(^|/)test_|\.test\.|(^|/)(tests?|testes)/|(^|/)testes?_|inventario-testes")
TITULO = [("segurança", r"seguran|vazamento|privacidade|segredo"), ("velocidade", r"veloc|rápid|\blent[oa]|paralel|em lote|sob demanda|cache|demora|acelera"),
  ("teste", r"^testes?\b|: testar\b|falta teste|^testar\b"), ("arquitetura", r"arquitetura|fronteira|\bciclos?\b|separar? .*módulo")]

def ler(nome): return json.loads((DADOS.parent / nome).read_text(encoding="utf-8")).get("items", [])
def dia(z): return (D.datetime.fromisoformat(z.replace("Z", "+00:00")) - D.timedelta(hours=3)).strftime("%d/%m")
def dentro(z): return INICIO <= (z or "") <= FIM

def arquivos():
    lidos, n = {}, None
    for l in (SAIDA / "numstat.txt").read_text(encoding="utf-8").splitlines():
        if l.startswith("@"):
            m = re.search(r"\|Merge pull request #(\d+)", l); n = int(m[1]) if m else None
            if n: lidos[n] = []
        elif n and l.count("\t") == 2:
            a, r, f = l.split("\t")
            f = re.sub(r"\{.* => (.*)\}", r"\1", f).replace("//", "/").split(" => ")[-1]
            if not TRAVA.search(f): lidos[n].append((f, int(a) + int(r) if a != "-" else 0))
    return lidos

def frente(arqs):
    if arqs is None: return SEM
    c = C.Counter()
    for f, q in arqs: c[next((n for n, r in FRENTES if re.match(r, f)), "Outros")] += q
    return min(c, key=lambda k: (-c[k], k)) if c else "Outros"

def categoria(corpo):
    m = re.search(r"(?im)^[\s*]*categoria\W+(\w+)", corpo)
    return m[1].lower() if m and m[1].lower() in BASE else SEM

def tipo(cat, titulo, arqs):
    if cat in ("pesquisa", "plano"): return cat
    for nome, r in TITULO:
        if re.search(r, titulo, re.I): return nome
    if arqs:
        codigo = [f for f, _ in arqs if not f.endswith(".md")]
        if codigo and all(TESTE.search(f) for f in codigo): return "teste"
        if all(f.endswith((".md", ".css")) for f, _ in arqs): return "polimento"
    return cat

def ligadas(corpo):
    return sorted({int(n) for n in re.findall(r"(?i)\b(?:closes|fixes|resolves|refs)\W+(?:https://github\.com/itsfromvinicius/home-repo/issues/|#)(\d+)", corpo)})

def linha(projeto, p, arqs):
    corpo, z = p["body"] or "", p["pull_request"]["merged_at"]
    cat = categoria(corpo)
    soma = lambda t: None if arqs is None else sum(q for f, q in arqs if bool(TESTE.search(f)) == t)
    return {"pr": p["number"], "titulo": p["title"], "dia": dia(z), "projeto": projeto, "frente": frente(arqs), "tipo": tipo(cat, p["title"], arqs),
      "categoria": cat, "codigo": soma(False), "testes": soma(True), "intencoes": ligadas(corpo) if projeto == "home-repo" else None,
      "mesclado": z, "instalado": SEM, "usado": SEM, "efeito": SEM,
      "prova_declarada": bool(re.search(r"\*\*Provado:\*\*", corpo)), "falta_declarada": bool(re.search(r"\*\*Falta provar:\*\*", corpo))}

def vista(linhas, campo):
    g = C.defaultdict(list)
    for l in linhas: g[l[campo]].append(l)
    return sorted(({"grupo": k, "prs": len(v), "codigo": sum(l["codigo"] or 0 for l in v), "testes": sum(l["testes"] or 0 for l in v),
      "sem_tamanho": sum(l["codigo"] is None for l in v), "efeito_observado": sum(l["efeito"] != SEM for l in v),
      "prova_declarada": sum(l["prova_declarada"] for l in v), "falta_declarada": sum(l["falta_declarada"] for l in v)} for k, v in g.items()), key=lambda x: (-x["prs"], x["grupo"]))

def main():
    arqs = arquivos()
    prs = {p["number"]: p for f in ("d/prs1.json", "d/prs2.json", "s/u1.json", "s/u2.json") for p in ler(f)}
    todas = [linha("home-repo", prs[n], arqs.get(n)) for n in sorted(prs)]
    linhas = [l for l in todas if dentro(l["mesclado"])]
    linhas += [linha("PerpetualMiner", p, None) for p in sorted(ler("d/PerpetualMiner.json"), key=lambda p: p["number"]) if dentro(p["pull_request"]["merged_at"])]
    vistas = {c: vista(linhas, c) for c in ("projeto", "frente", "tipo")}
    total = (len(linhas), sum(l["codigo"] or 0 for l in linhas), sum(l["testes"] or 0 for l in linhas))
    for v in vistas.values(): assert tuple(sum(g[k] for g in v) for k in ("prs", "codigo", "testes")) == total
    ligou = {i for l in todas for i in l["intencoes"]}
    abertas = [i for f in ("s/i1.json", "s/i2.json", "s/i3.json") for i in ler(f) if i["state"] == "open" and dentro(i["created_at"]) and i["number"] not in ligou]
    def origem(i):
        if re.match(r"PR: ", i["body"] or ""): return "achado de revisão"
        return next((l["name"] for l in i["labels"] if l["name"].startswith("wayfinder:")), "outra")
    sem_entrega = [{"issue": i["number"], "titulo": i["title"], "dia": dia(i["created_at"]), "origem": origem(i)} for i in sorted(abertas, key=lambda i: i["number"])]
    sem_intencao = [l["pr"] for l in linhas if l["intencoes"] == []]
    mapas = {i["number"]: {int(n) for n in re.findall(r"(?:issues/|#)(\d+)", i["body"] or "")} | {i["number"]} for i in ler("d/maps.json") if i["title"].startswith("Mapa")}
    com_mapa = [l["pr"] for l in linhas if any(n in ns for n in l["intencoes"] or [] for ns in mapas.values())]
    fora = {"nova-ai": "sem leitura (HTTP 422)", "perpetualminer-site": "sem leitura (HTTP 422)", "cloakbrowser-perfis": "0 PRs"}
    saida = {"recorte": [INICIO, FIM], "total": dict(zip(("prs", "codigo", "testes"), total)), "projetos_fora": fora, "vistas": vistas,
      "dias": vista(linhas, "dia"), "intencao_sem_entrega": sem_entrega, "entrega_sem_intencao": sem_intencao, "com_mapa": com_mapa, "linhas": linhas}
    (SAIDA / "changelog.json").write_text(json.dumps(saida, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    fs, ts, ds = (sorted({l[c] for l in linhas}) for c in ("frente", "tipo", "dia"))
    corta = lambda t: t if len(t) <= 80 else t[:79] + "…"
    compacto = {"p": ["home-repo", "PerpetualMiner"], "f": fs, "t": ts, "d": ds,
      "l": [[l["pr"], corta(l["titulo"]), ds.index(l["dia"]), int(l["projeto"] != "home-repo"), fs.index(l["frente"]), ts.index(l["tipo"]), l["codigo"], l["testes"], l["intencoes"], int(l["prova_declarada"]) + 2 * int(l["falta_declarada"])] for l in linhas],
      "i": [[i["issue"], corta(i["titulo"]), ds.index(i["dia"]) if i["dia"] in ds else -1] for i in sem_entrega]}
    modelo = SAIDA / "modelo.html"
    if modelo.exists():
        bruto = json.dumps(compacto, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
        (SAIDA / "prototipo.html").write_text(modelo.read_text(encoding="utf-8").replace("/*DADOS*/", bruto), encoding="utf-8")
    print("total", total, "| sem tamanho", [l["pr"] for l in linhas if l["codigo"] is None])
    for nome, v in [*vistas.items(), ("dia", saida["dias"])]:
        print("\n" + nome, "| PRs | código | testes | sem tamanho | efeito observado | prova declarada | falta declarada")
        for g in v: print(" ", *g.values(), sep=" | ")
    muda = C.Counter((l["categoria"], l["tipo"]) for l in linhas if l["categoria"] != l["tipo"])
    print("\nreclassificados", sum(muda.values()), dict(muda), "| categorias", dict(C.Counter(l["categoria"] for l in linhas)))
    print("reclassificados, PRs", {t: [l["pr"] for l in linhas if l["tipo"] == t != l["categoria"]] for t in ts})
    print("intenção sem entrega", len(sem_entrega), dict(C.Counter(i["origem"] for i in sem_entrega)), [i["issue"] for i in sem_entrega])
    print("entrega sem intenção", len(sem_intencao), sem_intencao)
    print("ligadas a mapa", len(com_mapa), com_mapa)
    mao = json.loads((SAIDA / "mao.json").read_text(encoding="utf-8")); por = {l["pr"]: l for l in todas}; ok = C.Counter()
    print("\namostra de 40 (rótulos do agente, não do dono)")
    for n, r in mao.items():
        f, t = r.split(); l = por[int(n)]; a, b = f == l["frente"], t == l["tipo"]; ok["frente"] += a; ok["tipo"] += b; ok["categoria"] += t == l["categoria"]; ok["sem arquivos"] += l["frente"] == SEM
        print(n, f, t, "" if a and b else f"<> regra: {l['frente']} {l['tipo']}", sep=" | ")
    print("acordo em 40", dict(ok))
main()
```

## Dados e saída bruta

As 188 linhas por PR (número, título, dia, projeto, frente, tipo, tamanho, issues citadas e prova declarada) e as 86 issues estão no JSON embutido em prototipo.html. Abaixo, a saída do gerador, com as listas organizadas em tabelas.

Total: 188 PRs, 55.116 linhas de código e documentação, 48.494 de teste. Efeito observado: sem dado em todas.

Sem tamanho (11): 590, 644, 646, 657, 668, 696, 716, 759, 879 (sem merge próprio na linha principal da main local); 1257 e 1404 (PerpetualMiner, sem clone local). As somas de linhas não incluem essas PRs.

| Projeto | PRs | Código | Testes | Sem tamanho | Efeito | Prova declarada |
|---|---|---|---|---|---|---|
| home-repo | 186 | 55116 | 48494 | 9 | sem dado | 89 |
| PerpetualMiner | 2 | sem dado | sem dado | 2 | sem dado | 0 |

Nova-AI e perpetualminer-site: sem leitura pública (HTTP 422), não é zero. cloakbrowser-perfis: 0 PRs.

| Frente | PRs | Código | Testes | Sem tamanho | Efeito | Prova declarada |
|---|---|---|---|---|---|---|
| Fábrica | 45 | 8588 | 9534 | 0 | sem dado | 32 |
| Equipe | 43 | 8726 | 8438 | 0 | sem dado | 13 |
| Freios | 36 | 6154 | 6257 | 0 | sem dado | 24 |
| Posts | 34 | 24480 | 19045 | 0 | sem dado | 10 |
| sem dado | 11 | sem dado | sem dado | 11 | sem dado | 1 |
| Outros | 9 | 1568 | 1802 | 0 | sem dado | 6 |
| Vídeo | 7 | 837 | 693 | 0 | sem dado | 2 |
| Skills | 3 | 4763 | 2725 | 0 | sem dado | 1 |

| Tipo | PRs | Código | Testes | Sem tamanho | Efeito | Prova declarada |
|---|---|---|---|---|---|---|
| recurso | 64 | 41781 | 31266 | 7 | sem dado | 23 |
| conserto | 62 | 5934 | 9006 | 1 | sem dado | 33 |
| freio | 17 | 3328 | 3822 | 0 | sem dado | 11 |
| teste | 15 | 832 | 1345 | 1 | sem dado | 10 |
| segurança | 10 | 786 | 1179 | 1 | sem dado | 6 |
| velocidade | 7 | 1002 | 1228 | 0 | sem dado | 2 |
| polimento | 4 | 205 | 0 | 0 | sem dado | 0 |
| arquitetura | 3 | 986 | 630 | 0 | sem dado | 1 |
| plano | 2 | 111 | 0 | 0 | sem dado | 0 |
| limpeza | 1 | 6 | 7 | 0 | sem dado | 1 |
| pesquisa | 1 | 141 | 0 | 0 | sem dado | 1 |
| refatoração | 1 | 4 | 11 | 0 | sem dado | 1 |
| sem dado | 1 | sem dado | sem dado | 1 | sem dado | 0 |

| Dia (Brasília) | PRs | Código | Testes | Sem tamanho | Efeito | Prova declarada |
|---|---|---|---|---|---|---|
| 26/12, desde 21:00 | 24 | 18472 | 12553 | 8 | sem dado | 0 |
| 27/12 | 34 | 7197 | 6497 | 0 | sem dado | 0 |
| 28/12 | 68 | 11796 | 11945 | 3 | sem dado | 28 |
| 29/12 | 51 | 13181 | 14354 | 0 | sem dado | 50 |
| 30/12, até 01:48 | 11 | 4470 | 3145 | 0 | sem dado | 11 |

"Prova declarada" é o campo Provado escrito na PR, não efeito observado. O campo Falta provar teve a mesma contagem em todos os grupos.

Categorias declaradas: conserto 80, recurso 71, freio 28, limpeza 3, plano 2, pesquisa 1, refatoração 1, sem dado 2 (PerpetualMiner).

Reclassificadas pela regra (39):
- teste (15): 817, 824, 834, 846, 878, 899, 927, 945, 989, 1021, 1034, 1041, 1066, 1094, 1404
- segurança (10): 746, 759, 762, 829, 959, 1057, 1059, 1062, 1091, 1100
- velocidade (7): 721, 753, 783, 845, 872, 914, 1064
- polimento (4): 779, 787, 813, 819
- arquitetura (3): 763, 807, 983

PRs sem o texto exato `**Categoria:**` (27), todas com a linha em outro formato: 535, 551, 645, 657, 668, 670, 716, 740, 746, 753, 754, 759, 762, 771, 772, 774, 778, 786, 800, 806, 814, 817, 853, 864, 867, 874, 888.

Amostra de 40, rótulos do agente (mao.json):

```json
{"548":"Equipe polimento","551":"Equipe recurso","590":"Posts recurso","608":"Skills recurso","670":"Equipe conserto","763":"Freios velocidade","771":"Equipe conserto","773":"Equipe conserto","783":"Freios velocidade","788":"Equipe recurso","790":"Equipe recurso","806":"Outros recurso","817":"Freios teste","818":"Posts recurso","819":"Equipe recurso","822":"Posts conserto","824":"Equipe teste","826":"Posts recurso","841":"Fábrica recurso","842":"Posts conserto","846":"Fábrica velocidade","848":"Equipe conserto","850":"Posts conserto","853":"Fábrica recurso","871":"Fábrica conserto","872":"Posts conserto","899":"Fábrica teste","912":"Equipe recurso","928":"Freios refatoração","1021":"Fábrica teste","1027":"Equipe teste","1041":"Equipe teste","1050":"Equipe conserto","1073":"Fábrica recurso","1074":"Fábrica recurso","1087":"Posts recurso","1088":"Fábrica conserto","1100":"Freios segurança","1164":"Posts teste","1184":"Freios conserto"}
```

Acordo em 40: frente 27, tipo 26, categoria declarada 21; 2 sem arquivos legíveis. Frente e tipo juntos: 17. Discordâncias (23):

| PR | Rótulo do agente | Regra |
|---|---|---|
| 548 | Equipe polimento | Vídeo plano |
| 590 | Posts recurso | sem dado recurso |
| 763 | Freios velocidade | Freios arquitetura |
| 771 | Equipe conserto | Equipe recurso |
| 773 | Equipe conserto | Equipe freio |
| 806 | Outros recurso | Vídeo recurso |
| 817 | Freios teste | Equipe teste |
| 818 | Posts recurso | Posts conserto |
| 819 | Equipe recurso | Outros polimento |
| 841 | Fábrica recurso | Equipe freio |
| 846 | Fábrica velocidade | Fábrica teste |
| 853 | Fábrica recurso | Fábrica conserto |
| 871 | Fábrica conserto | Equipe conserto |
| 872 | Posts conserto | Posts velocidade |
| 912 | Equipe recurso | Outros recurso |
| 928 | Freios refatoração | Freios conserto |
| 1027 | Equipe teste | Equipe conserto |
| 1050 | Equipe conserto | Outros conserto |
| 1074 | Fábrica recurso | Fábrica freio |
| 1087 | Posts recurso | Outros recurso |
| 1088 | Fábrica conserto | Freios conserto |
| 1164 | Posts teste | Skills recurso |
| 1184 | Freios conserto | sem dado conserto |

Intenção sem entrega (86): research 23, map 21, outra 15, prototype 10, task 9, achado de revisão 5, grilling 3. Números e títulos no HTML.

Entrega sem intenção (102, todas com "Sem issue" no corpo): 465, 535, 548, 551, 590, 608, 615, 644, 645, 646, 657, 665, 668, 670, 671, 696, 706, 716, 740, 746, 752, 753, 754, 756, 759, 762, 763, 768, 769, 771, 772, 773, 774, 777, 778, 779, 780, 782, 783, 786, 787, 788, 790, 800, 805, 806, 807, 811, 813, 814, 818, 819, 821, 825, 826, 828, 831, 841, 846, 852, 853, 855, 856, 857, 858, 862, 863, 864, 867, 869, 873, 874, 875, 877, 878, 879, 880, 891, 899, 1057, 1059, 1060, 1062, 1063, 1064, 1065, 1073, 1074, 1077, 1079, 1082, 1083, 1087, 1090, 1091, 1092, 1093, 1095, 1097, 1098, 1100, 1104.

Ligadas a um mapa pelo gerador (6): 957, 960, 982, 983, 1026, 1034. A 1081 também chega a um mapa por `Pai:`, em conferência à parte.

## Resultado

**Dá para gerar o changelog sem modelo e sem formulário novo.** As três vistas saem das mesmas linhas e as somas batem. Rodar de novo deu saída e HTML idênticos.

Afirmações da issue:
- **185 PRs:** a janela em UTC devolve 186. A última (#1157) entrou às 04:46:15Z, dois minutos antes da abertura da issue; a contagem deve ter sido feita pouco antes, o que é inferência.
- **27 sem Categoria:** não se confirma. As 186 têm a linha; 27 a escrevem sem o texto exato `**Categoria:**`, causa provável do engano.
- **124 na Fábrica, nas travas ou na equipe:** o total bate (45 + 36 + 43). Isso não prova acordo PR a PR.
- **Tipos ausentes:** confirmado em `scripts/freios/categorias.json:1-9`. Falta também arquitetura. No sentido inverso, freio, limpeza e plano não estão nos nove tipos da issue.

Critérios de pronto:
- **Três vistas, contagem com tamanho e efeito, intenção e entrega sem par:** feitos.
- **Concordância com a classificação manual:** não medida, porque a lista por PR não foi encontrada em fonte pública. A amostra substituta deu 27 de 40 na frente e 26 de 40 no tipo.
- **Quatro estados:** separados na tela, mas só mesclado tem dado. `scripts/fabrica/no-ar.json` foi medido em 26/12, antes da janela, e não prova instalação destas PRs.

Recomendações para quem for construir, se o dono aprovar:
- **Lugar:** comando só de leitura `python -m scripts.fabrica changelog --desde --ate`, em arquivo próprio, registrado ao lado de `retro` em `scripts/fabrica/__main__.py`. A #1178 precisa do mesmo leitor de PRs, tabela de caminhos e tamanho: fazer um só.
- **Não usar `retro.py`:** ele recusa texto livre (`docs/agents/retro-diaria.md:5`), e o changelog precisa de títulos.
- **Categoria:** ler com `valores_de` (`scripts/freios/registro_texto.py`), já usado em `scripts/crew_metricas.py`. Não foi testado nas 27 PRs.
- **Tipo:** mostrar a categoria declarada como principal e o tipo deduzido como pista.
- **Nome:** Frente no `GLOSSARY.md` é um trabalho grande com destino, não uma área do código. Os links levam só 7 das 186 PRs a um mapa. Convém chamar de "área" o campo deduzido dos arquivos.

## Limites

- **Amostra:** o mesmo agente escreveu os rótulos e a regra, e já conhecia os títulos e a tabela de caminhos. A concordância com o dono pode ser menor. A #1164 e a #1184 estão na amostra, mas fora da janela.
- **Rótulo freio:** o agente não o usou na amostra; toda PR que a regra deixou como freio conta como discordância.
- **Erros conhecidos da regra:** a #846 virou teste porque, fora documentação, só mudou arquivos de teste; a #763 virou arquitetura por causa da palavra "fronteiras".
- **Uma frente por PR:** trabalho em várias áreas vai para a maior.
- **Retrato:** o estado das issues é de 30/12, por volta de 06:44 UTC.
- **Vínculos:** só contam Closes, Fixes, Resolves e Refs.
- **Privado:** o registro de intenções de `scripts/crew_intencoes.py` não foi lido.
- **Entradas fixas:** a janela e os nomes de arquivo estão escritos no protótipo. A execução diária não foi construída.
- **Navegador:** testado no Chrome sem janela a 390 px, claro e escuro, com as três vistas, o filtro de dia e a abertura de itens. WebKit e celular real não foram testados.
- **Trava de vazamento:** a conferência local do HTML não rodou por falta da configuração privada neste ambiente. O material usa só dados públicos.
