## Pergunta

Como a conversa geral e a entrada direta por projeto retomam a mesma intenção, com um trabalho e um recibo, sem duplicar?

Caminhos comparados: (1) conversa única com contexto por projeto; (2) conversa direta sob demanda; (3) equipe permanente.

Já decidido pelo dono (28/12/2026, v2): uma conversa geral mais entrada direta por projeto quando quiser, convergindo para uma intenção, um trabalho e um recibo. Vale para o ensaio, sem ligar Chiefs, usar dados de outros projetos ou ampliar acesso.

## Método

A. Comportamento atual, executado: módulos reais do commit 55cf9cba72efad67c828107f4184cff18701345e, numa cópia feita com `git archive`. HOME, TMPDIR e estado ficaram dentro da pasta do ensaio, e o script recusa rodar se algum caminho sair dela (A0). Herdr, painéis e GitHub são falsos; na Fábrica, só a função `pedidos` rodou.

B. Desenho, executado: modelo só com a biblioteca padrão e dados inventados ("loja", "site", "fabrica").

Correções durante o ensaio: em A1, o script chamou `entregas` sem a identidade da frente; foi corrigido e rodado de novo. No modelo, uma escolha local antiga vencia uma preferência global posterior; foi corrigido e entrou a prova `fonte_depois_da_global`. As saídas são das versões finais.

Depois, os trechos centrais do código foram relidos à parte: repasse, identidade da frente, entrega da Mesa e fila da Fábrica.

## Comandos

```bash
E=$TMPDIR/ens939; mkdir -p $E/repo $E/home $E/tmp
cd /home/runner/work/home-repo/home-repo
git rev-parse HEAD
git archive 55cf9cba | tar -x -C $E/repo
cd $E/repo
# testes existentes
env -i PATH="$PATH" HOME=$E/home TMPDIR=$E/tmp LANG=C.UTF-8 python3 -m unittest scripts.test_crew_chefes scripts.test_crew_chefes_avisos scripts.test_crew_chefes_portao scripts.test_crew_chefes_recados scripts.test_crew_chefes_sono scripts.test_crew_chefes_vigia scripts.test_crew_entregas 2>&1 | tail -40
# parte A
env -i PATH="$PATH" HOME=$E/home TMPDIR=$E/tmp ENSAIO=$E LANG=C.UTF-8 PYTHONWARNINGS=ignore python3 $E/atual.py 2>&1
# parte B (INSTR vem de A16)
env -i PATH="$PATH" HOME=$E/home TMPDIR=$E/tmp LANG=C.UTF-8 INSTR='{"superior":13469,"soma":106688,"frente":15237}' python3 $E/modelo.py
```

### `$E/atual.py` (parte A)

