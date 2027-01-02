const assert = require("node:assert/strict");
const { setImmediate } = require("node:timers/promises");
const { test } = require("node:test");

const ALTURA = 500;
const post = (id) => ({
  id,
  texto: `Exemplo ${id}`,
  autor: "perfil_teste",
  link: `https://x.com/perfil_teste/status/${id}`,
  publicado_em: "2026-03-24T11:35:12Z",
  imagens: [],
  rascunhos: { reply: "Um reply" },
  abertos: [],
});

function appDePaginas() {
  const app = { scrollTop: 0, html: "", addEventListener: () => {} };
  const caixa = (topo) => ({ top: topo, bottom: topo + ALTURA });
  app.getBoundingClientRect = () => caixa(0);
  app.querySelectorAll = () =>
    Array.from(app.html.matchAll(/<article data-id="(\d+)">/g), ([, id], n) => ({
      dataset: { id },
      querySelector: () => ({ scrollTop: 0 }),
      getClientRects: () => [1],
      getBoundingClientRect: () => caixa(n * ALTURA - app.scrollTop),
    }));
  return Object.defineProperty(app, "innerHTML", {
    get: () => app.html,
    set: (html) => Object.assign(app, { html, scrollTop: 0 }),
  });
}

test("o Desfazer leva ao post na leitura dele, e uma leitura perdida não o faz depois", async (t) => {
  const app = appDePaginas();
  const eventos = new Map();
  const partes = { "#app": app, ".abas b": {}, "#aviso": {} };
  globalThis.document = {
    querySelector: (seletor) => partes[seletor],
    addEventListener: (nome, callback) => eventos.set(nome, callback),
  };
  t.after(() => delete globalThis.document);
  let chega = true;
  const itens = ["1", "2", "3"].map(post);
  t.mock.method(globalThis, "fetch", async (_, pedido) => ({
    ok: pedido.method === "POST" || chega,
    json: () => ({ itens }),
  }));
  t.mock.method(globalThis, "setInterval", () => {});
  t.mock.method(globalThis, "setTimeout", () => {});
  await import("./responder.mjs?caso=desfazer");

  const desfazer = async (id) => {
    const closest = (seletor) => seletor === '[data-a="desfazer"]';
    eventos.get("click")({ target: { dataset: { id }, closest } });
    await setImmediate();
  };
  await desfazer("2");
  assert.equal(app.scrollTop, ALTURA);

  chega = false;
  await desfazer("1");
  assert.equal(app.scrollTop, ALTURA);
  app.scrollTop = 2 * ALTURA;
  chega = true;
  eventos.get("visibilitychange")();
  await setImmediate();
  assert.equal(app.scrollTop, 2 * ALTURA);
});
