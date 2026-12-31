const assert = require("node:assert/strict");
const { test } = require("node:test");

class Elemento {
  filhos = [];
  dataset = {};
  append(filho) {
    if (typeof filho !== "string") filho.parentElement = this;
    this.filhos.push(filho);
  }
  replaceChildren(...filhos) {
    this.filhos = filhos;
  }
  querySelector() {
    return null;
  }
  setAttribute(nome, valor) {
    this[nome] = valor;
  }
  after(aviso) {
    this.aviso = aviso;
  }
  remove() {
    this.removido = true;
  }
  scrollIntoView() {}
  click() {
    if (!this.disabled) return this.onclick();
  }
  achar(texto) {
    if (this.filhos.includes(texto)) return this;
    return this.filhos.map((filho) => filho.achar?.(texto)).find(Boolean);
  }
}

function cartao(id, n, selo) {
  return { id, titulo: id, versoes: [{ n, texto: `Texto ${id}` }], selo, comentarios: [] };
}

test("Usar este envia o cartão mostrado e volta a aceitar o toque depois da recusa", async (t) => {
  const tela = new Elemento();
  const elementos = { tela, avisos: new Elemento(), estado: new Elemento(), ok: new Elemento() };
  globalThis.document = {
    getElementById: (id) => elementos[id],
    createElement: () => new Elemento(),
    querySelectorAll: () => [],
  };
  globalThis.location = { hash: "#segundo" };
  globalThis.scrollTo = () => {};
  const eventos = {};
  globalThis.addEventListener = (nome, acao) => {
    eventos[nome] = acao;
  };
  t.mock.method(globalThis, "setInterval", () => {});
  t.mock.method(globalThis, "setTimeout", () => {});
  t.mock.method(Date, "now", () => 36);
  t.mock.method(Math, "random", () => 0.5);
  const posts = [cartao("primeiro", 1, "abc"), cartao("segundo", 7, "def")];
  const pedidos = [];
  globalThis.fetch = async (url, opcoes) => {
    if (url === "dados.json") return Response.json({ posts, pagina: "v1" });
    pedidos.push([url, opcoes.method, opcoes.headers, JSON.parse(opcoes.body)]);
    if (pedidos.length <= 2) return Response.json({ erro: "Confira" }, { status: 409 });
    return Response.json({ na_fila: false });
  };
  require("./revisar.js");
  await new Promise(setImmediate);
  assert.ok(tela.achar("Texto segundo"));
  const usar = tela.achar("Usar este");
  const esperado = ["aprovar", "POST", { "X-Na-Mao": "1" }, { id: "segundo", versao: 7, selo: "def", uid: "10i" }];
  const primeiro = usar.click();
  assert.equal(usar.disabled, true);
  await primeiro;
  assert.deepEqual(pedidos, [esperado]);
  assert.ok(usar.parentElement.aviso.achar("NÃO chegou: Confira"));
  assert.equal(usar.disabled, false);
  const aviso = usar.parentElement.aviso;
  aviso.achar("Tentar de novo").click();
  assert.equal(aviso.removido, true);
  assert.equal(usar.disabled, true);
  await new Promise(setImmediate);
  assert.deepEqual(pedidos, [esperado, esperado]);
  assert.equal(usar.disabled, false);
  await usar.click();
  assert.deepEqual(pedidos, [esperado, esperado, esperado]);
  assert.ok(tela.achar("Pronto, chegou!"));
  globalThis.location.hash = "#primeiro";
  eventos.hashchange();
  assert.ok(tela.achar("Texto primeiro"));
  await tela.achar("Usar este").click();
  assert.deepEqual(pedidos[3][3], { id: "primeiro", versao: 1, selo: "abc", uid: "10i" });
});