```python
import json, multiprocessing as mp, os, sys, types
from pathlib import Path
from unittest import mock
sys.path.insert(0, os.getcwd())
from scripts.test_crew_chefes import ChefesCase
from scripts.fabrica import fila, achado

def diz(prova, **d): print(json.dumps(dict(prova=prova, **d), ensure_ascii=False))

class Atual(ChefesCase):
    def runTest(self):
        crew, c, ent = self.crew, self.chefes, self.crew.module("crew_entregas")
        raiz = os.environ["ENSAIO"]
        for p in (crew.STATE, crew.ROOT, str(ent.arquivo())): assert os.path.realpath(p).startswith(os.path.realpath(raiz)), p
        diz("A0 isolamento", ok=True)
        ent.arquivo().parent.mkdir(parents=True)
        ent.arquivo().with_name("terminal.json").write_text(json.dumps(dict(ditos={"t-1": {}, "t-9": {}})))
        def tenta(fn):
            try: return fn()
            except crew.Fail as e: return "RECUSADO: " + e.error
        def ch(fn, eu=None, **k): return tenta(lambda: self.rodar("chefes", fn, eu=eu, **k))
        def rep(de, texto=None, para="chief-pm"): return tenta(lambda: self.repassar(para, de, texto)["id"])
        def entregas(ident, *e, eu=None): return ch(ent.registrar_fala, eu, id=ident, entrega=list(e))
        # desligado: a frente aberta pelo dono pode fazer o que?
        nada = lambda a: "PASSOU"
        def frente_tenta(eu):
            r = {k: self_t(k, eu, v) for k, v in dict(spawn=dict(repo="home-repo", dry_run=True), tell=dict(name="home-f", message="siga"),
                mesclar=dict(alvo="home-repo#7", cancelar=False), ask=dict(para="dono"), dono=dict(acao="add", valor="x")).items()}
            r["entregas"] = entregas("t-1", ("chief", "Botao"), eu=eu) if eu else "nao tentado"
            r["repassar"] = ch(c.repassar, eu, chefe="chief-pm", de=None, texto="x", pronto="y") if eu else "nao tentado"
            return r
        def self_t(cmd, eu, campos): return tenta(lambda: self.rodar(cmd, nada, eu=eu, **campos))
        diz("A1 piloto DESLIGADO, frente chief-fabrica", **frente_tenta("chief-fabrica"))
        diz("A1b mesma pessoa sem CREW_CHEFE (vira superior)", **frente_tenta(None))
        self.ligar()
        T = "Troca o botao da loja"
        self.dono_escreve("m-1", T); self.dono_escreve("m-2", T)
        diz("A2 repassar: mesmo texto, ids diferentes", ids=[rep("m-1"), rep("m-2")], na_caixa=self.caixa("chief-pm").count(T))
        diz("A2b repassar: mesmo id", repetido=rep("m-1"), com_texto=rep("m-1", T), outra_frente_com_texto=rep("m-1", T, "chief-x"))
        ch(lambda a: c.andar_o_repasse(a, "feito"), "chief-pm", id="R1", nota="ok"); ch(lambda a: c.andar_o_repasse(a, "feito"), "chief-pm", id="R3", nota="ok"); ch(lambda a: c.andar_o_repasse(a, "feito"), "chief-x", id="R4", nota="ok")
        diz("A2c repassar: mesmo id depois de feito", id=rep("m-1"))
        diz("A3 entregas: terminal t-1 e pagina m-1, mesmo texto", terminal=entregas("t-1", ("chief", T)), pagina=entregas("m-1", ("chief", T)), abertos=len(ent.abertos("chief")), mesmo_id=entregas("m-1", ("chief", T)))
        self.dono_escreve("m-3", "Botao da loja verde"); self.dono_escreve("m-4", "Mudei: botao da loja azul")
        a, b = rep("m-3"), rep("m-4")
        diz("A4 intencao mudou", velho=a, novo=b, estado_do_velho=c.repasses()[a]["estado"], frente_fecha_o_velho=ch(lambda x: c.andar_o_repasse(x, "feito"), "chief-pm", id=a, nota="ficou verde"), campos_do_repasse=sorted(c.repasses()[b]))
        diz("A5 frente ligada tenta ato do superior", **{n: ch(f, "chief-pm", **k) for n, f, k in (("repassar", c.repassar, dict(chefe="chief-x", de="m-1", texto=None, pronto="x")), ("passar", c.passar, dict(chefe="chief-pm", workers=["home-x"])), ("desligar", c.desligar, {}))},
            entregas=entregas("t-9", ("chief", "x"), eu="chief-pm"), dono=self_t("dono", "chief-pm", dict(acao="add", valor="x")), ask=self_t("ask", "chief-pm", dict(para="dono")), tell_worker_alheio=self_t("tell", "chief-pm", dict(name="home-x", message="siga")), fecha_repasse_alheio=ch(lambda x: c.andar_o_repasse(x, "feito"), "chief-x", id=b, nota="x"))
        antes = {n: self.caixa(n) for n in ("chief", "chief-x", "chief-pm")}
        r1 = rep(None, "Usar a maquina de teste das 14h as 15h", "chief-x"); r2 = rep(None, "Usar a maquina de teste das 14h as 15h", "chief-pm")
        diz("A6 mesmo recurso em duas frentes", ids=[r1, r2], aviso_ao_geral=self.caixa("chief")[len(antes["chief"]):])
        r1 = rep(None, "Em tudo: nunca usar vermelho"); r2 = rep(None, "So na loja: usar vermelho")
        diz("A7 local contraria global", ids=[r1, r2], aviso_ao_geral=self.caixa("chief")[len(antes["chief"]):])
        ms, mp_ = ch(c.meus), ch(c.meus, "chief-pm")
        bruto = Path(c.arquivo("repasses.jsonl"))
        os.environ["CREW_CHEFE"] = "chief-pm"
        diz("A8 dados", frente_ve_em_meus=sorted({r["para"] for r in mp_["repasses"]}), frente_le_no_arquivo_comum=sorted({r["para"] for r in c.repasses().values()}), modo=oct(bruto.stat().st_mode & 0o777))
        os.environ.pop("CREW_CHEFE")
        diz("A9 retomada pelo geral, dados sinteticos", bytes_meus=len(json.dumps(ms, ensure_ascii=False).encode()), repasses=len(ms["repasses"]), bytes_caixas=sum(len(x.encode()) for x in self.caixas().values()), bytes_registro=bruto.stat().st_size)
        diz("A10 teste, video e post", resposta=entregas("t-9", ("chief", "Teste do produto"), ("chief", "Material de video"), ("chief", "Rascunho de post")), campos=sorted({k for p in ent.ler() for k in p}))
        # Mesa: fala livre com piloto ligado
        for n in c.FRENTES: self.chief(n)
        mesa = crew.module("crew_mesa"); destino = []
        with mock.patch.object(crew, "tell_chief", lambda p, t, caixa="chief": destino.append(caixa)), mock.patch.object(mesa, "gravar_entrada"):
            mesa.entregar("w3:p3", dict(n=1, origem="mesa", marca="", id="", texto="quero X"))
        diz("A11 fala livre na Mesa vai para", caixa=destino)
        # concorrencia: processos reais
        ctx = mp.get_context("fork")
        def corrida(alvo, n=8):
            q, barra = ctx.Queue(), ctx.Barrier(n)
            ps = [ctx.Process(target=lambda i=i: q.put(alvo(i, barra))) for i in range(n)]
            [p.start() for p in ps]; r = [q.get(timeout=60) for _ in ps]; [p.join() for p in ps]; return r
        def conta(r): return dict(aceitos=sum(not str(x).startswith("RECUSADO") for x in r), recusados=sum(str(x).startswith("RECUSADO") for x in r))
        self.dono_escreve("m-20", "corrida entregas"); 
        def e20(i, b): b.wait(); return entregas("m-20", ("chief", "x"))
        um = conta(corrida(e20)); self.dono_escreve("m-21", "corrida dois resultados")
        def e21(i, b): b.wait(); return entregas("m-21", ("chief", "x"), ("chief", "y"))
        dois = conta(corrida(e21)); estados = ent.estados(ent.ler())
        diz("A12 8 processos, entregas, mesmo id", um_resultado=um, trabalhos_m20=sum(i == "m-20" for i in estados), dois_resultados=dois, trabalhos_m21=1 + sum(p.get("de") == "m-21" for p in ent.ler()))
        soma = dict(aceitos=0, recusados=0); mais = 0
        for n in range(20):
            self.dono_escreve("m-3%02d" % n, "corrida livre %d" % n)
            def r30(i, b, de="m-3%02d" % n): b.wait(); return rep(de)
            x = conta(corrida(r30)); mais += x["aceitos"] > 1; soma = {k: soma[k] + x[k] for k in soma}
        diz("A13 20 rodadas de 8 processos, repassar, mesmo id, sem forcar", rodadas_com_duplicata=mais, **soma)
        self.dono_escreve("m-40", "corrida forcada"); real = c.recusar_repetido
        def r40(i, b):
            def espera(a): real(a); b.wait()
            c.recusar_repetido = espera; return rep("m-40")
        r = corrida(r40, 2); diz("A14 janela forcada entre conferir e trancar", ids=sorted(r))
        # Fabrica: a chave da fila e o numero da issue
        def issue(n): return dict(number=n, user=dict(id=1), labels=[dict(name=fila.IMPLEMENTAR), dict(name=fila.ESPERA)], body=T)
        ev = [dict(event="labeled", label=dict(name=m), actor=dict(id=1), created_at="2026-12-30T0%d:00:00Z" % i) for i, m in enumerate((fila.ESPERA, fila.IMPLEMENTAR))]
        cli = types.SimpleNamespace(repositorio="d/r", todas=lambda p: ev)
        pr = [dict(head=dict(ref="agent/issue-1-99"))]
        def pedidos(ns, prs=(), ativas=()):
            with mock.patch.object(fila, "issues_com", lambda *_: {n: issue(n) for n in ns}), mock.patch.object(fila, "pode_pedir", lambda _: lambda p: True): return [p.numero for p in fila.pedidos(cli, prs, ativas)]
        diz("A15 Fabrica", uma_issue_duas_etiquetas=pedidos([1]), duas_issues_mesmo_corpo=pedidos([1, 2]), issue_ja_ativa=pedidos([1], ativas=[1]), issue_ja_com_pr=pedidos([1], prs=pr))
        sono = crew.module("crew_chefes_sono")
        t = {f: sum(os.path.getsize(os.path.join(crew.ROOT, g)) for g in (*sono.GUIAS, "docs/chefes/%s.md" % f)) for f in c.FRENTES}
        diz("A16 bytes de instrucao por frente (arquivos reais)", por_frente=t, soma=sum(t.values()), superior=os.path.getsize(os.path.join(crew.ROOT, sono.GUIAS[0])) + os.path.getsize(os.path.join(crew.ROOT, "docs/chefes/superior.md")))

if __name__ == "__main__":
    import unittest; unittest.main(verbosity=0)
```

### `$E/modelo.py` (parte B)

