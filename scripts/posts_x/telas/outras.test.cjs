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
  setAttribute(nome, valor) {
    this[nome] = valor;
  }
  focus() {
    globalThis.document.activeElement = this;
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
  assert.equal(gravacoes, 2);
  assert.ok(achar(leitura, "Escrevendo… Desfazer não cancela o rascunho."));
  assert.ok(achar(leitura, "Texto de B"));
  assert.ok(!achar(leitura, "Texto de A"));
});

test("retoma um preparo interrompido e tenta de novo sem repetir a decisão", async () => {
  const { abrir, leitura } = pagina();
  const pedidos = [];
  globalThis.fetch = async (_, opcoes) => {
    const pedido = JSON.parse(opcoes.body);
    if (pedido.acao === "hoje") return resposta({ ...hoje, preparar: ["A"] });
    pedidos.push(pedido);
    return resposta({}, pedidos.length === 1 ? 409 : 200);
  };
  await import("./outras.mjs?caso=preparo");
  await abrir.onclick();
  await new Promise(setImmediate);
  const preparo = { acao: "preparar", id: "A" };
  assert.deepEqual(pedidos, [preparo]);
  const erro = "Falha ao preparar rascunho.";
  assert.equal(achar(leitura, erro).role, "alert");
  await achar(leitura, "Tentar de novo").onclick();
  await new Promise(setImmediate);
  assert.deepEqual(pedidos, [preparo, preparo]);
  assert.ok(!achar(leitura, erro));
  assert.ok(achar(leitura, "Rascunho pronto em Posts. Desfazer não o apaga."));
});

function servidorQuePerdeRespostas(t) {
  const estado = { pendentes: [linha("A"), linha("B")], voltas: [], grava: true };
  let agora = 0;
  t.mock.method(performance, "now", () => (agora += 1000));
  globalThis.fetch = async (_url, opcoes) => {
    const { acao, id, tentativa } = JSON.parse(opcoes.body);
    if (acao === "hoje") return resposta(structuredClone({ ...hoje, ...estado }));
    if (acao === "publicadas") return resposta({ publicadas: [], total: 0 });
    if (acao === "preparar") return resposta({});
    if (estado.grava && acao === "desfazer") {
      estado.pendentes.unshift(estado.voltas.pop().cartao);
    } else if (estado.grava) {
      const [cartao] = estado.pendentes.splice(0, 1);
      assert.equal(cartao.id, id);
      estado.voltas.push({ cartao, tentativa });
    }
    throw new TypeError("resposta perdida");
  };
  return estado;
}

test("resposta perdida: a tela confere e mostra o que o servidor guardou", async (t) => {
  const { abrir, leitura } = pagina();
  const estado = servidorQuePerdeRespostas(t);
  await import("./outras.mjs?caso=perdida");
  await abrir.onclick();
  await achar(leitura, "Aprovar").onclick();
  assert.equal(achar(leitura, "Aprovada · salvo.").role, "status");
  assert.ok(achar(leitura, "Texto de B"));
  assert.ok(achar(globalThis.document.activeElement, "Texto de B"));
  await achar(leitura, "Já viraram post").onclick();
  await achar(leitura, "Desfazer").onclick();
  assert.ok(achar(leitura, "Decisão desfeita."));
  assert.ok(achar(leitura, "Texto de A"));
  estado.grava = false;
  await achar(leitura, "Aprovar").onclick();
  assert.equal(achar(leitura, "Não deu para salvar. A ideia voltou.").role, "alert");
  assert.ok(achar(leitura, "Texto de A"));
  const [cartao] = estado.pendentes.splice(0, 1);
  estado.voltas.push({ cartao, tentativa: "de-outra-tela" });
  await achar(leitura, "Recusar").onclick();
  assert.ok(achar(leitura, "Esta ideia já tinha uma decisão salva."));
  assert.ok(achar(leitura, "Texto de B"));
  await achar(leitura, "Desfazer").onclick();
  assert.ok(achar(leitura, "Não deu para desfazer. A decisão foi mantida."));
});

test("o fio volta ao mesmo conjunto sem consultar novamente", async () => {
  const { abrir, leitura } = pagina();
  const pedidos = [];
  globalThis.fetch = async (_url, opcoes) => {
    const acao = opcoes.body ? JSON.parse(opcoes.body).acao : "fio";
    pedidos.push(acao);
    if (acao === "hoje") return resposta({ ...hoje, pendentes: [linha("B")] });
    if (acao === "publicadas") return resposta({ publicadas: [], total: 0 });
    return resposta({ partes: [] });
  };
  await import("./outras.mjs?caso=fio");
  await abrir.onclick();
  await achar(leitura, "Já viraram post").onclick();
  await achar(leitura, "Fio · só para avaliar").onclick();
  achar(leitura, "Voltar à lista").onclick();
  achar(leitura, "Hoje").onclick();
  assert.ok(achar(leitura, "Texto de B"));
  assert.ok(!achar(leitura, "Texto de A"));
  assert.deepEqual(pedidos, ["hoje", "publicadas", "fio"]);
});
