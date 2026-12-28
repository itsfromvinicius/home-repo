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
  return { abrir, leitura, fechar, fio };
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

function clicar(leitura, rotulo) {
  return leitura.filhos.find((v) => v.texto === rotulo).onclick();
}

function rotulos(leitura) {
  return leitura.filhos.map((v) => v.texto);
}

test("o fio volta à lista, exista ou não um fio para ler", async (t) => {
  const { abrir, leitura, fio } = pagina();
  t.mock.method(globalThis, "setTimeout", () => {});
  const partes = [{ blocos: ["One"], pt: ["Um"] }];
  const pedidos = respostas([lista({ id: "a", titulo: "Antiga" }), { partes }, lista(), null, lista()]);
  await import("./outras.mjs?caso=fio");
  await abrir.onclick();
  await fio.onclick();
  assert.equal(leitura.filhos.length, 2);
  await clicar(leitura, "Voltar à lista");
  assert.equal(leitura.filhos[0].texto, "Nenhuma ideia por aqui.");
  await fio.onclick();
  assert.match(leitura.texto, /Não há fio/);
  await clicar(leitura, "Voltar à lista");
  const listar = { acao: "listar", inicio: 0 };
  assert.deepEqual(pedidos, [listar, "fio", listar, "fio", listar]);
});

test("decide na segunda página e volta à primeira quando ela esvazia", async (t) => {
  const { abrir, leitura } = pagina();
  t.mock.method(globalThis, "setTimeout", () => {});
  const primeira = { ideias: [{ id: "a", titulo: "A" }], total: 2, anterior: null };
  const segunda = (estado) => ({ ideias: [{ id: "b", titulo: "B", estado }], total: 2, anterior: 0 });
  const aberta = { texto: "B", rascunho: [] };
  const vazia = { ideias: [], total: 1, anterior: 0 };
  const pedidos = respostas([
    primeira,
    segunda("pendente"),
    aberta,
    { estado: "aprovada" },
    segunda("aprovada"),
    aberta,
    { estado: "recusada" },
    vazia,
    lista({ id: "a", titulo: "A" }),
  ]);
  await import("./outras.mjs?caso=decidir");
  await abrir.onclick();
  assert.ok(!rotulos(leitura).includes("Anterior"));
  await clicar(leitura, "Próximas ideias");
  assert.ok(rotulos(leitura).includes("Anterior"));
  await primeiro(leitura).onclick();
  assert.ok(rotulos(leitura).includes("Ainda não escrito."));
  await clicar(leitura, "Aprovar ideia");
  await new Promise(setImmediate);
  assert.equal(primeiro(leitura).texto, "B · Aprovada");
  await primeiro(leitura).onclick();
  assert.ok(!rotulos(leitura).includes("Aprovar ideia"));
  await clicar(leitura, "Recusar ideia");
  await new Promise(setImmediate);
  assert.equal(leitura.filhos[0].texto, "1–1 de 1");
  assert.deepEqual(
    pedidos.map((p) => [p.acao, p.id ?? p.inicio]),
    [
      ["listar", 0],
      ["listar", 1],
      ["abrir", "b"],
      ["aprovar", "b"],
      ["listar", 1],
      ["abrir", "b"],
      ["recusar", "b"],
      ["listar", 1],
      ["listar", 0],
    ],
  );
});
