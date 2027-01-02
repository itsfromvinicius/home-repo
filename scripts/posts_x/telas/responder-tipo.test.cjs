const assert = require("node:assert/strict");
const { setImmediate } = require("node:timers/promises");
const { test } = require("node:test");

const post = (id, abertos, rascunhos = { reply: "Um reply", quote: "Uma citação" }) => ({
  id,
  texto: `Exemplo ${id}`,
  autor: "perfil_teste",
  link: `https://x.com/perfil_teste/status/${id}`,
  publicado_em: "2026-03-24T11:35:12Z",
  imagens: [],
  rascunhos,
  abertos,
});
const aVista = (html) => Array.from(html.matchAll(/<div class="rascunho" data-tipo="(\w+)">/g), (m) => m[1]);

test("à vista fica o escolhido, depois o aberto no X, e nunca um que saiu", async (t) => {
  const eventos = new Map();
  const toques = [];
  const app = { innerHTML: "", addEventListener: (_, toque) => toques.push(toque) };
  globalThis.document = {
    querySelector: (seletor) => ({ "#app": app, ".abas b": {} })[seletor],
    addEventListener: (nome, callback) => eventos.set(nome, callback),
  };
  t.after(() => delete globalThis.document);
  let itens = [post("1", []), post("2", ["quote"]), post("3", ["reply", "quote"])];
  t.mock.method(globalThis, "fetch", async () => ({ ok: true, json: () => ({ itens }) }));
  t.mock.method(globalThis, "setInterval", () => {});
  await import("./responder.mjs");
  assert.deepEqual(aVista(app.innerHTML), ["reply", "quote", "reply"]);

  const escolher = (id, ver) => {
    const artigo = { dataset: { id }, querySelectorAll: () => [] };
    const botao = { dataset: { ver }, closest: () => artigo };
    toques[0]({ target: { closest: () => botao } });
  };
  const reler = async () => {
    eventos.get("visibilitychange")();
    await setImmediate();
  };
  escolher("1", "quote");
  escolher("2", "reply");
  await reler();
  assert.deepEqual(aVista(app.innerHTML), ["quote", "reply", "reply"]);

  itens = [post("1", [], { reply: "Só o reply" })];
  await reler();
  assert.deepEqual(aVista(app.innerHTML), ["reply"]);
});
