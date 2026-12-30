import json
import subprocess
import threading
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from scripts.posts_x import app, mao, responder, revisar, sem_alvo
from scripts.posts_x.test_responder import ComRascunhos

CARTOES = """
import assert from "node:assert/strict";
import fs from "node:fs";
const [vazio, misto, resolvido] = JSON.parse(fs.readFileSync(0));
let dados = vazio;
const app = {innerHTML:"", insertAdjacentHTML(pos, html) { this.innerHTML += html; }};
const contador = {};
const eventos = {};
const elementos = {"#app":app, ".abas b":contador, "#aviso":{}};
globalThis.document = {
  querySelector(q) {
    if(q === "#sem-alvo" && app.innerHTML.includes('id="sem-alvo"'))
      return {remove:()=>{app.innerHTML=app.innerHTML.split('<section id="sem-alvo"')[0]}};
    return elementos[q];
  },
  addEventListener(tipo,fn){ eventos[tipo]=fn; }
};
globalThis.setInterval = () => {};
globalThis.fetch = async (url,opcoes)=>{
  assert.equal(url,"responder.json");
  assert.equal(opcoes.cache,"no-store");
  return {ok:true,json:async()=>dados};
};
await import("./responder.mjs");
assert.equal(contador.textContent,"");
assert.doesNotMatch(app.innerHTML,/Nada para|Postei|href=|<button|<textarea|data-id=|data-a=|<script/);
assert.match(app.innerHTML,/Aguardando identificar o comentário/);
assert.equal((app.innerHTML.match(/Captura incompleta/g)||[]).length,1);
const caixas=app.innerHTML.split('class="sem-alvo"').slice(1);
assert.equal(caixas.length,5);
for(const [i,p] of vazio.pendentes.entries()){
  const caixa=caixas[i];
  assert.ok(caixa.includes('data-pedido="'+p.pedido+'"') && caixa.includes('data-versao="1"'));
  assert.ok(caixa.includes(p.tipo==="reply"?"Reply":"Quote"));
  assert.equal(caixa.includes("Captura incompleta"),p.truncado);
  assert.ok(caixa.includes("&lt;script>") && caixa.includes("Fim "+i));
}
async function reabrir(d){
  document.hidden=true; eventos.visibilitychange();
  assert.ok(!app.innerHTML.includes("data-pedido"));
  dados=d; document.hidden=false; eventos.visibilitychange();
  await new Promise(r=>setImmediate(r));
}
await reabrir(vazio);
assert.equal((app.innerHTML.match(/data-pedido=/g)||[]).length,5);
await reabrir(misto);
assert.equal(contador.textContent,1);
assert.equal((app.innerHTML.split("Fim 0</textarea>").slice(1)||[]).length,1);
assert.ok(!app.innerHTML.includes('data-pedido="local-0"'));
assert.equal((app.innerHTML.match(/data-pedido=/g)||[]).length,4);
const texto={tagName:"TEXTAREA", value:"Edição local"};
document.activeElement=texto;
const atual=app.innerHTML.split('<section id="sem-alvo"')[0];
await reabrir(resolvido);
assert.equal(app.innerHTML,atual);
assert.equal(document.activeElement.value,"Edição local");
document.activeElement=null;
await reabrir(resolvido);
assert.equal(contador.textContent,1);
assert.ok(!app.innerHTML.includes("data-pedido"));
"""


def exemplo(n):
    return {
        "pedido": f"local-{n}",
        "tipo": "quote" if n == 4 else "reply",
        "versao": 1,
        "estado": "pendente",
        "revisado": True,
        "truncado": n == 3,
        "texto": f"Início <script> & texto\nFim {n}",
    }


