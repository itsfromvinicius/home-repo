import hashlib
import json
import os
import re
import subprocess
import threading
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from scripts.posts_x import app, casca, fila, mao, outras
from scripts.posts_x.test_caminhos_e_checks import DoApp

DOM = """
import assert from "node:assert/strict";
import fs from "node:fs";
const dados=JSON.parse(fs.readFileSync(0));
class Elemento {
  itens=[];
  classList={remove(){}};
  append(e){this.itens.push(e)}
  set textContent(t){this.itens=[];this.texto=t}
  replaceChildren(){this.itens=[];this.texto=""}
  showModal(){this.open=true}
  close(){this.open=false;this.onclose()}
}
const abrir=new Elemento(),modal=new Elemento(),fechar=new Elemento(),alvo=new Elemento();
modal.querySelector=q=>({div:alvo,button:fechar})[q];
const eventos={};
globalThis.addEventListener=(k,f)=>{eventos[k]=f};
globalThis.document={
  querySelector:q=>({"#outras":abrir,"#ideias":modal})[q],
  createElement:tag=>{
    assert.ok(["article","h3","div","p","strong"].includes(tag));
    return new Elemento();
  },
  addEventListener:globalThis.addEventListener
};
let chamadas=0;
let terminar;
globalThis.fetch=async (url,opcoes)=>{
  assert.equal(url,"ideias");
  assert.deepEqual(opcoes,{method:"POST",cache:"no-store",headers:{"X-Na-Mao":"1"}});
  chamadas++;
  if(chamadas===2) return {status:404};
  if(chamadas===3) return new Promise(r=>{terminar=r});
  return {status:200,json:async()=>dados};
};
await import("./outras.mjs");
assert.equal(chamadas,0);
await abrir.onclick();
assert.ok(modal.open);
assert.equal(alvo.itens.length,5);
for(const [i,parte] of dados.partes.entries()){
 const [titulo,en,pt]=alvo.itens[i].itens;
 assert.equal(titulo.texto,"Parte "+(i+1)+" de 5");
 assert.equal(en.lang,"en");assert.equal(pt.lang,"pt-BR");
 assert.deepEqual(en.itens.map(t=>t.texto),parte.blocos);
 assert.deepEqual(pt.itens.slice(1).map(t=>t.texto),parte.pt);
}
fechar.onclick();
assert.ok(!modal.open && !alvo.itens.length);
await abrir.onclick();
assert.ok(!alvo.itens.length && alvo.texto.includes("disponível"));
fechar.onclick();
const pendente=abrir.onclick();
document.hidden=true;eventos.visibilitychange();
terminar({status:200,json:async()=>dados});await pendente;
assert.ok(!modal.open && !alvo.itens.length);
document.hidden=false;
await abrir.onclick();
eventos.pagehide();
assert.ok(!modal.open && !alvo.itens.length);
assert.equal(chamadas,4);
"""


def parte(n):
    return {"blocos": [f"Example {n} <b> &", f"Final {n}"], "pt": [f"Exemplo {n}", f"Fim {n}"]}