```python
import contextlib, fcntl, json, multiprocessing as mp, os, re, sys, tempfile, unicodedata
GERAL = "geral"
class Recusa(Exception): pass
def norma(t):
    t = unicodedata.normalize("NFKD", t.casefold())
    return " ".join(re.findall(r"\w+", "".join(c for c in t if not unicodedata.combining(c))))
def bytes_(x): return len(json.dumps(x, ensure_ascii=False).encode())

class Registro:
    """Um arquivo, uma trava. Quem decide se duas frases sao a mesma intencao e o Chief; o registro so obriga a decidir."""
    def __init__(self, pasta, trava=True): self.arq, self.trava, self.pausa = os.path.join(pasta, "intencoes.jsonl"), trava, None
    @contextlib.contextmanager
    def tx(self):
        with open(self.arq + ".lock", "a+b") as f:
            if self.trava: fcntl.flock(f, fcntl.LOCK_EX)
            yield self.ler()
    def linhas(self):
        if not os.path.exists(self.arq): return []
        with open(self.arq, encoding="utf-8") as f: return [json.loads(x) for x in f]
    def grava(self, **d):
        with open(self.arq, "a", encoding="utf-8") as f: f.write(json.dumps(d, ensure_ascii=False) + "\n")
    def ler(self):
        s = dict(i={}, pref={}, excecao={}, local={}, sobe=[])
        for l in self.linhas():
            t, k = l["t"], l.get("id")
            if t == "nova": s["i"][k] = dict(l["dados"], id=k, versao=1, estado="aberta", falas=[l["fala"]], trabalho=None, aut={})
            elif t == "fala": s["i"][k]["falas"].append(l["fala"])
            elif t == "versao": s["i"][k].update(versao=l["v"], texto=l["texto"], aut={}, falas=s["i"][k]["falas"] + [l["fala"]], entregas={e: "aberta" for e in s["i"][k]["entregas"]})
            elif t == "trabalho": s["i"][k]["trabalho"] = l["ref"]
            elif t == "recibo":
                s["i"][k]["entregas"][l["entrega"]] = "entregue"
                if "aberta" not in s["i"][k]["entregas"].values(): s["i"][k]["estado"] = "feita"
            elif t == "autoriza": s["i"][k]["aut"][l["entrega"]] = l["v"]
            elif t == "unida": s["i"][k]["estado"] = "unida a " + l["a"]; s["i"][l["a"]]["falas"] += s["i"][k]["falas"]
            elif t == "pref": s["pref"][l["chave"]] = l["valor"]
            elif t == "excecao": s["excecao"][l["projeto"], l["chave"]] = l["valor"]
            elif t == "local": s["local"][l["projeto"], l["chave"]] = l["valor"]
            elif t == "sobe": s["sobe"].append(l["motivo"])
        return s
    def pode(self, quem, projeto):
        if quem not in (GERAL, projeto): raise Recusa("%s nao mexe em %s" % (quem, projeto))
    def propor(self, quem, fala, projeto, texto, entregas=("resultado",), recursos=(), juizo=None, vistos=()):
        """juizo: None, 'nova' ou o id da intencao que o Chief julgou ser a mesma."""
        self.pode(quem, projeto)
        with self.tx() as s:
            if self.pausa: self.pausa()
            do = [i for i in s["i"].values() if i["projeto"] == projeto]
            for i in do:
                if fala in i["falas"]: return dict(id=i["id"], como="mesma fala")
            ab = [i for i in do if i["estado"] == "aberta"]
            igual = next((i for i in ab if norma(i["texto"]) == norma(texto)), None)
            if igual or juizo in [i["id"] for i in ab]:
                k = igual["id"] if igual else juizo
                self.grava(t="fala", id=k, fala=fala, texto=texto, juiz=quem); return dict(id=k, como="texto igual" if igual else "julgada a mesma")
            if ab and not (juizo == "nova" and {i["id"] for i in ab} <= set(vistos)):
                return dict(id=None, como="julgar", candidatas=[dict(id=i["id"], texto=i["texto"]) for i in ab])
            k = "I%d" % (len(s["i"]) + 1)
            self.grava(t="nova", id=k, fala=fala, dados=dict(projeto=projeto, texto=texto, entregas={e: "aberta" for e in entregas}, recursos=list(recursos)))
            for i in s["i"].values():
                for r in set(recursos) & set(i["recursos"]):
                    if i["estado"] == "aberta" and i["projeto"] != projeto: self.grava(t="sobe", motivo=dict(recurso=r, entre=[i["id"], k]))
            return dict(id=k, como="nova")
    def intencao(self, s, quem, k, v=None):
        i = s["i"][k]; self.pode(quem, i["projeto"])
        if v is not None and v != i["versao"]: raise Recusa("%s esta na versao %d, nao na %d" % (k, i["versao"], v))
        if i["estado"] != "aberta": raise Recusa("%s %s" % (k, i["estado"]))
        return i
    def alterar(self, quem, k, v, fala, texto):
        with self.tx() as s: self.intencao(s, quem, k, v); self.grava(t="versao", id=k, v=v + 1, fala=fala, texto=texto); return v + 1
    def despachar(self, quem, k, v, abrir):
        if quem != GERAL: raise Recusa("so o geral despacha")
        with self.tx() as s:
            i = self.intencao(s, quem, k, v)
            if any(k in m["entre"] for m in s["sobe"]): raise Recusa("recurso em conflito: decidir antes")
            if i["trabalho"]: return i["trabalho"]
            ref = abrir(k); self.grava(t="trabalho", id=k, ref=ref); return ref
    def recibo(self, quem, k, v, entrega):
        with self.tx() as s:
            i = self.intencao(s, quem, k, v)
            if i["entregas"][entrega] != "aberta": raise Recusa("recibo repetido")
            self.grava(t="recibo", id=k, v=v, entrega=entrega)
    def autorizar(self, quem, k, v, entrega, sim_do_dono=None):
        if quem != GERAL or not sim_do_dono: raise Recusa("publicar pede o geral e um sim do dono")
        with self.tx() as s:
            if s["i"][k]["versao"] != v: raise Recusa("versao velha")
            self.grava(t="autoriza", id=k, v=v, entrega=entrega, sim=sim_do_dono)
    def pode_publicar(self, k, entrega): i = self.ler()["i"][k]; return i["aut"].get(entrega) == i["versao"]
    def unir(self, quem, k, a):
        if quem != GERAL: raise Recusa("so o geral une")
        with self.tx() as s: self.intencao(s, quem, k); self.grava(t="unida", id=k, a=a); return s["i"][k]["trabalho"]
    def preferir(self, quem, chave, valor, projeto=None, sim_do_dono=None):
        with self.tx() as s:
            if projeto is None or sim_do_dono:
                if quem != GERAL: raise Recusa("preferencia global e excecao so pelo geral")
                self.grava(t="excecao" if projeto else "pref", projeto=projeto, chave=chave, valor=valor); return "gravada"
            self.pode(quem, projeto)
            if chave in s["pref"] and s["pref"][chave] != valor:
                self.grava(t="sobe", motivo=dict(chave=chave, projeto=projeto, entre=[])); return "subiu"
            self.grava(t="local", projeto=projeto, chave=chave, valor=valor); return "local"
    def vale(self, projeto, chave): s, k = self.ler(), (projeto, chave); return s["excecao"].get(k, s["pref"].get(chave, s["local"].get(k)))
    def compacto(self, quem):
        campos = ("id", "projeto", "versao", "texto", "trabalho", "entregas")
        return [{c: i[c] for c in campos} for i in self.ler()["i"].values() if i["estado"] == "aberta" and quem in (GERAL, i["projeto"])]

def recusa(fn, *a, **k):
    try: fn(*a, **k)
    except Recusa as e: return str(e)
    raise AssertionError("deveria recusar")
def diz(p, **d): print(json.dumps(dict(prova=p, **d), ensure_ascii=False))

# (nome do caminho, quem recebe a fala feita na entrada do projeto, sessoes abertas)
CAMINHOS = (("1 conversa unica", lambda p: GERAL), ("2 direta sob demanda", lambda p: p), ("3 equipe permanente", lambda p: p))
def provas(caminho, dono_da_entrada):
    d = tempfile.mkdtemp(); r = Registro(d); issues = []; L = dono_da_entrada("loja"); S = dono_da_entrada("site")
    abrir = lambda k: issues.append(k) or "#%d" % (100 + len(issues))
    res = {}
    a = r.propor(GERAL, "m-1", "loja", "Troca o botão da loja"); b = r.propor(L, "t-1", "loja", "troca o botao da loja!")
    ref = r.despachar(GERAL, a["id"], 1, abrir); assert a["id"] == b["id"] and ref == r.despachar(GERAL, b["id"], 1, abrir) and len(issues) == 1
    r.recibo(L, "I1", 1, "resultado"); res["mesmo pedido"] = dict(intencoes=1, trabalhos=len(issues), segundo_recibo=recusa(r.recibo, GERAL, "I1", 1, "resultado"))
    r.propor(GERAL, "m-2", "loja", "Botão verde"); v1 = r.despachar(GERAL, "I2", 1, abrir); v = r.alterar(L, "I2", 1, "t-2", "Mudei: botão azul")
    res["intencao muda"] = dict(versao=v, recibo_velho=recusa(r.recibo, L, "I2", 1, "resultado"), alteracao_velha=recusa(r.alterar, GERAL, "I2", 1, "m-9", "botão roxo"), mesmo_trabalho=r.despachar(GERAL, "I2", 2, abrir) == v1)
    r.preferir(GERAL, "cor", "sem vermelho")
    res["escolhas"] = dict(local=r.preferir(L, "fonte", "serifada", "loja"), sobe_ao_geral=len(r.ler()["sobe"]), contra_global=r.preferir(L, "cor", "vermelho", "loja"), vale_na_loja=r.vale("loja", "cor"), sobe_depois=len(r.ler()["sobe"]))
    r.preferir(GERAL, "cor", "vermelho", "loja", sim_do_dono="m-3"); res["escolhas"].update(com_sim_na_loja=r.vale("loja", "cor"), no_site=r.vale("site", "cor"))
    res["escolhas"]["fonte_antes"] = r.vale("loja", "fonte"); r.preferir(GERAL, "fonte", "sem serifa"); res["escolhas"]["fonte_depois_da_global"] = r.vale("loja", "fonte")
    r.propor(S, "t-4", "site", "Gravar o site na maquina de teste", recursos=["maquina-14h"]); r.propor(L, "t-5", "loja", "Testar o produto e contar", ("teste", "video", "post"), ["maquina-14h"], "nova", ["I2"])
    res["recurso"] = dict(subiu=r.ler()["sobe"][-1], despacho=recusa(r.despachar, GERAL, "I4", 1, abrir))
    for e in ("teste", "video", "post"): r.recibo(L, "I4", 1, e)
    res["teste, video, post"] = dict(entregas=r.ler()["i"]["I4"]["entregas"], publicar=[r.pode_publicar("I4", e) for e in ("teste", "video", "post")], frente_autoriza=recusa(r.autorizar, "loja", "I4", 1, "post", "m-5"), sem_sim=recusa(r.autorizar, GERAL, "I4", 1, "post"))
    r.autorizar(GERAL, "I4", 1, "video", "m-6"); res["teste, video, post"]["so_video_com_sim"] = [r.pode_publicar("I4", e) for e in ("teste", "video", "post")]
    res["autoridade e dados"] = dict(entrada_direta_e_de=L, frente_despacha=recusa(r.despachar, "loja", "I2", 2, abrir), loja_ve=sorted({i["projeto"] for i in r.compacto("loja")}), geral_ve=sorted({i["projeto"] for i in r.compacto(GERAL)}), site_mexe_na_loja=recusa(r.alterar, "site", "I2", 2, "t-7", "x"))
    return res

def palavras_diferentes():
    r = Registro(tempfile.mkdtemp()); issues = []; abrir = lambda k: issues.append(k) or "#%d" % (100 + len(issues))
    r.propor(GERAL, "m-1", "loja", "Troca o botão da loja"); b = r.propor("loja", "t-1", "loja", "O botão de comprar ficou feio, muda ele")
    diz("N1 palavras diferentes, sem juizo", resposta=b, intencoes=len(r.ler()["i"]))
    diz("N1 juizo certo", resposta=r.propor("loja", "t-1", "loja", "O botão de comprar ficou feio, muda ele", juizo="I1"), falas=r.ler()["i"]["I1"]["falas"])
    n = r.propor("loja", "t-2", "loja", "Muda o botão feio da loja", juizo="nova", vistos=["I1"]); [r.despachar(GERAL, k, 1, abrir) for k in ("I1", n["id"])]
    diz("N2 FALHA: juizo errado 'nova'", resposta=n, trabalhos=len(issues), ao_unir_cancelar=r.unir(GERAL, "I2", "I1"), abertas=len(r.compacto(GERAL)))
    n = r.propor("loja", "t-3", "loja", "Muda o botão do rodapé", juizo="I1")
    diz("N3 FALHA: juizo errado 'a mesma'", resposta=n, consequencia="pedido escondido em I1; so aparece se o recibo repetir as falas", falas=r.ler()["i"]["I1"]["falas"])
    diz("N4 juizo com lista velha", resposta=r.propor("loja", "t-4", "loja", "Rodapé novo", juizo="nova", vistos=[])["como"])
    r.recibo(GERAL, "I1", 1, "resultado"); diz("N5 mesmo texto depois de feito", resposta=r.propor("loja", "t-9", "loja", "Troca o botão da loja"))
    r = Registro(tempfile.mkdtemp()); r.propor(GERAL, "m-1", "loja", "Troca o botão"); n = r.propor("site", "t-1", "site", "Troca o botão")
    diz("N6 FALHA: mesmo pedido classificado em projetos diferentes", resposta=n, intencoes=len(r.ler()["i"]))

def corrida(fn, n=8):
    ctx = mp.get_context("fork"); q, b = ctx.Queue(), ctx.Barrier(n)
    def um(i):
        try: q.put(fn(i, b))
        except Recusa as e: q.put("RECUSA")
    ps = [ctx.Process(target=um, args=(i,)) for i in range(n)]; [p.start() for p in ps]; s = [q.get(timeout=60) for _ in ps]; [p.join() for p in ps]; return s
def concorrencia():
    ok = 0
    for _ in range(20):
        r = Registro(tempfile.mkdtemp()); corrida(lambda i, b: (b.wait(), r.propor(GERAL if i % 2 else "loja", "f-%d" % i, "loja", "Troca o botão"))[1]); x = r.ler()["i"]
        s = corrida(lambda i, b: (b.wait(), r.alterar(GERAL, "I1", 1, "g-%d" % i, "texto %d" % i))[1]); ok += len(x) == 1 and len(x["I1"]["falas"]) == 8 and s.count("RECUSA") == 7
    diz("C1 com trava: 20 rodadas de 8 processos", uma_intencao_8_falas_e_1_alteracao_vencedora=ok)
    r = Registro(tempfile.mkdtemp(), trava=False)
    def sem(i, b): r.pausa = b.wait; return r.propor(GERAL, "f-%d" % i, "loja", "Troca o botão")["como"]
    s = corrida(sem, 2); diz("C2 FALHA esperada: sem trava, janela forcada", respostas=s, linhas_nova=sum(l["t"] == "nova" for l in r.linhas()))
    r = Registro(tempfile.mkdtemp()); s = corrida(lambda i, b: (b.wait(), r.propor(GERAL, "f-%d" % i, "loja", ["Troca o botão", "Botão feio, muda"][i])["como"])[1], 2)
    diz("C3 palavras diferentes ao mesmo tempo", respostas=sorted(s), intencoes=len(r.ler()["i"]))

INSTR = json.loads(os.environ["INSTR"])  # bytes reais medidos em A16
def carga():
    """12 pedidos em 3 projetos; 6 falados de novo na outra entrada (3 com o mesmo texto, 3 com outras palavras); 2 mudancas; 2 conflitos."""
    P = ("loja", "site", "fabrica"); conversa = "x" * 600  # 600 bytes por fala: suposicao
    for nome, ent in CAMINHOS + (("0 duas entradas sem registro (chave = id da fala)", None),):
        r = Registro(tempfile.mkdtemp()); issues = []; c = dict(falas_do_dono=0, julgamentos=0, mensagens_entre_chiefs=0, conflitos_ao_geral=0); lido = 0; abertas = {GERAL}
        abrir = lambda k: issues.append(k) or len(issues)
        def fala(n, direta, p, texto, rec=(), certo=None):
            nonlocal lido
            c["falas_do_dono"] += 1
            if ent is None: issues.append(n); return
            quem = ent(p) if direta else GERAL; abertas.add(quem); lido += bytes_(r.compacto(p))
            x = r.propor(quem, n, p, texto, recursos=rec)
            if x["como"] == "julgar": c["julgamentos"] += 1; x = r.propor(quem, n, p, texto, recursos=rec, juizo=certo or "nova", vistos=[k["id"] for k in x["candidatas"]])
            if nome[0] == "3": c["mensagens_entre_chiefs"] += 1 if direta else 3
            return x["id"]
        for n in range(12):
            p = P[n % 3]; k = fala("m%d" % n, n % 2, p, "Pedido %d de %s" % (n, p), ["maquina"] if n in (0, 1) else ["post"] if n in (4, 5) else ())
            if n < 6: fala("r%d" % n, not n % 2, p, ("Pedido %d de %s" if n < 3 else "Outra forma do %d em %s") % (n, p), certo=k)
        for n, k in ((20, "I1"), (21, "I2")):
            c["falas_do_dono"] += 1
            if ent: r.alterar(GERAL, k, 1, "m%d" % n, "Pedido mudado")
            else: issues.append(n)
        if ent is None: diz("M " + nome, **c, trabalhos=len(issues), duplicados=len(issues) - 12); continue
        s = r.ler(); c["conflitos_ao_geral"] = len(s["sobe"]); presos = {k for m in s["sobe"] for k in m["entre"]}
        for i in list(s["i"].values()):
            if i["id"] not in presos: r.despachar(GERAL, i["id"], i["versao"], abrir)
        n_s = 8 if nome[0] == "3" else len(abertas); instr = INSTR["superior"] + (INSTR["soma"] if nome[0] == "3" else (n_s - 1) * INSTR["frente"])
        diz("M " + nome, **c, intencoes=len(s["i"]), trabalhos_liberados=len(issues), duplicados=len(s["i"]) - 12, presos_por_conflito=len(presos), conversas_abertas=n_s, bytes_instrucao=instr, bytes_registro_lidos=lido, bytes_retomada_geral=bytes_(r.compacto(GERAL)), bytes_conversa_inteira_suposta=600 * c["falas_do_dono"])
if __name__ == "__main__":
    base = provas(*CAMINHOS[0]); diz("P " + CAMINHOS[0][0], **base)
    for x in CAMINHOS[1:]:
        res = provas(*x); diz("P " + x[0] + ": so o que difere do caminho 1", **{k: {c: v for c, v in res[k].items() if v != base[k][c]} for k in res if res[k] != base[k]})
    palavras_diferentes(); concorrencia(); carga()
```

