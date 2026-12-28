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
  return { abrir, leitura, fechar };
}

function linha(id, campos = {}) {
  return { id, titulo: id, texto: `Texto de ${id}`, estado: "pendente", rascunho: [], ...campos };
}

test("consulta troca a lista só quando recebe conteúdo novo; fechar descarta a consulta em curso", async (t) => {
  const { abrir, leitura, fechar } = pagina();
  const relogios = [];
  t.mock.method(globalThis, "setTimeout", (callback, ms) => {
    assert.equal(ms, 4000);
    relogios.push(callback);
  });
  const antiga = linha("Antiga", { vencida: true });
  const nova = linha("Nova", { dono: true, tem_rascunho: true, rascunho: ["Parte 1"] });
  let resolver;
  const respostas = [[antiga], [antiga], [nova, antiga]];
  globalThis.fetch = async (url, opcoes) => {
    assert.equal(url, "ideias");
    assert.equal(opcoes.headers["X-Na-Mao"], "1");
    assert.deepEqual(JSON.parse(opcoes.body), { acao: "listar", fila: true });
    if (!respostas.length)
      return new Promise((ok) => {
        resolver = ok;
      });
    const pendente = respostas.shift();
    return { ok: true, json: async () => ({ pendente, aprovada: [] }) };
  };
  await import("./outras.mjs");
  await abrir.onclick();
  const lista = leitura.filhos[2].filhos[1];
  const primeiro = lista.filhos[0];
  assert.equal(primeiro.filhos[0].texto, "Antiga · Vencida");
  await relogios.shift()();
  assert.equal(lista.filhos[0], primeiro);
  await relogios.shift()();
  assert.equal(lista.filhos.length, 1);
  assert.equal(lista.filhos[0].filhos[0].texto, "Antiga · Vencida");
  assert.equal(leitura.filhos[1].filhos[2].texto, "2 sem decisão");
  const lendo = relogios.shift()();
  fechar.onclick();
  resolver({ ok: true, json: async () => ({ pendente: [antiga], aprovada: [] }) });
  await lendo;
  assert.deepEqual(leitura.filhos, []);
  assert.deepEqual(relogios, []);
});