class Outras(DoApp):
    def setUp(self):
        super().setUp()
        self.telas = Path(app.__file__).with_name("telas")
        self.base = self.pasta.resolve()
        self.arquivo = self.base / "exemplos/r1/formatos37/fio.json"
        self.arquivo.parent.mkdir(parents=True)
        self.autorizacao = self.base / outras.AUTORIZACAO
        self.fio = {"partes": [parte(n) for n in range(5)]}
        self.selo = self.preparar(self.fio)

    def preparar(self, objeto):
        bruto = json.dumps(objeto).encode()
        self.arquivo.write_bytes(bruto)
        selo = hashlib.sha256(bruto).hexdigest()
        self.licenca = {
            "arquivo": self.arquivo.relative_to(self.base).as_posix(),
            "sha256": selo,
            "finalidade": "avaliar",
        }
        self.autorizacao.write_text(json.dumps(self.licenca))
        return selo

    def arquivos(self):
        return {f: f.read_bytes() for f in self.base.rglob("*") if f.is_file()}

    def test_regras_seguidas_nao_repetem_seletor(self):
        css = (self.telas / "outras.css").read_text(encoding="utf-8")
        regras = [{s.strip() for s in lista.split(",")} for lista in re.findall(r"([^{}]+)\{[^{}]*\}", css)]
        for antes, depois in zip(regras, regras[1:]):
            self.assertEqual(set(), antes & depois)

    def test_html_antigo_sem_botao_ou_dialogo_nao_instala_acoes(self):
        anterior = """
        import assert from "node:assert/strict";
        for (const [i,ids] of [["#ideias"],["#outras"],[]].entries()) {
          const modal = {querySelector:()=>({})}, botao = {};
          globalThis.document = {querySelector:q=>ids.includes(q)?(q==="#ideias"?modal:botao):null};
          await import("./outras.mjs?caso="+i);
          assert.equal(botao.onclick,undefined);
          assert.equal(modal.onclose,undefined);
        }
        """
        subprocess.run(["node", "--input-type=module", "-e", anterior], cwd=self.telas, check=True)

    def test_leitura_integral_e_descarta_ao_fechar(self):
        antes = self.arquivos()
        dados = outras._fio(self.base, self.selo)
        self.assertEqual(dados, self.fio)
        self.assertEqual(antes, self.arquivos())
        subprocess.run(
            ["node", "--input-type=module", "-e", DOM], input=json.dumps(dados), text=True, cwd=self.telas, check=True
        )
        sw = casca.ler(self.base, self.telas / "sw.js").decode()
        self.assertIn('"outras.mjs"', sw)
        self.assertIn('"outras.css"', sw)
        self.assertNotIn("Example 0", sw)
        self.assertNotIn(self.selo, sw)

    def test_qualquer_mudanca_revogacao_ou_desvio_nega(self):
        for mudanca in (
            {"finalidade": "enviar"},
            {"sha256": "0" * 64},
            {"arquivo": "../fio.json"},
            {"nota": "reservada"},
        ):
            self.autorizacao.write_text(json.dumps(self.licenca | mudanca))
            with self.assertRaises(ValueError):
                outras._fio(self.base, self.selo)
        self.autorizacao.write_text(json.dumps(self.licenca))
        self.arquivo.write_bytes(self.arquivo.read_bytes() + b" ")
        with self.assertRaises(ValueError):
            outras._fio(self.base, self.selo)
        self.preparar({"partes": list(reversed(self.fio["partes"]))})
        with self.assertRaises(ValueError):
            outras._fio(self.base, self.selo)
        self.autorizacao.unlink()
        with self.assertRaises(OSError):
            outras._fio(self.base, self.selo)

    def test_estrutura_e_campos_estritamente_de_leitura(self):
        for alterado in (
            self.fio | {"origem": "outra"},
            {"partes": [parte(0)] * 4},
            {"partes": [parte(0) | {"pt": ["x"]}] * 5},
            {"partes": [parte(0) | {"nota": "outra"}] * 5},
        ):
            selo = self.preparar(alterado)
            with self.assertRaises(ValueError):
                outras._fio(self.base, selo)

    def test_nao_segue_atalho_para_o_conteudo(self):
        outro = self.arquivo.rename(self.arquivo.with_name("outro.json"))
        self.arquivo.symlink_to(outro)
        with self.assertRaises(ValueError):
            outras._fio(self.base, self.selo)

    def negar(self, pasta):
        with app.servidor(pasta, 0, self.telas, None) as srv:
            threading.Thread(target=srv.serve_forever, args=(0.01,), daemon=True).start()
            try:
                url = f"http://127.0.0.1:{srv.server_port}/app/ideias"
                pedido = urllib.request.Request(url, method="POST", headers={mao.CABECALHO: "1"})
                abrir = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
                with self.assertRaises(urllib.error.HTTPError) as erro:
                    abrir(pedido, timeout=4)
                self.assertEqual(erro.exception.code, 403)
                self.assertEqual(erro.exception.headers["Cache-Control"], "no-store")
            finally:
                srv.shutdown()

    def test_sem_dono_ou_em_copia_nem_abre_a_fonte(self):
        irma = self.pasta.with_name("copia")
        irma.mkdir()
        alias = self.pasta.with_name("atalho")
        alias.symlink_to(self.pasta, target_is_directory=True)
        antes = self.arquivos()
        with mock.patch.object(fila, "PASTA", self.pasta), mock.patch.dict(os.environ, {outras.DIGESTO: self.selo}):
            with mock.patch.object(outras, "_fio") as ler:
                for pasta in (self.pasta, irma, alias):
                    self.negar(pasta)
                ler.assert_not_called()
        self.assertEqual(antes, self.arquivos())
        self.assertEqual(self.x.no_ar, [])