class SemAlvo(ComRascunhos):
    def setUp(self):
        super().setUp()
        self.telas = Path(app.__file__).with_name("telas")
        self.arquivo = self.pasta.parent / responder.PASTA / sem_alvo.ARQUIVO
        self.arquivo.parent.mkdir(exist_ok=True)
        self.cinco = [exemplo(i) for i in range(5)]

    def gravar(self, itens):
        self.arquivo.write_text(json.dumps({"pendentes": itens}), encoding="utf-8")

    def arquivos(self):
        return {f: f.read_bytes() for f in self.pasta.parent.rglob("*") if f.is_file()}

    def iniciar(self):
        self.servidor = app.servidor(self.pasta, 0, self.telas, None)
        threading.Thread(target=self.servidor.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(self.servidor.server_close)
        self.addCleanup(self.servidor.shutdown)
        self.base = f"http://127.0.0.1:{self.servidor.server_port}/app/"
        self.abrir = urllib.request.build_opener(urllib.request.ProxyHandler({})).open

    def get(self):
        antes = self.arquivos()
        with self.abrir(self.base + "responder.json", timeout=4) as resposta:
            self.assertEqual(resposta.headers["Cache-Control"], "no-store")
            dados = json.load(resposta)
        self.assertEqual(antes, self.arquivos())
        return dados

    def test_cinco_sem_alvo_e_transicao_sem_duplicar(self):
        self.iniciar()
        self.assertNotIn("pendentes", self.get())
        self.gravar(self.cinco)
        vazio = self.get()
        self.assertEqual(vazio["itens"], [])
        self.assertEqual(vazio["aviso"], None)
        self.assertEqual(
            vazio["pendentes"], [{k: v for k, v in i.items() if k not in ("estado", "revisado")} for i in self.cinco]
        )
        self.assertEqual(responder.resumo(self.pasta)["responder"], 0)
        self.gravar(self.cinco[1:])
        self.escrever(self.item("123", 1, reply=self.cinco[0]["texto"], quote=""))
        misto = self.get()
        self.assertEqual([i["id"] for i in misto["itens"]], ["123"])
        self.arquivo.unlink()
        resolvido = self.get()
        subprocess.run(
            ["node", "--input-type=module", "-e", CARTOES],
            cwd=self.telas,
            input=json.dumps([vazio, misto, resolvido]),
            text=True,
            check=True,
        )

    def test_fechamento_no_meio_da_leitura(self):
        self.iniciar()
        self.gravar(self.cinco)

        def confirmar(pasta):
            self.gravar(self.cinco[1:])
            return {"itens": [{"id": "123"}]}

        with mock.patch.object(responder, "dados", confirmar):
            with self.abrir(self.base + "responder.json", timeout=4) as resposta:
                self.assertEqual(len(json.load(resposta)["pendentes"]), 4)

    def test_chave_local_nunca_e_alvo_nem_escreve_no_registro(self):
        self.iniciar()
        self.gravar(self.cinco)
        antes = self.arquivos()
        for acao in ("usei", "postei", "desfazer", "nao_serve", "nota", "recusada"):
            pedido = {"id": "local-0", "tipo": "reply", "o_que": acao, "texto": "Teste"}
            with self.assertRaises(revisar.Recusa):
                responder.registrar(self.pasta, pedido)
            req = urllib.request.Request(
                self.base + "responder", data=json.dumps(pedido).encode(), headers={mao.CABECALHO: "1"}
            )
            with (
                mock.patch.object(responder, "registrar") as registrar,
                self.assertRaises(urllib.error.HTTPError) as erro,
            ):
                self.abrir(req, timeout=4)
            self.assertEqual(erro.exception.code, 409)
            registrar.assert_not_called()
        self.assertEqual(antes, self.arquivos())
        self.assertEqual(self.x.no_ar, [])

    def test_dados_privados_omitidos_sem_acesso_do_dono(self):
        self.iniciar()
        self.servidor.real = True
        self.gravar(self.cinco)
        with mock.patch.object(sem_alvo, "ler") as ler:
            self.assertNotIn("pendentes", self.get())
            ler.assert_not_called()

    def conferir_origem(self, pasta, permitido, quantidade):
        with mock.patch.object(app.dono, "e_o_dono", return_value=permitido):
            with app.servidor(pasta, 0, self.telas, None) as servidor:
                pagina = app.Pedido.__new__(app.Pedido)
                pagina.server = servidor
                dados = pagina._lido("/app/responder.json")
                self.assertEqual(len(dados.get("pendentes", [])), quantidade)
                self.assertEqual(dados["itens"], [])

    def test_acesso_da_colecao_e_copia_independente(self):
        self.gravar(self.cinco)
        base = self.pasta.parent.parent
        outra = base / "outra" / "posts"
        outra.mkdir(parents=True)
        espelho = outra.parent / responder.PASTA
        espelho.symlink_to(self.arquivo.parent, target_is_directory=True)
        irma = self.pasta.with_name("teste")
        irma.mkdir()
        with mock.patch.object(app.fila, "PASTA", self.pasta):
            for pasta in (self.pasta, irma, outra):
                with mock.patch.object(sem_alvo, "ler") as ler:
                    self.conferir_origem(pasta, False, 0)
                    ler.assert_not_called()
                self.conferir_origem(pasta, True, 5)
            espelho.unlink()
            espelho.mkdir()
            copia = espelho / sem_alvo.ARQUIVO
            copia.hardlink_to(self.arquivo)
            self.conferir_origem(outra, False, 0)
            copia.unlink()
            copia.write_text(json.dumps({"pendentes": [exemplo(6)]}), encoding="utf-8")
            self.conferir_origem(outra, False, 1)
            with mock.patch.object(sem_alvo, "_compartilhada", side_effect=PermissionError):
                self.conferir_origem(outra, True, 0)

    def test_arquivo_trocado_antes_da_leitura(self):
        self.gravar(self.cinco)
        origem = self.arquivo.stat()
        self.arquivo.rename(self.arquivo.with_suffix(".anterior"))
        self.gravar(self.cinco)
        self.assertEqual(sem_alvo.ler(self.arquivo, origem), [])

    def test_versao_e_colisoes(self):
        a, b = self.cinco[:2]
        novo = a | {"versao": 2, "texto": "Versão atual"}
        self.gravar([novo, b, a, b])
        self.assertEqual([i["texto"] for i in sem_alvo.ler(self.arquivo)], [novo["texto"], b["texto"]])
        for campos in (
            {"estado": "retirado"},
            {"estado": "resolvido"},
            {"estado": "recusado"},
            {"revisado": False},
            {"versao": True},
            {"versao": 1},
            {"tipo": "quote"},
            {"tipo": "outro"},
            {"nota": "privada"},
            {"truncado": "não"},
            {"texto": "https://example.org"},
            {"texto": " "},
        ):
            self.gravar([a, novo | campos])
            self.assertEqual(sem_alvo.ler(self.arquivo), [], campos)

    def test_arquivo_invalido_ou_id_numerico(self):
        self.gravar([exemplo(0) | {"pedido": "123"}])
        self.assertEqual(sem_alvo.ler(self.arquivo), [])
        for ruim in ('{"pendentes":', '{"pendentes":[],"pendentes":[]}', "[{}]"):
            self.arquivo.write_text(ruim)
            self.assertEqual(sem_alvo.ler(self.arquivo), [])