## Dados e saída bruta

### Testes existentes

```
Ran 84 tests in 5.384s

OK
```

Esta saída está resumida: o comando mostrou só as últimas 40 linhas, e delas foram omitidos os pontos de progresso, os `ResourceWarning` de arquivo não fechado e a linha esperada de um teste: `{"ok": false, "step": "chefes", "error": "sem memória"}`.

### Parte A, saída completa

```
{"prova": "A0 isolamento", "ok": true}
{"prova": "A1 piloto DESLIGADO, frente chief-fabrica", "spawn": "RECUSADO: o piloto está desligado: quem abre worker é o superior", "tell": "RECUSADO: o piloto está desligado: quem manda nos workers é o superior. Grave o seu arquivo da frente e pare", "mesclar": "RECUSADO: o piloto está desligado: quem junta PR é o superior", "ask": "RECUSADO: só o superior fala com o dono: mande a pergunta com a sua recomendação por `crew.py tell chief \"...\"`", "dono": "RECUSADO: só o superior fala com o dono: mande a pergunta com a sua recomendação por `crew.py tell chief \"...\"`", "entregas": "RECUSADO: só o superior faz isto", "repassar": "RECUSADO: só o superior faz isto"}
{"prova": "A1b mesma pessoa sem CREW_CHEFE (vira superior)", "spawn": "PASSOU", "tell": "PASSOU", "mesclar": "PASSOU", "ask": "PASSOU", "dono": "PASSOU", "entregas": "nao tentado", "repassar": "nao tentado"}
{"prova": "A2 repassar: mesmo texto, ids diferentes", "ids": ["R1", "R2"], "na_caixa": 2}
{"prova": "A2b repassar: mesmo id", "repetido": "RECUSADO: m-1 já foi com o R1 para chief-pm; se a mensagem tem outro assunto, copie em --texto só a parte de chief-pm", "com_texto": "R3", "outra_frente_com_texto": "R4"}
{"prova": "A2c repassar: mesmo id depois de feito", "id": "R5"}
{"prova": "A3 entregas: terminal t-1 e pagina m-1, mesmo texto", "terminal": {"ok": true, "pedidos": ["t-1"]}, "pagina": {"ok": true, "pedidos": ["m-1"]}, "abertos": 2, "mesmo_id": {"ok": true, "pedidos": ["m-1"]}}
{"prova": "A4 intencao mudou", "velho": "R6", "novo": "R7", "estado_do_velho": "enviado", "frente_fecha_o_velho": {"ok": true, "id": "R6", "estado": "feito"}, "campos_do_repasse": ["at", "de", "estado", "id", "para", "pronto", "texto"]}
{"prova": "A5 frente ligada tenta ato do superior", "repassar": "RECUSADO: só o superior faz isto", "passar": "RECUSADO: só o superior faz isto", "desligar": "RECUSADO: só o superior faz isto", "entregas": "RECUSADO: só o superior faz isto", "dono": "RECUSADO: só o superior fala com o dono: mande a pergunta com a sua recomendação por `crew.py tell chief \"...\"`", "ask": "RECUSADO: só o superior fala com o dono: mande a pergunta com a sua recomendação por `crew.py tell chief \"...\"`", "tell_worker_alheio": "RECUSADO: home-x responde a chief-x, e você é chief-pm: não mandei. Fale com o chefe dele: `crew.py tell chief-x \"...\"`. Só o superior troca o responsável: `crew.py chefes passar chief-pm <worker>`", "fecha_repasse_alheio": "RECUSADO: R7 é de chief-pm"}
{"prova": "A6 mesmo recurso em duas frentes", "ids": ["R8", "R9"], "aviso_ao_geral": ""}
{"prova": "A7 local contraria global", "ids": ["R10", "R11"], "aviso_ao_geral": ""}
{"prova": "A8 dados", "frente_ve_em_meus": ["chief-pm"], "frente_le_no_arquivo_comum": ["chief-pm", "chief-x"], "modo": "0o644"}
{"prova": "A9 retomada pelo geral, dados sinteticos", "bytes_meus": 1263, "repasses": 7, "bytes_caixas": 2591, "bytes_registro": 2174}
{"prova": "A10 teste, video e post", "resposta": {"ok": true, "pedidos": ["t-9", "n-33eb4215", "n-9c4f7c76"]}, "campos": ["de", "estado", "hora", "id", "nota", "quem", "texto", "tipo"]}
{"prova": "A11 fala livre na Mesa vai para", "caixa": ["chief-atencao"]}
{"prova": "A12 8 processos, entregas, mesmo id", "um_resultado": {"aceitos": 8, "recusados": 0}, "trabalhos_m20": 1, "dois_resultados": {"aceitos": 1, "recusados": 7}, "trabalhos_m21": 2}
{"prova": "A13 20 rodadas de 8 processos, repassar, mesmo id, sem forcar", "rodadas_com_duplicata": 20, "aceitos": 94, "recusados": 66}
----------------------------------------------------------------------
Ran 1 test in 3.590s

