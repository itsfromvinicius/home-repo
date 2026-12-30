const assert = require("node:assert/strict");
const { setImmediate } = require("node:timers/promises");
const { test } = require("node:test");

const post = (id, mudancas) => ({
  id,
  texto: `Exemplo ${id}`,
  autor: "perfil_teste",
  tipo: "reply",
  link: `https://x.com/perfil_teste/status/${id}`,
  publicado_em: "2026-03-24T11:35:12Z",
  imagens: [],
  rascunhos: { reply: "" },
  abertos: [],
  ...mudancas,
});

const cartoes = (html) => Array.from(html.matchAll(/<article data-id="(\d+)">/g), (m) => m[1]);
const rotulos = (html) => Array.from(html.matchAll(/<p class="resposta">([^<]+)<\/p>/g), (m) => m[1]);

const documento = {};

function dom(t, ler) {
  const app = { innerHTML: "" };
  const elementos = new Map([
    ["#app", app],
    [".abas b", {}],
  ]);
  const eventos = new Map();
  globalThis.document = Object.assign(documento, {
    querySelector: (seletor) => elementos.get(seletor),
    addEventListener: (nome, callback) => eventos.set(nome, callback),
  });
  t.after(() => delete globalThis.document);
  t.mock.method(globalThis, "fetch", async () => ({ ok: true, json: ler }));
  t.mock.method(globalThis, "setInterval", () => {});
  return { app, eventos };
}

test("registra o aviso somente depois de desenhar a novidade", async (t) => {
  const gravados = [];
  let carga = { itens: [post("1")] };
  const { app, eventos } = dom(t, () => carga);
  app.insertAdjacentHTML = () => {};
  globalThis.localStorage = {
    setItem: (chave, valor) => gravados.push([chave, JSON.parse(valor), cartoes(app.innerHTML)]),
  };
  t.after(() => {
    delete globalThis.localStorage;
    delete documento.activeElement;
  });
  await import("./responder.mjs?caso=aviso");
  documento.activeElement = { tagName: "TEXTAREA" };
  carga = { itens: [post("1"), post("2")], aviso: { quando: "agora" } };
  eventos.get("visibilitychange")();
  await setImmediate();
  assert.deepEqual(cartoes(app.innerHTML), ["1"]);
  assert.deepEqual(gravados, []);
  documento.activeElement = null;
  eventos.get("visibilitychange")();
  await setImmediate();
  assert.deepEqual(gravados, [["um-por-vez:aviso-responder", "agora", ["1", "2"]]]);
});

test("a fila agrupa só os recebidos e exibe seus rótulos sem perder a fila comum", async (t) => {
  const comum = post("80", { resposta_a: "perfil_pai" });
  const semPai = post("81");
  const acima = post("94");
  const direta = post("91", { responderam: true, acima, resposta_a: "perfil_pai" });
  const mencao = post("92", { responderam: true, acima, mencao_no_fio: true });
  let carga = {
    itens: [comum, direta, mencao, semPai],
    pendentes: [{ pedido: "p1", tipo: "reply", texto: "Pote 54" }],
  };
  const { app, eventos } = dom(t, () => carga);
  await import("./responder.mjs");
  const secao = app.innerHTML.match(/<section aria-labelledby="responderam">(.*?)<\/section>/s)?.[1];
  assert.ok(secao);
  assert.deepEqual(cartoes(secao), ["91", "92"]);
  assert.deepEqual(cartoes(app.innerHTML), ["91", "92", "80", "81"]);
  const nomes = rotulos(app.innerHTML);
  assert.equal(nomes.length, 5);
  assert.equal(nomes[0], nomes[2]);
  assert.match(nomes[1], /\bdireta$/u);
  assert.equal(nomes[3], "Menção no mesmo fio");
  assert.match(nomes[4], /@perfil_pai$/u);
  assert.match(secao, /class="acima"/);
  assert.match(app.innerHTML, /data-pedido="p1"/);

  carga = { itens: [] };
  eventos.get("visibilitychange")();
  await setImmediate();
  assert.equal(app.innerHTML, '<p class="nada">Nada para responder agora.</p>');
  carga = { itens: [comum], falha: true };
  eventos.get("visibilitychange")();
  await setImmediate();
  assert.match(app.innerHTML, /^<p class="nada ruim">/);
  assert.deepEqual(cartoes(app.innerHTML), ["80"]);
  assert.doesNotMatch(app.innerHTML, /aria-labelledby="responderam"/);
  assert.match(app.innerHTML, /Nenhuma sugestão com contribuição própria confirmada/);
  assert.match(app.innerHTML, /<details id="demais-sugestoes" open>/);
});

test("destaca até três sugestões com motivo, sem perder as outras nem duplicar cartões", async (t) => {
  const motivo = "Contou como mediu <antes e depois>";
  const { app } = dom(t, () => ({
    itens: [post("80"), ...["01", "02", "03", "04"].map((id) => post(id, { contribuicao: motivo }))],
  }));
  await import("./responder.mjs?caso=prioridade");
  await setImmediate();
  const topo = app.innerHTML.match(/<section aria-labelledby="contribuicao">(.*?)<\/section>/s)?.[1];
  const demais = app.innerHTML.match(/<details id="demais-sugestoes"[^>]*>(.*?)<\/details>/s)?.[1];
  assert.deepEqual(cartoes(topo), ["01", "02", "03"]);
  assert.match(topo, /&lt;antes e depois>/);
  assert.deepEqual(cartoes(demais), ["80", "04"]);
  assert.match(app.innerHTML, /<details id="demais-sugestoes">/);
});

test("distingue os limites de minutos, horas e dias", async (t) => {
  const agora = Date.parse("2026-03-24T12:00:00Z");
  t.mock.method(Date, "now", () => agora);
  const minutos = [59, 60, 48 * 60 - 1, 48 * 60, 20 * 24 * 60];
  const { app } = dom(t, () => ({
    itens: minutos.map((m, n) => post(String(n + 1), { publicado_em: new Date(agora - m * 60e3).toISOString() })),
  }));
  await import("./responder.mjs?caso=idades");
  await setImmediate();
  const idades = Array.from(app.innerHTML.matchAll(/ · (há [^<]+)</g), (m) => m[1]);
  assert.deepEqual(idades, ["há 59 min", "há 1 h", "há 47 h", "há 2 dias", "há 20 dias"]);
});
