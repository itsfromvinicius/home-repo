import shutil
import subprocess
import unittest
from pathlib import Path


AMBIENTE = """
import assert from 'node:assert/strict';
import {setImmediate as terminou} from 'node:timers/promises';
const [escrita, post] = process.argv.slice(1);
let clicar, dados, nos;
const consultas=[];
globalThis.document = {
  addEventListener(tipo,fn){if(tipo==='click') clicar=fn},
  body:{append(){}},
  createElement(tipo){
    assert.equal(tipo,'dialog');
    nos={};
    const campo={querySelector:s=>nos[s]??=({})};
    nos.fieldset=campo;
    return {showModal(){this.open=true},querySelector:campo.querySelector};
  }
};
globalThis.fetch=async (url,op)=>{
  consultas.push([url,JSON.parse(op.body)]);
  return Response.json(dados);
};
const {S}=await import('./nucleo.mjs');
const {xPost}=await import(post);
await import(escrita);
const p={id:'a',versao:12,partes:[{texto:'Farol'}]};
S.dados={posts:[p]};
assert.match(xPost(p),/>Ver a escrita<\\/button>/);
p.anterior={versao:11};
assert.match(xPost(p),/>Ver o que mudou<\\/button>/);
const botao={dataset:{escrita:'a',versao:'12'},closest:()=>null};
const abrir=async (campos={})=>{
  dados={atual:{versao:'12',rotulo:'Versão 12',leitura:'Luz <nova>',pecas:[],vencidas:[]},
    pedidos:[],outras:[],historico:{escolhas:[],anos:[]},acoes:{},...campos};
  clicar({target:{closest:()=>botao}});
  await terminou();
  assert.equal(nos['[role=status]'].textContent,'');
  assert.equal(nos['.notas-escrita'].open,false);
  return nos.fieldset;
};
const resumo=()=>nos['.resumo-escrita'].innerHTML;
"""


@unittest.skipUnless(shutil.which("node"), "precisa do node")
class AntesDepois(unittest.TestCase):
    def test_decisoes_do_modal_com_o_modulo_servido(self):
        pasta = Path(__file__).with_name("telas")
        escrita = pasta / "escrita.mjs"
        post = pasta / "post.mjs"
        programa = (
            AMBIENTE
            + """
        const unico=await abrir();
        assert.equal(nos.h2.textContent,'Texto atual');
        assert.doesNotMatch(unico.innerHTML,/Comparar com|Escolhas e resultados|data-origem|Pedido atendido/);
        assert.match(resumo(),/Luz &lt;nova>/);
        assert.doesNotMatch(resumo(),/Anterior|<ins>|<del>/);
        const opcao=(versao,rotulo,sai)=>({versao,rotulo,pecas:[],
          diferencas:[['Luz ','Luz '],[sai,'<nova>'],['',' ']]});
        const outras=[opcao('11','FarolOnze','fraca'),opcao('7','FarolSete','forte'),opcao('opcao-3','FarolAzul','azul')];
        const corpo=await abrir({outras,origem_pedido:7,pedidos:['Troque <img>', 'Ilumine']});
        assert.match(corpo.innerHTML,/último pedido · versão 7/);
        assert.match(corpo.innerHTML,/Troque &lt;img>.*Ilumine/);
        assert.match(corpo.innerHTML,/Versões anteriores.*FarolOnze.*FarolSete.*Alternativas.*FarolAzul/);
        assert.equal(nos.h2.textContent,'O que mudou no texto');
        assert.match(resumo(),/Anterior · FarolOnze/);
        assert.match(resumo(),/Luz <del>fraca<\\/del>/);
        assert.match(resumo(),/Atual · Versão 12/);
        assert.match(resumo(),/Luz <ins>&lt;nova><\\/ins> /);
        assert.doesNotMatch(resumo(),/<nova>|<ins> |<del><|<del>Luz/);
        const ir=nos['[data-origem]'];
        assert.equal(ir.hidden,false);
        assert.equal(ir.textContent,'Comparar com a versão 7');
        ir.onclick();
        assert.equal(nos['[name=versao]'].value,'1');
        assert.match(resumo(),/FarolSete.*<del>forte/);
        assert.doesNotMatch(resumo(),/Anterior|fraca/);
        assert.equal(ir.textContent,'Voltar à anterior');
        ir.onclick();
        assert.equal(nos['[name=versao]'].value,'0');
        assert.match(resumo(),/Anterior · FarolOnze/);
        corpo.onchange({target:{name:'versao',value:'2'}});
        assert.equal(nos.h2.textContent,'Alternativas');
        assert.match(resumo(),/FarolAzul.*<del>azul/);
        assert.doesNotMatch(resumo(),/Anterior/);
        assert.equal(consultas.length,2);
        await abrir({outras,origem_pedido:11,pedidos:['Escureça']});
        assert.equal(nos['[data-origem]'].hidden,true);
        await abrir({outras:[opcao('reply','Antes de editar','verde')]});
        assert.equal(nos.h2.textContent,'O que mudou no texto');
        assert.match(resumo(),/Antes de editar/);
        assert.deepEqual(consultas,Array(4).fill(['escrita',{id:'a',versao:12}]));
        """
        )
        subprocess.run(
            ["node", "--input-type=module", "-e", programa, escrita, post], cwd=pasta, check=True, timeout=10
        )