OK
{"prova": "A14 janela forcada entre conferir e trancar", "ids": ["R106", "R107"]}
{"prova": "A15 Fabrica", "uma_issue_duas_etiquetas": [1], "duas_issues_mesmo_corpo": [1, 2], "issue_ja_ativa": [], "issue_ja_com_pr": []}
{"prova": "A16 bytes de instrucao por frente (arquivos reais)", "por_frente": {"chief-fabrica": 15450, "chief-x": 15221, "chief-youtube": 15206, "chief-gravacao": 15223, "chief-atencao": 15162, "chief-coletor": 15189, "chief-pm": 15237}, "soma": 106688, "superior": 13469}
```

Os ids `n-…` são sorteados e os totais de A13 variam. Na execução anterior foram 87 aceitos e 73 recusados, também com duplicata nas 20 rodadas.

### Parte B, saída completa

```
{"prova": "P 1 conversa unica", "mesmo pedido": {"intencoes": 1, "trabalhos": 1, "segundo_recibo": "I1 feita"}, "intencao muda": {"versao": 2, "recibo_velho": "I2 esta na versao 2, nao na 1", "alteracao_velha": "I2 esta na versao 2, nao na 1", "mesmo_trabalho": true}, "escolhas": {"local": "local", "sobe_ao_geral": 0, "contra_global": "subiu", "vale_na_loja": "sem vermelho", "sobe_depois": 1, "com_sim_na_loja": "vermelho", "no_site": "sem vermelho", "fonte_antes": "serifada", "fonte_depois_da_global": "sem serifa"}, "recurso": {"subiu": {"recurso": "maquina-14h", "entre": ["I3", "I4"]}, "despacho": "recurso em conflito: decidir antes"}, "teste, video, post": {"entregas": {"teste": "entregue", "video": "entregue", "post": "entregue"}, "publicar": [false, false, false], "frente_autoriza": "publicar pede o geral e um sim do dono", "sem_sim": "publicar pede o geral e um sim do dono", "so_video_com_sim": [false, true, false]}, "autoridade e dados": {"entrada_direta_e_de": "geral", "frente_despacha": "so o geral despacha", "loja_ve": ["loja"], "geral_ve": ["loja", "site"], "site_mexe_na_loja": "site nao mexe em loja"}}
{"prova": "P 2 direta sob demanda: so o que difere do caminho 1", "autoridade e dados": {"entrada_direta_e_de": "loja"}}
{"prova": "P 3 equipe permanente: so o que difere do caminho 1", "autoridade e dados": {"entrada_direta_e_de": "loja"}}
{"prova": "N1 palavras diferentes, sem juizo", "resposta": {"id": null, "como": "julgar", "candidatas": [{"id": "I1", "texto": "Troca o botão da loja"}]}, "intencoes": 1}
{"prova": "N1 juizo certo", "resposta": {"id": "I1", "como": "julgada a mesma"}, "falas": ["m-1", "t-1"]}
{"prova": "N2 FALHA: juizo errado 'nova'", "resposta": {"id": "I2", "como": "nova"}, "trabalhos": 2, "ao_unir_cancelar": "#102", "abertas": 1}
{"prova": "N3 FALHA: juizo errado 'a mesma'", "resposta": {"id": "I1", "como": "julgada a mesma"}, "consequencia": "pedido escondido em I1; so aparece se o recibo repetir as falas", "falas": ["m-1", "t-1", "t-2", "t-3"]}
{"prova": "N4 juizo com lista velha", "resposta": "julgar"}
{"prova": "N5 mesmo texto depois de feito", "resposta": {"id": "I3", "como": "nova"}}
{"prova": "N6 FALHA: mesmo pedido classificado em projetos diferentes", "resposta": {"id": "I2", "como": "nova"}, "intencoes": 2}
{"prova": "C1 com trava: 20 rodadas de 8 processos", "uma_intencao_8_falas_e_1_alteracao_vencedora": 20}
{"prova": "C2 FALHA esperada: sem trava, janela forcada", "respostas": ["nova", "nova"], "linhas_nova": 2}
{"prova": "C3 palavras diferentes ao mesmo tempo", "respostas": ["julgar", "nova"], "intencoes": 1}
{"prova": "M 1 conversa unica", "falas_do_dono": 20, "julgamentos": 12, "mensagens_entre_chiefs": 0, "conflitos_ao_geral": 2, "intencoes": 12, "trabalhos_liberados": 8, "duplicados": 0, "presos_por_conflito": 4, "conversas_abertas": 1, "bytes_instrucao": 13469, "bytes_registro_lidos": 3570, "bytes_retomada_geral": 1559, "bytes_conversa_inteira_suposta": 12000}
{"prova": "M 2 direta sob demanda", "falas_do_dono": 20, "julgamentos": 12, "mensagens_entre_chiefs": 0, "conflitos_ao_geral": 2, "intencoes": 12, "trabalhos_liberados": 8, "duplicados": 0, "presos_por_conflito": 4, "conversas_abertas": 4, "bytes_instrucao": 59180, "bytes_registro_lidos": 3570, "bytes_retomada_geral": 1559, "bytes_conversa_inteira_suposta": 12000}
{"prova": "M 3 equipe permanente", "falas_do_dono": 20, "julgamentos": 12, "mensagens_entre_chiefs": 36, "conflitos_ao_geral": 2, "intencoes": 12, "trabalhos_liberados": 8, "duplicados": 0, "presos_por_conflito": 4, "conversas_abertas": 8, "bytes_instrucao": 120157, "bytes_registro_lidos": 3570, "bytes_retomada_geral": 1559, "bytes_conversa_inteira_suposta": 12000}
{"prova": "M 0 duas entradas sem registro (chave = id da fala)", "falas_do_dono": 20, "julgamentos": 0, "mensagens_entre_chiefs": 0, "conflitos_ao_geral": 0, "trabalhos": 20, "duplicados": 8}
```

## Resultado

**Recomendação: caminho 2, conversa direta sob demanda**, com `chefes` desligado e só no home-repo. As duas entradas escrevem no mesmo registro de intenção, e só o geral despacha para a Fábrica. A chave do trabalho deixa de ser o id da mensagem e passa a ser o id da intenção mais a versão.

### O que o código faz hoje

| Prova pedida | Hoje, executado | Onde |
|---|---|---|
| Um trabalho e um recibo | **Falha** com ids diferentes: R1 e R2 no repasse, `t-1` e `m-1` nas entregas | `scripts/crew_chefes.py:259-284`, `scripts/crew_entregas.py:98-121` |
| Mesmo id repetido | O repasse recusa, mas aceita com `--texto` ou depois de `feito`. Nas entregas não nasce outro trabalho | `scripts/crew_chefes.py:259-266` |
| Escritas simultâneas | Entregas: correto. Repasse: **duplicou nas 20 rodadas**, porque confere antes de trancar | `scripts/crew_chefes.py:273` e `277` |
| Intenção nova invalida a antiga | **Falha**: o repasse velho segue aberto e a frente consegue fechá-lo como feito; não há campo de versão | `scripts/crew_chefes.py:281`, `296-308` |
| Conflito de recurso sobe | **Falha**: as duas frentes recebem e o geral não é avisado | `scripts/crew_chefes.py:269-284` |
| Preferência global prevalece | **Nenhuma trava**: o pedido contrário passa sem aviso | mesmo trecho |
| Entrada direta não amplia autoridade | Passa **se** `CREW_CHEFE` estiver definida. Sem ela, a sessão vira superior | `scripts/crew_chefes.py:44-46`, `235-237`; `scripts/crew_chefes_portao.py:13-26`, `96-118` |
| Geral retoma sem ler tudo | Parcial: `chefes meus` resume repasses, mas a frente não pode registrar a conversa direta | `scripts/crew_chefes.py:319-334` |
| Dados isolados | **Falha**: `meus` filtra, mas o arquivo comum é legível por todas as frentes (modo 0644) | `scripts/crew_chefes.py:252-256` |
| Teste, vídeo e post separados | Passa: três ids. O registro não tem campo de autorização de publicação | `scripts/crew_entregas.py:109-120` |

O problema já existe na conversa única: terminal (`t-…`) e página (`m-…`) são duas entradas com ids diferentes.

### Comentário anterior, reconferido

- **Confirmado:** R1 e R2 para o mesmo texto. Com o piloto ligado, a fala livre na Mesa vai ao `chief-atencao` (`scripts/crew_mesa.py:182-188`), contra `docs/chefes/README.md:79`.
- **Não se sustenta:** mudar o esquema de `pedidos.jsonl` não é obrigatório. Um arquivo próprio que aponta para o id do pedido evita mexer no que a página lê.
- **Superado pela decisão do dono:** começar pelo caminho 1 e usar o PerpetualMiner.

### Comparação dos três caminhos

Contagens do modelo, com a mesma carga inventada: 12 pedidos, 6 repetidos na outra entrada e 2 alterações. Não são medidas de uso real.

| | 1. Conversa única | 2. Direta sob demanda | 3. Equipe permanente |
|---|---|---|---|
| Provas do desenho | passam | passam | passam |
| Trabalhos duplicados com o registro | 0 | 0 | 0 |
| Mensagens entre chiefs | 0 | 0 | 36 |
| Conversas abertas | 1 | 4 | 8 |
| Instruções carregadas | 13.469 bytes | 59.180 bytes | 120.157 bytes |
| Perguntas "é o mesmo pedido?" ao Chief | 12 | 12 | 12 |
| Trabalhos liberados / presos por conflito | 8 / 4 | 8 / 4 | 8 / 4 |
| Atende à decisão do dono | não | **sim** | sim, com custo maior |
| Principal risco | misturar assuntos | sessão aberta sem identidade | repasses e contexto parado |

Sem o registro, as mesmas 20 falas viram 20 trabalhos, 8 a mais, supondo que nenhum Chief percebe a repetição. A retomada do geral lê 1.559 bytes, contra 12.000 da conversa inteira, supondo 600 por fala. As mensagens entre chiefs e os zeros de duplicação decorrem das regras do modelo e de juízos sempre certos. Os bytes de instrução usam tamanhos reais de arquivo; no caminho 2, cada conversa direta usa o tamanho do `chief-pm`.

### Como decidir que é a mesma intenção

1. Mesmo id de fala: é a mesma, automaticamente.
2. Mesmo texto, sem contar acento, caixa e pontuação, no mesmo projeto e ainda aberto: é a mesma, automaticamente.
3. Texto diferente: o registro devolve as intenções abertas e não cria nada até o Chief responder "é a I1" ou "é nova". Se surgir outra candidata, pergunta de novo.
4. Na dúvida, o Chief pergunta ao dono em uma linha.

O juízo pode errar. "Nova" por engano cria dois trabalhos (N2); o geral une, mas o segundo precisa ser cancelado. "A mesma" por engano esconde um pedido (N3), o que é pior: o recibo deve repetir todas as falas que atende. Projeto classificado errado duplica sem aviso (N6): o geral confere a lista completa antes de despachar.

### Frente não é repositório

Frente é um trabalho grande com destino e pode cruzar repos (`GLOSSARY.md`). Os sete chiefs são áreas: cinco não têm repo próprio, e o `chief-pm` tem dois (`scripts/crew_chefes.py:11-19`). O registro deve guardar `projeto`, `frente` e `repo` separados. O modelo só testou `projeto`.

### Reuso da Fábrica, sem segundo despachante

A fila identifica trabalho pelo número da issue: uma issue com duas etiquetas entra uma vez, e issue ativa ou com PR não entra de novo (`scripts/fabrica/fila.py:116-130`, A15). Duas issues com o mesmo corpo entram as duas, então a deduplicação precisa acontecer antes da issue. A intenção guarda só o número da issue; `admitir` e `promover` continuam decidindo a vez. O registro não guarda posição, vaga nem cópia da fila. Se o feed (#930) existir, deve ler o registro, sem escrever nele nem despachar.

### Piloto reversível mais simples

1. `chefes` continua desligado e a conversa geral segue como hoje.
2. O dono abre a entrada direta quando quiser, só para o home-repo, com `CREW_CHEFE=chief-fabrica`.
3. Nessa identidade o código já recusa abrir worker, dar ordem, juntar PR e registrar pergunta ao dono (A1). Falta liberar uma ação: propor ou alterar uma intenção.
4. O geral lê o registro compacto, despacha uma issue e dá um recibo.
5. Para voltar: fechar a entrada, reverter a PR e arquivar `intencoes.jsonl`. Nenhum dado existente é migrado.

O guia da frente diz que ela não fala com o dono (`docs/chefes/guia.md:3`); o texto da entrada direta precisa abrir essa exceção.

Se o dono aprovar, o desenho técnico cabe em `scripts/crew_intencoes.py`, com estado em `state/crew/_chief/intencoes.jsonl`. Módulo novo porque `scripts/crew_chefes.py` tem 19.201 bytes e o teto é 20 mil. Campos: id, versão, projeto, frente, repo, escopo, texto, falas de origem, entregas, recursos, número da issue e recibo. A entrada direta só propõe e altera no próprio projeto; o geral despacha, une, decide conflito e registra exceção ou autorização. As provas P, N e C servem de testes.

**A conversa única continua melhor** para pedido curto, prioridade entre projetos, recurso compartilhado, gasto, publicação e assunto que cruza projetos, e também se as entradas diretas quase não forem usadas.

### Defeito técnico à parte

Em `repassar`, `recusar_repetido` roda antes da trava. Chamá-lo dentro dela resolve a corrida com o mesmo id, sem depender da resposta do dono.

### Fontes

- https://github.com/itsfromvinicius/home-repo/blob/55cf9cba72efad67c828107f4184cff18701345e/scripts/crew_chefes.py#L11-L46
- https://github.com/itsfromvinicius/home-repo/blob/55cf9cba72efad67c828107f4184cff18701345e/scripts/crew_chefes.py#L235-L334
- https://github.com/itsfromvinicius/home-repo/blob/55cf9cba72efad67c828107f4184cff18701345e/scripts/crew_chefes_portao.py#L13-L160
- https://github.com/itsfromvinicius/home-repo/blob/55cf9cba72efad67c828107f4184cff18701345e/scripts/crew_chefes_sono.py#L57-L132
- https://github.com/itsfromvinicius/home-repo/blob/55cf9cba72efad67c828107f4184cff18701345e/scripts/crew_entregas.py#L98-L121
- https://github.com/itsfromvinicius/home-repo/blob/55cf9cba72efad67c828107f4184cff18701345e/scripts/crew_mesa.py#L182-L188
- https://github.com/itsfromvinicius/home-repo/blob/55cf9cba72efad67c828107f4184cff18701345e/scripts/fabrica/fila.py#L116-L184
- https://github.com/itsfromvinicius/home-repo/blob/55cf9cba72efad67c828107f4184cff18701345e/docs/chefes/README.md#L77-L84
- https://github.com/itsfromvinicius/home-repo/blob/55cf9cba72efad67c828107f4184cff18701345e/docs/chefes/guia.md#L1-L3
- https://github.com/itsfromvinicius/home-repo/blob/55cf9cba72efad67c828107f4184cff18701345e/docs/chefes/superior.md
- https://github.com/itsfromvinicius/home-repo/blob/55cf9cba72efad67c828107f4184cff18701345e/GLOSSARY.md
- https://github.com/itsfromvinicius/home-repo/blob/55cf9cba72efad67c828107f4184cff18701345e/scripts/test_crew_chefes.py
- https://github.com/itsfromvinicius/home-repo/blob/55cf9cba72efad67c828107f4184cff18701345e/scripts/test_crew_entregas.py
- https://github.com/itsfromvinicius/home-repo/issues/939 (lida na cópia fornecida, com os dois comentários)

## Limites

- O modelo prova as regras do registro, não que um Chief julgue bem o sentido.
- `CREW_CHEFE` identifica, mas não é segurança: quem controla o terminal pode retirá-la.
- O isolamento do modelo é um filtro de leitura. Isolamento real exige pastas ou usuários separados; até lá, nada privado entra no registro.
- No modelo, o "sim do dono" é só um texto. O código real precisa conferir a origem da fala.
- Mudar a intenção recusa o recibo velho, mas não para um agente que já está trabalhando.
- Não foi testada uma queda entre abrir a issue e gravar o número. A implementação deve pôr o id da intenção na issue e procurá-lo antes de abrir outra.
- A corrida do repasse usou oito processos largando juntos. Com um só superior, o risco no uso normal é menor.

**Não medido, e como um piloto mediria**

| Medida | Como |
|---|---|
| Tempo e atenção do dono | Falas por resultado, correções e minutos entre a fala e o recibo |
| Custo real de repasse | Tokens por conversa e mensagens entre chiefs por resultado |
| Duplicações reais | Intenções unidas depois, sobre o total |
| Erros de juízo | Revisar à mão cada "é a mesma" e "é nova" |
| Contexto real | Tokens na abertura e na retomada |
| Trabalho liberado | Issues prontas e tempo até entrar na fila |

**Não rodado nem verificado**

- Nenhum Chief, agente, painel ou conversa real, nem a página do dono, que fica fora deste repo.
- GitHub e o fluxo completo da Fábrica. `admitir` e `promover` foram só lidos.
- O conteúdo de #930, #931, #932 e #1014. Não foi achado código do feed da #930, e a branch citada da #932 não está neste clone.
- Se uma Decisão desfeita manda o worker parar, como disse o comentário anterior.
- Se um agente em execução percebe mudança no texto da issue.
- Suíte completa, freios e testes de mutação: nada mudou no repo.

O campo html não se aplica: a etapa é uma comparação, não um protótipo.
