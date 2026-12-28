const assert = require("node:assert/strict");
const { test } = require("node:test");

class Elemento {
  filhos = [];
  classList = { add() {}, remove() {} };
  append(filho) {
    this.filhos.push(filho);
  }
  replaceChildren(...filhos) {
    this.filhos = filhos;
    this.texto = "";
  }
  set textContent(texto) {
    this.replaceChildren();
    this.texto = texto;
  }
  showModal() {
    this.open = true;
  }
  close() {
    this.open = false;
    this.onclose();
  }
  contains() {
    return false;
  }
  setAttribute() {}
}

function pagina() {
  const abrir = new Elemento();
  const modal = new Elemento();
  const leitura = new Elemento();
  const fechar = new Elemento();
  const fio = new Elemento();
  modal.querySelector = (q) => ({ div: leitura, button: fechar })[q];
  globalThis.document = {
    querySelector: (q) => ({ "#outras": abrir, "#ideias": modal, "#fio-para-avaliar": fio })[q],
    createElement: () => new Elemento(),
    addEventListener() {},
  };
  globalThis.addEventListener = () => {};
  return { abrir, leitura, fechar, fio };
}

const linha = (id) => ({ id, texto: `Texto de ${id}`, assunto: "Cometas" });
const hoje = { total: 2, pendentes: [linha("A"), linha("B")], publicadas: [], voltas: [] };
const resposta = (dados, status = 200) => ({ status, json: async () => dados });

function achar(no, rotulo) {
  if (no.texto === rotulo) return no;
  return no.filhos.map((filho) => achar(filho, rotulo)).find(Boolean);
}

test("só confirma e avança depois do 200; toque repetido não envia outro pedido", async (t) => {
  const { abrir, leitura } = pagina();
  t.mock.method(globalThis.crypto, "randomUUID", () => "para-o-teste");
  let resolver;
  let gravacoes = 0;
  globalThis.fetch = async (url, opcoes) => {
    assert.equal(url, "ideias");
    assert.equal(opcoes.headers["X-Na-Mao"], "1");
    if (JSON.parse(opcoes.body).acao === "hoje") return resposta(hoje);
    gravacoes++;
    return new Promise((ok) => {
      resolver = ok;
    });
  };
  await import("./outras.mjs");
  await abrir.onclick();
  const grava = achar(leitura, "Aprovar").onclick();
  await achar(leitura, "Aprovar").onclick();
  assert.equal(gravacoes, 1);
  assert.ok(achar(leitura, "Salvando…"));
  assert.ok(achar(leitura, "Texto de A"));
  assert.ok(!achar(leitura, "Aprovada · salvo."));
  resolver(resposta({ estado: "aprovada" }));
  await grava;
  assert.ok(achar(leitura, "Aprovada · salvo."));
  assert.ok(achar(leitura, "Texto de B"));
  assert.ok(!achar(leitura, "Texto de A"));
});

test("o fio volta ao mesmo conjunto sem consultar novamente", async () => {
  const { abrir, leitura } = pagina();
  const pedidos = [];
  globalThis.fetch = async (_url, opcoes) => {
    const acao = opcoes.body ? JSON.parse(opcoes.body).acao : "fio";
    pedidos.push(acao);
    return resposta(acao === "hoje" ? { ...hoje, pendentes: [linha("B")] } : { partes: [] });
  };
  await import("./outras.mjs?caso=fio");
  await abrir.onclick();
  achar(leitura, "Já viraram post").onclick();
  await achar(leitura, "Fio · só para avaliar").onclick();
  achar(leitura, "Voltar à lista").onclick();
  achar(leitura, "Hoje").onclick();
  assert.ok(achar(leitura, "Texto de B"));
  assert.ok(!achar(leitura, "Texto de A"));
  assert.deepEqual(pedidos, ["hoje", "fio"]);
});
