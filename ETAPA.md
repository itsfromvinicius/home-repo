## Pergunta

Que código ninguém usa, que testes nenhum defeito plantado derruba e que duplicações existem no repo? Cada candidato à retirada precisa de prova individual, e nada sai nesta etapa (issue #1116).

## Método

Commit 04cb46a85908231afa969d5fcd2b73e618aa47ec. Python 3.12.16, Node 24.24.0, vulture 2.16 (em venv temporário), coverage 7.15.4, ruff 0.17.6 e scripts `ast` próprios.

Isolamento: clones do repo em pasta temporária, com HOME temporário. O checkout ficou limpo. `scripts.mutar` não rodou, porque publica uma branch; os defeitos foram plantados à mão.

**Classe A, código sem uso**
1. Busca de nomes definidos cuja palavra não aparece em nenhum outro arquivo de texto rastreado (Python, JS/TS, YAML, JSON, Markdown, shell, HTML).
2. Segunda passada para nomes escondidos por homônimos.
3. Conferência com `git grep`, com leitura de `getattr`, `importlib` e tabelas de despacho.
4. Retirada na cópia, com os módulos de teste afetados rodados antes e depois.

**Classe B, testes**
1. `scripts.inventario_testes` em `scripts` e `.agents`.
2. Cobertura por teste.
3. Comparação de corpos iguais ou contidos em outro teste da mesma classe.
4. Defeitos plantados, com cada teste rodado sozinho, controle sem defeito e um defeito grosseiro para provar que o código foi carregado.

**Classe C, duplicação**
1. Funções agrupadas pela mesma AST.
2. Leitura das pontas e junção de teste na cópia.

Os lotes de retirada, de defeitos plantados e de junção rodaram duas vezes, a segunda em clones separados, com os mesmos resultados. As buscas estáticas e a linha de base rodaram uma vez; os nomes candidatos foram conferidos de novo com `git grep`.

**O que as ferramentas do repo já respondiam**
- `inventario_testes`: 774 arquivos lidos; 207 `pulado`, 118 `mesma-funcao`, 2 `mesma-expressao`, 2 `corpo-repetido` (itens 9 e 10 da lista).
- `inventario_testes --defeitos`: nos 3 defeitos conhecidos, o controle e mais 6, 1 e 11 testes pegam.
- `scripts/mutar/equivalentes.json`: só mutantes equivalentes, nenhum candidato.
- `scripts.poda`: trata de guias Markdown; não rodou.

## Comandos

```bash
W=$TMPDIR/poda1116; mkdir -p $W/bin $W/cov $W/home
git clone -q --no-hardlinks . $W/repo; git clone -q $W/repo $W/mut
python -m venv $W/venv && $W/venv/bin/pip install -q vulture
export HOME=$W/home PYTHONDONTWRITEBYTECODE=1; cd $W/repo
python -m scripts.inventario_testes scripts .agents --json > $W/inv.json
python -m scripts.inventario_testes --defeitos
$W/venv/bin/vulture scripts .agents .pi .claude --min-confidence 60 > $W/vulture.txt
python $W/bin/usos.py | sort; python $W/bin/colisoes.py | sort
python $W/bin/js_e_orfaos.py; python $W/bin/copias.py 45; python $W/bin/copias.py 14
printf '[run]\ndynamic_context = test_function\nsource = scripts\n' > $W/covrc
git ls-files 'scripts/**/test_*.py' 'scripts/test_*.py' | sort -u | grep -v 'navegador\|prototipo_kit' > $W/mods.txt
xargs -P 4 -n 1 $W/bin/cob.sh < $W/mods.txt > $W/baseline.txt
python $W/bin/sem_prod.py > $W/semprod.txt; python $W/bin/ver.py
python $W/bin/retirar.py $W/a1.json   # A1 a A11
python $W/bin/retirar.py $W/a2.json   # A12 a A15
python $W/bin/plantar.py $W/b1.json   # e b2, b3, b4
python $W/bin/juntar.py
```

`cob.sh` roda, por módulo, `timeout 90 python -m coverage run --rcfile=$W/covrc -m unittest <módulo>`.

Abaixo está o código dos scripts que sustentam a lista. Ficaram de fora, por tamanho: `colisoes.py` (nomes citados uma vez no próprio arquivo e em nenhum outro que cite o módulo), `js_e_orfaos.py` (declarações JS/TS e arquivos sem outra citação), `sem_prod.py` e `ver.py` (testes sem linha de produção na cobertura) e `juntar.py` (as edições dele estão descritas nos dados). `modulos.py`, que buscaria módulos sem importador, passou do prazo e não deu resultado.

### usos.py

```python
import ast, collections, re, subprocess, sys
arqs = subprocess.run(["git", "ls-files"], capture_output=True, text=True).stdout.split("\n")[:-1]
texto = {}
for a in arqs:
    try: texto[a] = open(a, encoding="utf-8").read()
    except (UnicodeDecodeError, OSError): pass
teste = lambda a: bool(re.search(r"(^|/)(test_[^/]*|apoio_de_teste[^/]*|testes?/.*|[^/]*\.test\.\w+)$", a))
palavras = {a: collections.Counter(re.findall(r"\w+", t)) for a, t in texto.items()}
def defs(corpo, dono=""):
    for n in corpo:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            yield dono + n.name, n.name, n
            if isinstance(n, ast.ClassDef): yield from defs(n.body, n.name + ".")
        elif isinstance(n, (ast.Assign, ast.AnnAssign)):
            for alvo in n.targets if isinstance(n, ast.Assign) else [n.target]:
                for x in ast.walk(alvo):
                    if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store): yield dono + x.id, x.id, n
        elif isinstance(n, (ast.If, ast.Try)): yield from defs(n.body, dono)
total = collections.Counter()
for a, t in texto.items():
    if not a.endswith(".py"): continue
    for q, nome, n in defs(ast.parse(t).body):
        if nome.startswith("__") or re.match(r"test|setUp|tearDown|visit_|do_", nome): continue
        total["definicoes"] += 1
        prod = sum(c[nome] for b, c in palavras.items() if not teste(b))
        tst = sum(c[nome] for b, c in palavras.items() if teste(b))
        if teste(a):
            classe = "APOIO-SEM-USO" if prod + tst <= 1 else None
        else:
            classe = "NINGUEM" if prod <= 1 and not tst else "SO-TESTES" if prod <= 1 else None
        if classe:
            total[classe] += 1
            print(classe, f"{a}:{n.lineno}", q, type(n).__name__, f"{n.end_lineno - n.lineno + 1}L", f"prod={prod} teste={tst}")
print(dict(total), file=sys.stderr)
```

### copias.py

```python
import ast, collections, subprocess, sys
grupos = collections.defaultdict(list)
for a in subprocess.run(["git", "ls-files", "*.py"], capture_output=True, text=True).stdout.split():
    for n in ast.walk(ast.parse(open(a, encoding="utf-8").read())):
        if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)): continue
        corpo = n.body[1:] if ast.get_docstring(n) is not None else n.body
        nos = sum(1 for c in corpo for _ in ast.walk(c))
        if nos < int(sys.argv[1]): continue
        chave = ast.dump(n.args) + "".join(ast.dump(c) for c in corpo) + str([ast.dump(d) for d in n.decorator_list])
        grupos[chave].append((a, n.lineno, n.end_lineno, n.name, nos))
achados = sorted((g for g in grupos.values() if len(g) > 1), key=lambda g: -g[0][4] * (len(g) - 1))
print(len(achados), "grupos")
for g in achados:
    print(f"nos={g[0][4]} copias={len(g)}", *[f"{a}:{i}-{f} {nome}" for a, i, f, nome, _ in g], sep="\n   ")
```

### retirar.py

```python
import ast, json, os, re, subprocess, sys
W = os.environ["TMPDIR"] + "/poda1116"; R = W + "/mut"
env = {**os.environ, "HOME": W + "/home", "PYTHONDONTWRITEBYTECODE": "1"}
def rodar(mods):
    f = subprocess.run([sys.executable, "-m", "unittest", *mods], cwd=R, env=env, capture_output=True, text=True, timeout=580)
    ruins = sorted(set(re.findall(r"^(?:ERROR|FAIL): (\S+)", f.stderr, re.M)))
    return (re.findall(r"Ran \d+ tests?", f.stderr) + ["não rodou"])[0] + "; " + f.stderr.strip().splitlines()[-1], ruins
def tirar(arq, nome):
    if nome == "*": os.remove(f"{R}/{arq}"); return
    t = open(f"{R}/{arq}", encoding="utf-8").read(); partes = nome.split("."); corpo = ast.parse(t).body
    for p in partes:
        n = next(n for n in corpo if getattr(n, "name", None) == p or isinstance(n, (ast.Assign, ast.AnnAssign)) and any(getattr(x, "id", None) == p for x in ast.walk(n)))
        corpo = getattr(n, "body", [])
    l = t.splitlines(keepends=True); i = min([n.lineno] + [d.lineno for d in getattr(n, "decorator_list", [])]) - 1; f = n.end_lineno
    while f < len(l) and not l[f].strip(): f += 1
    open(f"{R}/{arq}", "w", encoding="utf-8").write("".join(l[:i] + l[f:]))
for c in json.load(open(sys.argv[1])):
    antes = rodar(c["mods"])
    for arq, nome in c["tirar"]: tirar(arq, nome)
    for arq, de, para in c.get("trocar", []):
        t = open(f"{R}/{arq}", encoding="utf-8").read(); assert t.count(de) >= 1, (arq, de)
        open(f"{R}/{arq}", "w", encoding="utf-8").write(t.replace(de, para))
    depois = rodar(c["mods"])
    linhas = subprocess.run(["git", "diff", "--shortstat"], cwd=R, capture_output=True, text=True).stdout.strip()
    ruff = subprocess.run([sys.executable, "-m", "ruff", "check", "-q", "--isolated", "--select", "F401,F811,F821", *{a for a, n in c["tirar"] if n != "*"}, *{a for a, *_ in c.get("trocar", [])}], cwd=R, capture_output=True, text=True).stdout.strip()
    subprocess.run(["git", "checkout", "-q", "."], cwd=R, check=True)
    print("==", c["id"], "|", linhas, "\n  mods:", " ".join(c["mods"]), "\n  antes :", *antes, "\n  depois:", *depois, "\n  novas falhas:", sorted(set(depois[1]) - set(antes[1])), "\n  ruff F:", ruff[:300] or "limpo", flush=True)
```

### plantar.py

```python
import json, os, re, subprocess, sys
W = os.environ["TMPDIR"] + "/poda1116"; R = W + "/mut"
env = {**os.environ, "HOME": W + "/home", "PYTHONDONTWRITEBYTECODE": "1"}
def rodar(teste):
    try: f = subprocess.run([sys.executable, "-m", "unittest", teste], cwd=R, env=env, capture_output=True, text=True, timeout=240)
    except subprocess.TimeoutExpired: return "PRAZO"
    n = re.search(r"Ran (\d+) test", f.stderr); pulou = re.search(r"skipped=(\d+)", f.stderr)
    motivo = re.findall(r"^(\w+(?:\.\w+)*(?:Error|Exception|Fail)\b.{0,90})", f.stderr, re.M)
    return f"{'passou' if f.returncode == 0 else 'MORTO'} (rodou {n and n[1]}{', pulou ' + pulou[1] if pulou else ''})" + (f" {motivo[-1]}" if motivo and f.returncode else "")
for c in json.load(open(sys.argv[1])):
    print("==", c["id"])
    for t in c["testes"]: print("  T:", t)
    print("  controle |", " | ".join(rodar(t) for t in c["testes"]))
    for arq, de, para in c["defeitos"]:
        alvo = f"{R}/{arq}"; antes = open(alvo, encoding="utf-8").read()
        assert antes.count(de) == 1, (arq, de, antes.count(de))
        open(alvo, "w", encoding="utf-8").write(antes.replace(de, para))
        try: print(f"  {arq}: {de!r} -> {para!r}\n     |", " | ".join(rodar(t) for t in c["testes"]), flush=True)
        finally: open(alvo, "w", encoding="utf-8").write(antes)
print("arvore limpa:", not subprocess.run(["git", "status", "--porcelain"], cwd=R, capture_output=True, text=True).stdout)
```

## Dados e saída bruta

## Linha de base

738 módulos de teste Python de `scripts/`, um processo cada, prazo de 90 s, sem os nomes com `navegador` ou `prototipo_kit`.
- Passaram: 729.
- Falharam: 7 (`freios/test_fronteiras`, `mutar/test_ordem`, `mutar/test_aqui`, `test_crew_uma_revisao_mutantes`, `test_logins_fundo`, `video/revisar/test_isolamento`, `video/montar/test_selo_fino`).
- Passaram do prazo: 2 (`aprender/test_vazamento`, `prova_dos_checks/test_agregado`).

As nove já estavam assim antes de qualquer edição, e nenhuma serviu de prova. No `test_fronteiras`, falta o dependency-cruiser; as outras causas não foram investigadas.

## Contagens das buscas

- `usos.py`: 21.147 definições; 27 sem nenhuma citação, 52 citadas só por testes. Em arquivos de teste, 1.100 sem outra citação, quase todas classes `TestCase`; sem as classes, sobraram 3 (A8).
- `vulture`: 1.539 linhas; nas que foram lidas, a maioria era ruído esperado.
- JS/TS/HTML: 3.866 declarações, uma sem outra citação (`CalmPresentationState`).
- `copias.py`: 14 grupos com 45 nós ou mais; 99 com 14 ou mais.
- Cobertura por teste: 8.219 testes com contexto, 606 sem linha de produção medida; o filtro deixou 128, lidos um a um.

## Locais da classe A

- A1 `scripts/fabrica/porta.py:201`; também sai `import hashlib`
- A2 `scripts/fabrica/apoio_atualiza_pr.py:55`
- A3 `scripts/video/montar/fundo.py:33`
- A4 `scripts/video/fatias_whisper.py:22`
- A5 `scripts/video/mapa/travas_desenho.py:3`; o homônimo em `coletor/test_segredo.py` é outro
- A6 `scripts/video/conferir/paralelo.py:48`; os usos de `ler_itens` são de `votar_regras`
- A7 `scripts/crew_recibo.py:10`
- A8 `scripts/test_crew_gerente.py:104`, `scripts/test_crew_maquinas.py:31`, `scripts/video/conferir/test_visual_da_mencao.py:16`
- A9 `scripts/calm-preview.mjs`; os testes rodados não exercitam o arquivo
- A10 `scripts/fabrica/porta_crew.py`; importado só por `scripts/fabrica/test_crew.py`, citado em `scripts/freios/graves.py:27` e `test_graves.py:78`
- A11 `scripts/video/montar/dono.py:226`
- A12 `scripts/video/conferir/nada_some.py:150`; na cópia, as duas chamadas reais (`conferir_leitor` e `conferir_listas`) foram para um auxiliar do teste
- A13 `scripts/crew.py:523`; os testes passaram a chamar `crew_alarmes.marca`
- A14 `scripts/crew_acorda.py:33`; o teste passou a chamar `eventos_prontos`
- A15 `scripts/video/conferir/morfologia.py:35`; saiu com `test_rotulos_particionam_igual_ao_scipy_com_a_mesma_ligacao`

Histórico: `ca424418` tirou `grave` de `atualiza_pr.py`, e `caso_grave` ainda chama `pr.grave` (conferido: o atributo não existe). `764d5ba4` tirou o único uso de `porta_crew.comum`. A11, A13 e A14 perderam o último uso em `e3bbcd69`, `d4b1fe4e` e `c47d8050`.

## Saída da retirada, classe A

Listas de falhas vazias foram cortadas. O ruff (F401, F811, F821) saiu limpo nos 15.

```text
== A1 porta.marca_do_corpo | 1 file changed, 3 deletions(-)
  mods: scripts.fabrica.test_porta scripts.test_crew_porta scripts.test_crew_mesclar scripts.test_crew_chefes_portao
  antes : Ran 73 tests; OK
  depois: Ran 73 tests; OK
== A2 GitLocal.caso_grave | 1 file changed, 3 deletions(-)
  mods: scripts.fabrica.test_atualiza_pr scripts.fabrica.test_atualiza_clean scripts.fabrica.test_estado scripts.freios.test_graves
  antes : Ran 55 tests; OK
  depois: Ran 55 tests; OK
== A3 fundo_do_mapa | 1 file changed, 2 deletions(-)
  mods: scripts.video.montar.test_mapa scripts.video.montar.test_rapido scripts.video.montar.test_camada
  antes : Ran 45 tests; OK (skipped=1)
  depois: Ran 45 tests; OK (skipped=1)
== A4 ErroDeMedida | 1 file changed, 4 deletions(-)
  mods: scripts.video.test_fatias_whisper
  antes : Ran 6 tests; OK
  depois: Ran 6 tests; OK
== A5 NOMEADOS | 1 file changed, 1 deletion(-)
  mods: scripts.video.mapa.test_travas_desenho scripts.video.mapa.test_cena
  antes : Ran 21 tests; OK (skipped=1)
  depois: Ran 21 tests; OK (skipped=1)
== A6 paralelo.ler_itens | 1 file changed, 4 deletions(-)
  mods: scripts.video.conferir.test_paralelo scripts.video.conferir.test_medicao scripts.video.conferir.test_oom scripts.video.conferir.test_plano_compartilhado scripts.video.conferir.test_paralelo_dono
  antes : Ran 90 tests; OK (skipped=4)
  depois: Ran 90 tests; OK (skipped=4)
== A7 crew_recibo.ZERO | 1 file changed, 1 deletion(-)
  mods: scripts.test_crew_decisoes_recibo scripts.test_crew_decisoes_corridas
  antes : Ran 55 tests; OK
  depois: Ran 55 tests; OK
== A8 sobras em testes | 3 files changed, 8 deletions(-)
  mods: scripts.test_crew_gerente scripts.test_crew_maquinas scripts.video.conferir.test_visual_da_mencao
  antes : Ran 47 tests; OK
  depois: Ran 47 tests; OK
== A9 calm-preview.mjs | 1 file changed, 297 deletions(-)
  mods: scripts.test_fm_calm scripts.freios.test_limites
  antes : Ran 13 tests; OK
  depois: Ran 13 tests; OK
== A10 porta_crew.py | 4 files changed, 1 insertion(+), 128 deletions(-)
  mods: scripts.fabrica.test_crew scripts.fabrica.test_passo scripts.fabrica.test_porteiro scripts.fabrica.test_entrada scripts.freios.test_graves
  antes : Ran 38 tests; OK
  depois: Ran 37 tests; OK
== A11 mascara_da_silhueta | 1 file changed, 5 deletions(-)
  mods: scripts.video.montar.test_dono_silhueta scripts.video.montar.test_dono_borda scripts.video.montar.test_dono_cabelo scripts.video.montar.test_camada scripts.video.montar.test_mapa
  antes : Ran 73 tests; OK (skipped=1)
  depois: Ran 73 tests; FAILED (errors=6, skipped=1)
  novas falhas: test_buraco_dentro_do_dono_e_preenchido, test_dentro_da_silhueta_vale_a_camera_e_fora_dela_o_mapa, test_mutante_fecho_zero_passado_direto_ao_opencv_mostraria_o_dono, test_mutante_sem_fechar_buracos_o_furo_aparece, test_quadro_sem_silhueta_usa_a_do_quadro_anterior, test_sem_silhueta_e_sem_anterior_nao_cobre_nada
== A12 conferir_nada_some | 2 files changed, 9 insertions(+), 9 deletions(-)
  mods: scripts.video.conferir.test_nada_some scripts.video.conferir.test_principal scripts.video.conferir.test_animacao_aprovada
  antes : Ran 54 tests; OK
  depois: Ran 54 tests; OK
== A13 progress_mark | 3 files changed, 2 insertions(+), 6 deletions(-)
  mods: scripts.test_crew scripts.test_crew_alarmes
  antes : Ran 53 tests; OK
  depois: Ran 53 tests; OK
== A14 prs_prontas | 2 files changed, 1 insertion(+), 5 deletions(-)
  mods: scripts.test_crew_acorda scripts.test_crew_vigia_obsoletos
  antes : Ran 43 tests; OK
  depois: Ran 43 tests; OK
== A15 morfologia.rotular | 2 files changed, 14 deletions(-)
  mods: scripts.video.conferir.test_morfologia scripts.video.conferir.test_cache scripts.video.montar.test_mapa
  antes : Ran 53 tests; OK (skipped=1)
  depois: Ran 52 tests; OK (skipped=1)
```

O lote `a1.json` para no A12 por erro na edição escrita. A12 a A15 valem pelo `a2.json`, que rodou inteiro.

## Defeitos plantados, classe B

Transcrição condensada da saída: o texto do erro foi cortado. M = morto, P = passou. O controle passou em todos os casos. Cada teste individual confirmou "rodou 1", sem pulo.

```text
B1 scripts/video/pronto_mapa.py | test_pronto_mutantes.py linha 80 | linha 61
  conferir lança RuntimeError                          | M | M
  tirar 'and not e_abertura_ou_fecho(...)'             | M | M
  ABERTURA = (1, 2)                                    | M | M
  ABRE_FECHO = ("closing",)                            | M | M
  incluir a cena 0 nos pontos                          | M | M
  incluir a cena 0 em em_ingles                        | P | P
  inverter os.path.isfile(arquivo)                     | M | M

B2 scripts/crew_dono.py | test_crew_dono.py linha 174 | linha 77
  lança RuntimeError                                   | M | M
  out += itens, sem a linha NADA                       | M | M
  open(...).read() no lugar de crew.file_text          | M | M
  tirar só o 'or "{}"'                                 | P | P
  ["sessions"] no lugar de .get                        | P | P
  seção some sem state.json                            | M | M

B3 scripts/crew_vigia.py | test_crew_vigia_obsoletos.py linha 48 | test_crew_orfas.py linha 15
  sem_pr_esperada lança RuntimeError                   | M | M
  pediu_sem_pr devolve True                            | M | M
  o filtro vira if True                                | M | M
  obsoleto devolve True                                | M | M
  SEM_PR = "relatório"                                 | M | M
  obsoleto com a comparação invertida                  | M | M

B4 autoria e git (descartado) | test_o_commit_da_base_nao_e_conferido | test_commits_do_dono_sem_coautor_passam
  lança RuntimeError                                   | M | M
  conferir todo o histórico                            | M | M
  conferir tudo só quando a branch não tem commits     | M | P
  base sempre ausente                                  | P | P
  autor sem lower()                                    | P | P

B5 scripts/video/roteiro_repete.py | reescrever com outras palavras (linha 43) | duplicar em outra cena (o maior)
  lança RuntimeError                                   | M | M
  sem o filtro CONTEUDO_NAO                            | P | M
  sem caule                                            | P | P
  min no lugar de max                                  | P | M
  parte >= 1                                           | M | M
  cena_a != cena_b                                     | M | M

B5b mesmo arquivo | mesma cena | fecho | ponto curto | o maior
  tirar cena_a == cena_b                               | M | P | P | M
  incluir o fecho                                      | P | M | P | M
  mínimo vira 'not trios'                              | P | P | P | P
  tirar o mínimo de trios_a                            | P | P | P | P

B5c mínimo de trios | ponto curto | o maior | test_roteiro_repete (11) | test_roteiro_mapa (29) | test_roteiro_trava (7)
  lança RuntimeError                                   | M | M | M | P | M
  sem nenhum mínimo (ZeroDivisionError)                | M | M | M | P | M
  mínimo vira 'not trios'                              | P | P | P | P | P
  trios_minimos_do_ponto trocado por 1                 | P | P | P | P | P

B6 scripts/video/roteiro_termos.py | test_roteiro_termos.py linha 57 | mover a definição de callers
  lança RuntimeError                                   | M | M
  uso <= posicao                                       | M | M
  not posicao                                          | M | M
  frase == alvo                                        | M | M
  condição de uso invertida                            | P | P
  caule sem efeito                                     | P | M

B7 scripts/poda/arquitetura.py (descartado) | test_empate_fica_inconclusivo | test_mais_citadas_empatadas_ficam_inconclusivas
  lança RuntimeError                                   | M | M
  sempre a primeira                                    | M | M
  a primeira se maior > 0                              | P | M
  a primeira se maior == 0                             | M | P

B8 checkout | test_workflows.py linha 192 | linha 28 (todos os workflows)
  freios.yml: fetch-depth: 1                           | M | M
  freios.yml: fetch-tags: true no lugar                | M | M
  registro-da-pr.yml: fetch-depth: 1                   | P | M

B9 scripts/video/montar/dono.py | sem_fechar_buracos | buraco preenchido | dentro da silhueta | sem silhueta e sem anterior
  auxiliar lança RuntimeError                          | M | M | M | M
  sem _preencher_buracos                               | P | P | P | P
  sem _fechar                                          | P | P | P | P
  '!= 2' vira '== 1'                                   | P | P | P | P
  _preencher_buracos devolve tudo                      | P | P | M | P
  máscara toda em 255                                  | M | P | M | P
  _fora_da_faixa devolve tudo                          | M | P | M | M
  silhueta devolve tudo                                | M | P | M | P

B9b mesmo arquivo | sem_fechar_buracos | buraco preenchido | test_dono_silhueta inteiro (25)
  sem _preencher_buracos                               | P | P | P
  sem _fechar                                          | P | P | M
  sem os dois                                          | P | M | M

B10 scripts/logins.py | test_a_tabela_tem_os_dois_lados | test_tabela_de_frases_com_tudo_ok
  barrar lança RuntimeError                            | P | M
  barrar vazio                                         | P | M
  pede_credencial sempre False                         | P | M
  pede_o_login sempre True                             | P | M
  servicos devolve []                                  | P | M

A11 extra, dono.py | quadro anterior | test_dono_silhueta (25) | test_mapa (25) | test_camada (17, 1 pulado) | test_dono_borda (5) | test_dono_cabelo (1)
  Dono.camada lança RuntimeError                       | P | M | P | M | P | P
  Dono.camada sem _estavel                             | P | M | P | P | P | P
  mascara_da_silhueta sem _estavel                     | M | M | P | P | P | P
```

## Junções, classe C

- C1: `scripts/posts_x/pacote_tela.py:24-31` e `scripts/posts_x/trecho.py:7-14`, função `trecho` e o regex `TRECHO`. A cópia passou a importar de `trecho.py`.
- C2: `scripts/video/montar/cobertura.py:115` `_processo` e `compor.py:161` `_codificador`, levados para `imagem.py`.
- C3: `na_main` em `scripts/freios/test_catraca.py:28`, `test_dados_pessoais.py:234`, `test_depuracao.py:70` e `test_novidade.py:28`, levado para `apoio_de_teste.py`.
- C4: `comando` em `scripts/crew_drill.py:383`, `crew_drill_chief.py:426` e `crew_drill_sozinha.py:188`, com a parte comum em `crew_drill.concluir`.
- C5: `scripts/crew_mesclar.py:71` `execucao_de`, trocado por `crew_prs.execucao` (`scripts/crew_prs.py:76`).

```text
trecho: entradas sorteadas iguais nas duas cópias: 20000
== C1 trecho | 1 file changed, 1 insertion(+), 11 deletions(-)
  mods: test_pacote test_primeiro_envio test_video_na_tela
  antes : Ran 45 tests; OK (skipped=6)
  depois: Ran 45 tests; OK (skipped=6)
  ruff F: limpo
== C2 codificador | 3 files changed, 10 insertions(+), 15 deletions(-)
  mods: test_camada test_fases test_mapa test_leve test_rapido
  antes : Ran 74 tests; OK (skipped=11)
  depois: Ran 74 tests; OK (skipped=11)
  ruff F: F401 em cobertura.py (subprocess e base.FF sem uso; saída cortada)
== C3 na_main | 5 files changed, 57 insertions(+), 75 deletions(-)
  mods: test_catraca test_dados_pessoais test_depuracao test_novidade test_apoio_de_teste
  antes : Ran 96 tests; OK
  depois: Ran 96 tests; OK
  ruff F: limpo
== C4 comando dos drills | 3 files changed, 7 insertions(+), 16 deletions(-)
  mods: test_crew_drill test_crew_drill_chief test_crew_drill_servico
  antes : Ran 32 tests; OK
  depois: Ran 32 tests; OK
  ruff F: limpo
== C5 execucao | 1 file changed, 2 insertions(+), 7 deletions(-)
  mods: test_crew_mesclar test_crew_mesclar_mutantes test_crew_mesclar_instavel
  antes : Ran 56 tests; OK
  depois: Ran 56 tests; OK
  ruff F: limpo

C1, o mesmo defeito em cada cópia | test_pacote | test_primeiro_envio | test_video_na_tela
  pacote_tela.py: fim do intervalo menos 1 | M | P | P
  trecho.py: fim do intervalo menos 1      | P | P | M

C2, raise em cada cópia | test_camada | test_mapa | test_leve | test_rapido | test_estilo_novo
  cobertura.py | P | P | P | P | P
  compor.py    | P | P | P | P | P
```

No C2 os testes não notaram nem o `raise`, porque falta ffmpeg aqui. A junção, portanto, não está provada.

## Resultado

## Lista curta

| # | Candidato | Classe | Prova | Confiança | Antes de retirar |
|---|---|---|---|---|---|
| 1 | `scripts/fabrica/porta.py:201` `marca_do_corpo` | ninguém usa | A1 | alta | PR à parte: caminho grave |
| 2 | `scripts/fabrica/apoio_atualiza_pr.py:55` `caso_grave` | ninguém usa; já quebraria se fosse chamado | A2 | alta | PR à parte: caminho grave |
| 3 | `fundo_do_mapa`, `ErroDeMedida`, `NOMEADOS`, `paralelo.ler_itens`, `crew_recibo.ZERO` | ninguém usa | A3 a A7 | alta | nada encontrado |
| 4 | `rodar_a_fila`, `paradas_avisadas`, `DEMO` | sobras em testes | A8 | alta | nada encontrado |
| 5 | `scripts/fabrica/porta_crew.py`, 110 linhas | só o próprio teste usa | A10 | média-alta | decisão do Dono; tirar também as citações em `graves.py` e `test_graves.py` |
| 6 | `scripts/calm-preview.mjs`, 297 linhas | ninguém cita | A9 | média | decisão do Dono; pode ser rodado à mão |
| 7 | `conferir_nada_some`, `progress_mark`, `prs_prontas`, `rotular` | só testes usam | A12 a A15 | alta | os testes passam a chamar o código real; `rotular` sai com o teste dela |
| 8 | `scripts/video/montar/dono.py:226` `mascara_da_silhueta` | só testes usam | A11 | média | passar antes 6 testes para `Dono.camada` |
| 9 | `scripts/video/test_pronto_mutantes.py:61` `test_a_base_limpa_passa` | teste redundante, corpo igual | B1 | alta | manter o da linha 80, citado em `inventario_testes/defeitos.json` |
| 10 | `scripts/test_crew_dono.py:174` | teste redundante, corpo igual | B2 | alta | perde só o nome que documenta a regra |
| 11 | `scripts/test_crew_vigia_obsoletos.py:48` | teste redundante, corpo igual | B3 | alta | idem |
| 12 | `scripts/freios/test_workflows.py:192` | teste redundante | B8 | alta | o da linha 28 cobre todos os workflows |
| 13 | `test_mutante_sem_fechar_buracos_o_furo_aparece` | teste redundante | B9 | média | fazer junto do item 8 |
| 14 | cópia de `trecho` em `scripts/posts_x/pacote_tela.py:24` | duplicação | C1 | alta | PR à parte: caminho grave; manter os testes dos dois lados |
| 15 | `na_main` em 4 testes dos freios | duplicação | C3 | média | opcional; cerca de 18 linhas |

Retirar `rotular` com o teste dela não tira proteção: `objetos`, que a produção usa, já é comparada com o SciPy em outro teste, que confere também a ordem.

A hipótese inicial, de que os freios deixam pouco código morto, caiu em parte: há código de produção que nada chama.

## Fora da lista, com prova

- `scripts/test_logins_frases.py:124`: o único teste que nenhum defeito derrubou (5 plantados). Só confere que a tabela do próprio teste não encolheu.
- `test_roteiro_repete.py` linhas 43, 47, 50 e 54 e `test_roteiro_termos.py:57`: contidos em testes maiores, mas ajudam a localizar a falha.
- C4 e C5: junções pequenas entre módulos do crew.
- C2: só com prova no CI, com ffmpeg.

## Descartados, para não repetir

- `hf` e `spacex` em `scripts/radar/leitores.py`: chamados pelo nome guardado em `fontes.py`.
- Métodos de `redes_falsas.py` e `youtube_falso.py`, `handle_*` de `escrita/leitura.py` e passos dos `crew_drill*`: despacho por nome ou gancho.
- `refresh` de `crew_firstmate.py`: inconclusivo; o crew carrega módulos por nome.
- `AaPanel.get_file` e `from_config`: citados no guia da skill. `from_env` é da mesma API pública.
- `ultima_cena` em `escrita/memoria.py`: lida por desempacotamento.
- `ANOTA` em `aprender/leitor.py`: dá nome a um valor de `MODOS`.
- `PUBLICACAO` e `IRREVERSIVEL` em `encaminhar.Trava`: contrato em construção.
- `guardar_video`, `tem_aviso`, `sem_mutante`, `sem_rede` e `recusar_porta_viva`: só testes usam, mas preparam cenário ou são conferidos diretamente; retirada não testada.
- `silencios`, `julgar`, `motion_plano.eventos` e `tem_video`: só testes usam; retirada não testada.
- `robo_prioridade`, `entradas_astra`, `primeiro_envio`, `placar_orquestracao` e `crew_vigia_no_logon`: parecem comandos rodados à mão.
- `freios/test_autoria.py:39` e os dois testes de empate de `poda/test_arquitetura.py`: cada um pega defeito que o par não pega (B4 e B7).
- `test_crew_retomada_auto.py:278`: a sequência dele é outra.
- Testes de workflows e de `limites.json`: guardam configuração.
- `conferir/test_base.py:104` e `test_texto_ao_modelo.py:41`: conferem o verificador que mora no próprio teste.
- `memoria_livre_mb`, `mmss` e `achatar`: juntar as cópias cruzaria módulos.
- `ler_json` e semelhantes (3 linhas, 12 cópias): a mudança custa mais que o ganho.

## Proteções que faltam

- `scripts/video/roteiro_repete.py`: trocar o mínimo de trios por 1 não derruba nenhum dos três módulos de teste rodados.
- `scripts/video/montar/dono.py`: tirar `_preencher_buracos` passa nos 25 testes de `test_dono_silhueta`. Outros módulos não rodaram com esse defeito.

## Decisões do Dono

- `porta_crew.py`: a classificação dos módulos do crew ainda será usada? Recomendação: retirar, porque os caminhos graves hoje são decididos em `graves.py`.
- `calm-preview.mjs`: ainda serve para escolher a animação? Recomendação: retirar se a escolha já foi feita; o Git guarda o arquivo.
- `porta.decidir` e `sem_a_porta`, `linkedin_direto.py` e `agy_isolada.py` parecem recursos em espera. Recomendação: manter até o Dono dizer que foram abandonados.

## Ordem sugerida

1. PR pequena com os itens 3, 4, 7 e 9 a 12.
2. PR com os itens 1 e 2, com revisão independente.
3. Itens 8 e 13 juntos; o item 14 em PR própria.
4. Um teste para cada proteção que falta.

## Limites

- Passar nos testes não prova falta de uso. A prova de uso é a busca na árvore, que não vê outros repos, a VPS, agendamentos locais nem comandos digitados à mão.
- A busca é por palavra: um nome morto com homônimo citado perto do módulo pode ter escapado.
- "Redundante" vale só para os defeitos listados. Em B1, B2 e B3, o corpo idêntico reforça a conclusão.
- A comparação de testes contidos apontou dezenas de pares; só parte recebeu defeitos plantados.
- Sem ffmpeg nem Playwright, parte dos testes de vídeo e de tela foi pulada.
- Não rodaram a suíte de navegador, os testes JS/TS, os freios, `scripts.mutar` nem o CI. Em JS/TS só houve busca de nomes, não de duplicação.
- Os testes de `.agents/skills` entraram nas buscas estáticas, mas não na linha de base.
- As fronteiras das junções foram lidas em `docs/freios.md`, sem rodar a verificação.
- Os dados dos defeitos plantados estão condensados: o texto completo dos erros e o código dos scripts auxiliares não estão aqui.
- A pesquisa usou só o próprio repo; não há fonte externa a citar.
