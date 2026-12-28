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

function linha(id, campos = {}) {
  return { id, titulo: id, texto: `Texto de ${id}`, estado: "pendente", rascunho: [], ...campos };
}

function respostas(dados) {
  const pedidos = [];
  globalThis.fetch = async (url, opcoes) => {
    assert.equal(url, "ideias");
    assert.equal(opcoes.method, "POST");
    assert.equal(opcoes.cache, "no-store");
    assert.equal(opcoes.headers["X-Na-Mao"], "1");
    pedidos.push(opcoes.body ? JSON.parse(opcoes.body) : "fio");
    const resposta = dados.shift();
    return { ok: Boolean(resposta), json: async () => resposta };
  };
  return pedidos;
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

function clicar(leitura, rotulo) {
  return leitura.filhos.find((v) => v.texto === rotulo).onclick();
}

test("o fio volta à lista, exista ou não um fio para ler", async (t) => {
  const { abrir, leitura, fio } = pagina();
  t.mock.method(globalThis, "setTimeout", () => {});
  const partes = [{ blocos: ["One"], pt: ["Um"] }];
  const grupos = (pendente = []) => ({ pendente, aprovada: [] });
  const pedidos = respostas([grupos([linha("Antiga")]), { partes }, grupos(), null, grupos()]);
  await import("./outras.mjs?caso=fio");
  await abrir.onclick();
  await fio.onclick();
  assert.equal(leitura.filhos.length, 2);
  await clicar(leitura, "Voltar à lista");
  assert.equal(leitura.filhos[2].filhos[0].texto, "Nenhuma ideia nesta aba.");
  await fio.onclick();
  assert.match(leitura.texto, /Não há fio/);
  await clicar(leitura, "Voltar à lista");
  const listar = { acao: "listar", fila: true };
  assert.deepEqual(pedidos, [listar, "fio", listar, "fio", listar]);
});
