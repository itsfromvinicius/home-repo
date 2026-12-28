const assert = require("node:assert/strict");
const { test } = require("node:test");

class Elemento {
  filhos = [];
  append(filho) {
    this.filhos.push(filho);
  }
  replaceChildren() {
    this.filhos = [];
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
  return { abrir, leitura, fechar };
}

function respostas(dados) {
  const pedidos = [];
  globalThis.fetch = async (url, opcoes) => {
    assert.equal(url, "ideias");
    assert.equal(opcoes.method, "POST");
    assert.equal(opcoes.cache, "no-store");
    assert.equal(opcoes.headers["X-Na-Mao"], "1");
    pedidos.push(JSON.parse(opcoes.body));
    return { ok: true, json: async () => dados.shift() };
  };
  return pedidos;
}

function lista(...ideias) {
  return { ideias, total: ideias.length, anterior: null };
}

function primeiro(leitura) {
  return leitura.filhos[1].filhos[0].filhos[0];
}

test("a caixa acrescenta no topo ao consultar e fecha sem deixar texto na tela", async (t) => {
  const { abrir, leitura, fechar } = pagina();
  const relogios = [];
  t.mock.method(globalThis, "setTimeout", (callback) => relogios.push(callback));
  const antiga = { id: "a", titulo: "Antiga", vencida: true };
  const nova = { id: "b", titulo: "Do dono", dono: true, tem_rascunho: true };
  const pedidos = respostas([lista(antiga), lista(nova, antiga), { texto: "Literal <b>", rascunho: ["Parte 1"] }]);
  await import("./outras.mjs");
  await abrir.onclick();
  assert.equal(primeiro(leitura).texto, "Antiga · Notícia antiga");
  await relogios.shift()();
  assert.equal(primeiro(leitura).texto, "Do dono · Sua ideia · Com rascunho");
  await primeiro(leitura).onclick();
  assert.deepEqual(
    leitura.filhos.map((v) => v.texto),
    ["Voltar à lista", "Ideia", "Literal <b>", "Rascunho", "Parte 1", "Aprovar ideia", "Recusar ideia"],
  );
  fechar.onclick();
  await relogios.shift()();
  assert.deepEqual(leitura.filhos, []);
  assert.deepEqual(pedidos, [
    { acao: "listar", inicio: 0 },
    { acao: "listar", inicio: 0 },
    { acao: "abrir", id: "b" },
  ]);
});
