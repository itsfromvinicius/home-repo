import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.posts_x import casca

TELAS = Path(__file__).with_name("telas")


def rodar(programa, entrada=b""):
    subprocess.run(["node", "--input-type=module", "-e", programa], cwd=TELAS, input=entrada, check=True, timeout=10)


@unittest.skipUnless(shutil.which("node"), "precisa do node")
class NoAparelho(unittest.TestCase):
    def test_so_a_casca_da_versao_ativa_responde_pelas_duas_entradas(self):
        with tempfile.TemporaryDirectory() as pasta:
            worker = casca.ler(Path(pasta), TELAS / "sw.js")
        rodar(
            """
        import assert from 'node:assert/strict';
        import {readFileSync} from 'node:fs';
        import {createHash} from 'node:crypto';
        import vm from 'node:vm';
        const raiz = 'https://exemplo.invalid/app/', eventos = {}, consultas = [], apagados = [];
        let versao, instalado, ativo = false;
        const cache = {
          async addAll(pedidos) { instalado = pedidos },
          async match(chave, opcoes) {
            assert.equal(opcoes.ignoreSearch, true);
            consultas.push(typeof chave === 'string' ? chave : chave.url);
            return consultas.at(-1) === raiz + 'base.css' ? undefined : 'antiga';
          }
        };
        const caches = {
          async open(nome) { versao ??= nome; assert.equal(nome, versao); return cache },
          async keys() { return [versao, 'casca', 'casca-antiga', 'imagens', 'cascata', 'outra'] },
          async delete(nome) { apagados.push(nome) }
        };
        const seletor = process.env.__STRYKER_ACTIVE_MUTANT__;
        const inicio = seletor ? 'globalThis.__stryker__={activeMutant:' + JSON.stringify(seletor) + '};' : '';
        vm.runInNewContext(inicio + readFileSync(0,'utf8'), {
          caches, registration:{scope:raiz}, clients:{claim(){ativo=true}}, URL,
          Request: class extends Request {constructor(nome,opts){super(new URL(nome,raiz),opts)}},
          fetch: pedido => pedido.url, addEventListener: (nome,fn)=>eventos[nome]=fn
        });
        async function ciclo(nome){let fim;eventos[nome]({waitUntil:p=>fim=p});assert.ok(fim);await fim}
        await ciclo('install');
        assert.match(versao, /^casca-[a-f0-9]{64}$/);
        const urls = instalado.map(p=>p.url);
        for(const nome of ['', 'app.mjs', 'escrita.mjs', 'escrita.css']) assert.ok(urls.includes(raiz+nome));
        for(const p of instalado){
          assert.equal(p.cache,'no-store');
          const arquivo = p.url.slice(raiz.length) || 'index.html';
          assert.equal(p.integrity,'sha256-'+createHash('sha256').update(readFileSync(arquivo)).digest('base64'));
        }
        await ciclo('activate');
        assert.equal(ativo,true);
        assert.deepEqual(apagados.sort(),['casca','casca-antiga']);
        const ler = (url,method='GET')=>{
          let resultado;
          eventos.fetch({request:new Request(url,{method}),respondWith:p=>resultado=p});
          return resultado;
        };
        for(const nome of ['dados.json','responder.json','escrita','index.html.bak','responder/img/x','__proto__']) {
          assert.equal(ler(raiz+nome+'?so=a'),undefined);
          assert.ok(!urls.includes(raiz+nome));
        }
        for(const fim of ['','?s=a','#t=0.001','?s=a#t=0.001']) assert.equal(ler(raiz+'img/x.mp4'+fim),undefined);
        assert.equal(ler(raiz,'POST'),undefined);
        assert.equal(ler(raiz+'escrita','POST'),undefined);
        assert.equal(ler(raiz+'../index.html'),undefined);
        assert.equal(await ler(raiz+'?so=a'),'antiga');
        assert.equal(await ler(raiz+'index.html?so=a'),'antiga');
        assert.equal(await ler(raiz+'app.mjs'),'antiga');
        assert.equal(await ler(raiz+'base.css'),raiz+'base.css');
        assert.deepEqual(consultas.map(s=>s.split('?')[0]),[raiz,raiz,raiz+'app.mjs',raiz+'base.css']);
        """,
            worker,
        )

    def test_desfazer_agendamento_incerto_nao_repete_envio_nem_perde_notas_vizinhas(self):
        rodar("""
        import assert from "node:assert/strict";
        const loja = new Map(),
          requests = [];
        globalThis.localStorage = { getItem: (k) => loja.get(k), setItem: (k, v) => loja.set(k, v) };
        Object.defineProperty(navigator, "onLine", { value: true });
        const { lembrar, lembrado } = await import("./nucleo.mjs");
        const { pedir, desistir, fila, sincronizar, SEM_RESPOSTA } = await import("./envio.mjs");
        const dados = { posts: ["a", "b"].map((id) => ({ id, titulo: id, partes: [], comentarios: [] })) };
        lembrar("copia", { dados });
        let resposta = "queda";
        globalThis.fetch = async (url, op) => {
          requests.push([url, JSON.parse(op.body ?? "null")]);
          if (resposta === "queda") throw Error("queda");
          return Response.json(url === "dados.json" ? dados : {});
        };
        assert.equal((await pedir("agora", { id: "a" })).erro, SEM_RESPOSTA);
        assert.deepEqual(fila(), []);
        assert.equal(requests.length, 1);
        const a = await pedir("agendar", { id: "a", dia: "2030-01-02", hora: "15:00", caminho: "api" });
        const id = requests.at(-1)[1].pedido;
        assert.ok(id);
        assert.equal(fila()[0].corpo.pedido, id);
        const nota = (id) => ({ id, notas: [{ uid: id, comentario: "Teste" }] });
        const b = await pedir("comentar", nota("a"));
        await pedir("comentar", nota("b"));
        assert.equal(desistir(b.n), "largou");
        assert.deepEqual(lembrado("notas").a, nota("a").notas);
        assert.deepEqual(
          fila().map((x) => x.acao),
          ["agendar", "comentar"],
        );
        assert.equal(desistir(a.n), "duvida");
        assert.deepEqual(fila()[0].corpo, { id: "a", anula: id });
        assert.deepEqual(fila()[1].corpo, nota("b"));
        resposta = "ok";
        await Promise.all([sincronizar(), sincronizar()]);
        assert.deepEqual(
          requests.map((x) => x[0]),
          ["agora", "agendar", "tirar", "comentar", "dados.json"],
        );
        assert.deepEqual(requests[3][1], nota("b"));
        assert.deepEqual(fila(), []);
        """)

    def test_cancelamento_durante_o_post_preserva_as_notas_e_termina_antes_do_get(self):
        rodar("""
        import assert from 'node:assert/strict';
        const loja = new Map(), pedidos = [], prazos = [];
        globalThis.localStorage = {getItem:k=>loja.get(k), setItem:(k,v)=>loja.set(k,v)};
        globalThis.document = {};
        Object.defineProperty(navigator,'onLine',{value:true});
        const {lembrar,lembrado}=await import('./nucleo.mjs');
        const dados={posts:['a','b'].map(id=>({id,partes:[],comentarios:[]}))};
        const agenda={id:'a',pedido:'p1',dia:'2030-02-02',hora:'14:00',caminho:'api'};
        const nota={id:'b',notas:[{uid:'n',comentario:'Azul'}]};
        const vizinha={b:[{uid:'v',comentario:'Verde'}]};
        lembrar('copia',{dados});
        lembrar('notas',vizinha);
        lembrar('fila',[{n:'1',acao:'agendar',corpo:agenda,nuncaFoi:true}]);
        const prazo=AbortSignal.timeout;
        AbortSignal.timeout=ms=>{prazos.push(ms);return prazo(ms)};
        let concluir;
        globalThis.fetch=async (url,op)=>{
          pedidos.push([op.method??'GET',url,JSON.parse(op.body??'null')]);
          if(url==='agendar')return new Promise(resolve=>{concluir=resolve});
          return Response.json(url==='dados.json'?{...dados,atualizada:true}:{});
        };
        const {pedir,desistir,fila,sincronizar}=await import('./envio.mjs');
        assert.deepEqual(pedidos,[]);
        const envio=sincronizar();
        assert.deepEqual(pedidos,[['POST','agendar',agenda]]);
        assert.equal((await pedir('comentar',nota)).guardado,true);
        assert.equal(desistir('1'),'duvida');
        assert.deepEqual(fila().map(x=>x.acao),['tirar','comentar']);
        concluir(Response.json({}));
        const resultado=await envio;
        assert.deepEqual(resultado.foram,['tirar','comentar']);
        assert.deepEqual(pedidos,[['POST','agendar',agenda],['POST','tirar',{id:'a',anula:'p1'}],
          ['POST','comentar',nota],['GET','dados.json',null]]);
        assert.deepEqual(prazos,[10000,10000,10000,5000]);
        assert.deepEqual(fila(),[]);
        assert.deepEqual(lembrado('notas'),vizinha);
        assert.deepEqual(lembrado('copia').dados,{...dados,atualizada:true});
        """)

    def test_erro_do_proxy_sem_json_repete_so_a_leitura_e_mantem_a_copia(self):
        rodar("""
        import assert from 'node:assert/strict';
        const loja=new Map(), prazos=[], pedidos=[];
        globalThis.localStorage={getItem:k=>loja.get(k),setItem:(k,v)=>loja.set(k,v)};
        Object.defineProperty(navigator,'onLine',{value:true});
        const {lembrar,lembrado}=await import('./nucleo.mjs');
        const {pedir,sincronizar,fila,SEM_RESPOSTA}=await import('./envio.mjs');
        const copia={dados:{posts:[]},em:123}, notas={a:[{uid:'x',comentario:'Luz'}]};
        lembrar('copia',copia);
        lembrar('notas',notas);
        const prazo=AbortSignal.timeout;
        AbortSignal.timeout=ms=>{prazos.push(ms);return prazo(ms)};
        globalThis.fetch=async (url,op)=>{
          pedidos.push([op.method??'GET',url,op.cache]);
          const r=new Response('<html>proxy</html>',{status:url==='agora'?503:502});
          r.json=()=>{pedidos.push('tentou interpretar HTML');throw Error('HTML')};
          return r;
        };
        assert.deepEqual(await pedir('agora',{id:'a'}),{erro:SEM_RESPOSTA,caiu:true});
        assert.deepEqual(fila(),[]);
        await sincronizar();
        assert.deepEqual(pedidos,[['POST','agora','no-store'],['GET','dados.json','no-store'],['GET','dados.json','no-store']]);
        assert.deepEqual(prazos,[120000,5000,10000]);
        assert.deepEqual(lembrado('copia'),copia);
        assert.deepEqual(lembrado('notas'),notas);
        """)

    def test_recusa_devolve_notas_e_queda_preserva_a_fila(self):
        modulo = TELAS / "envio.mjs"
        rodar(
            """
        import assert from 'node:assert/strict';
        const loja = new Map(), pedidos = [];
        globalThis.localStorage = {getItem:k=>loja.get(k),setItem:(k,v)=>loja.set(k,v)};
        Object.defineProperty(navigator,'onLine',{value:false, configurable:true});
        const {lembrar,lembrado,S}=await import('./nucleo.mjs');
        const {pedir,desistir,fila,sincronizar}=await import('./"""
            + modulo.name
            + """');
        const dados={posts:[{id:'p',partes:[],comentarios:[],titulo:'Farol'}]};
        const nota={uid:'um',comentario:'Mais luz'}, vizinha={uid:'dois',comentario:'Mais cor'};
        const corpo={id:'p',notas:[nota]};
        lembrar('copia',{dados});
        lembrar('notas',{p:[vizinha],q:[vizinha]});
        const a=await pedir('comentar',corpo);
        assert.equal(a.guardado,true);
        assert.deepEqual(fila(),[{n:a.n,acao:'comentar',corpo,nuncaFoi:true}]);
        assert.deepEqual(S.dados.posts[0].comentarios,[nota]);
        assert.equal(desistir(a.n),'largou');
        assert.deepEqual(fila(),[]);
        assert.deepEqual(lembrado('notas'),{p:[nota,vizinha],q:[vizinha]});
        lembrar('notas',{p:[vizinha],q:[vizinha]});
        const b=await pedir('comentar',corpo);
        Object.defineProperty(navigator,'onLine',{value:true});
        globalThis.fetch=async (url,op)=>{
          pedidos.push([url,op]);
          if(pedidos.length===1) throw Error('queda');
          if(url==='comentar') return Response.json({erro:'versão mudou'},{status:409});
          return Response.json(dados);
        };
        await sincronizar();
        assert.deepEqual(fila(),[{n:b.n,acao:'comentar',corpo}]);
        assert.equal(pedidos.length,1);
        assert.deepEqual(lembrado('notas').p,[vizinha]);
        const volta=await sincronizar();
        assert.deepEqual(pedidos.map(([u])=>u),['comentar','comentar','dados.json']);
        for(const [url,op] of pedidos){
          assert.equal(op.cache,'no-store');
          if(url==='comentar'){
            assert.equal(op.method,'POST');
            assert.equal(op.headers['X-Na-Mao'],'1');
            assert.equal(op.headers['Content-Type'],'application/json');
            assert.deepEqual(JSON.parse(op.body),corpo);
          }
        }
        assert.equal(volta.recusas.length,1);
        assert.match(volta.recusas[0],/mandar as notas de .*Farol.*versão mudou/);
        assert.deepEqual(volta.foram,[]);
        assert.deepEqual(fila(),[]);
        assert.deepEqual(lembrado('notas'),{p:[nota,vizinha],q:[vizinha]});
        """
        )
