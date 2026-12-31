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
  return { app, eventos, elementos };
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
  assert.doesNotMatch(app.innerHTML, /contribuicao/);
  assert.match(app.innerHTML, /<\/p><details id="demais-sugestoes" open>/);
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

test("só motivo em texto destaca, e os cartões saem sem sobras entre eles", async (t) => {
  const contribuicao = "Tem um dado próprio";
  const recebido = (id) => post(id, { responderam: true, acima: post("70") });
  let carga = {
    itens: [
      post("80"),
      post("81", { contribuicao: "" }),
      post("82", { contribuicao: 7 }),
      ...["01", "02", "03"].map((id) => post(id, { contribuicao })),
      recebido("91"),
      recebido("92"),
    ],
  };
  const { app, eventos, elementos } = dom(t, () => carga);
  const sobra = /<\/article>(?!<article |<\/section>|<\/details>|$)/;
  const repintar = async (itens) => {
    carga = { itens };
    eventos.get("visibilitychange")();
    await setImmediate();
  };
  await import("./responder.mjs?caso=sobras");
  await setImmediate();
  assert.deepEqual(cartoes(app.innerHTML), ["01", "02", "03", "91", "92", "80", "81", "82"]);
  assert.doesNotMatch(app.innerHTML, sobra);
  assert.match(app.innerHTML, /<article data-id="80">\s+</);

  await repintar([post("01", { contribuicao }), post("80")]);
  assert.match(app.innerHTML, /<\/article><\/section><details id="demais-sugestoes">/);
  elementos.set("#demais-sugestoes", { open: true });
  await repintar(carga.itens);
  assert.match(app.innerHTML, /<details id="demais-sugestoes" open>/);
  elementos.set("#demais-sugestoes", { open: false });
  await repintar([post("80")]);
  assert.match(app.innerHTML, /<details id="demais-sugestoes" open>/);
  await repintar([post("80")]);
  assert.match(app.innerHTML, /<details id="demais-sugestoes">/);

  await repintar([post("01", { contribuicao })]);
  assert.ok(app.innerHTML.endsWith("</article></section>"));
});

test("o destaque aberto no X fica no lugar e conta no limite de três", async (t) => {
  const contribuicao = "Tem um dado próprio";
  const abertos = ["reply"];
  const destaque = (id) => post(id, { contribuicao });
  let carga = { itens: ["01", "02", "03", "04"].map(destaque) };
  const { app, eventos, elementos } = dom(t, () => carga);
  const repintar = async (itens) => {
    carga = { itens };
    eventos.get("visibilitychange")();
    await setImmediate();
    const topo = app.innerHTML.match(/<section aria-labelledby="contribuicao">(.*?)<\/section>/s)[1];
    return cartoes(topo);
  };
  await import("./responder.mjs?caso=aberto");
  await setImmediate();
  elementos.set("#demais-sugestoes", { open: false });

  const aberto = [destaque("01"), post("02", { abertos }), destaque("03"), destaque("04")];
  assert.deepEqual(await repintar(aberto), ["01", "02", "03"]);
  assert.match(app.innerHTML, /<details id="demais-sugestoes">/);
  assert.deepEqual(await repintar([aberto[0], aberto[2], aberto[3]]), ["01", "03", "04"]);
  const outroBotao = [post("01", { contribuicao, abertos: ["quote"] }), ...["02", "03", "04"].map(destaque)];
  assert.deepEqual(await repintar(outroBotao), ["01", "02", "03"]);
  const todos = ["01", "02", "03", "04"].map((id) => post(id, { abertos }));
  assert.deepEqual(await repintar([...todos, destaque("05"), destaque("06")]), ["01", "02", "03", "04"]);
  assert.deepEqual(await repintar([post("01"), destaque("05")]), ["05"]);
});

test("editar qualquer rascunho esconde o motivo até o texto voltar ao original", async (t) => {
  const rascunhos = { reply: "Texto A", quote: "Texto B" };
  const itens = [post("01", { contribuicao: "Tem um dado próprio", rascunhos }), post("80")];
  const { app, eventos } = dom(t, () => ({ itens }));
  await import("./responder.mjs?caso=editar");
  await setImmediate();
  const digitar = (id, tipo, value, motivo) => {
    const partes = { "[data-motivo]": motivo };
    const artigo = { dataset: { id }, querySelector: (seletor) => partes[seletor] ?? null };
    const caixa = {
      dataset: { tipo },
      closest: (seletor) => (seletor === "article" ? artigo : null),
      querySelector: () => ({}),
    };
    eventos.get("input")({ target: { value, closest: () => caixa } });
  };
  const repintar = async () => {
    eventos.get("visibilitychange")();
    await setImmediate();
  };
  const motivo = { hidden: false };
  assert.match(app.innerHTML, /<p class="resposta" data-motivo>Por que/);
  digitar("01", "reply", "Outro texto", motivo);
  assert.equal(motivo.hidden, true);
  await repintar();
  assert.match(app.innerHTML, /<p class="resposta" data-motivo hidden>Por que/);
  digitar("01", "reply", "Texto A", motivo);
  assert.equal(motivo.hidden, false);
  await repintar();
  assert.match(app.innerHTML, /<p class="resposta" data-motivo>Por que/);
  digitar("80", "reply", "Sem motivo", null);
});

test("ao recarregar, sugestão aberta no X deixa as demais expandidas", async (t) => {
  const itens = [post("01", { contribuicao: "Tem um dado próprio" }), post("80", { abertos: ["reply"] }), post("81")];
  const { app } = dom(t, () => ({ itens }));
  await import("./responder.mjs?caso=recarga");
  await setImmediate();
  assert.match(app.innerHTML, /<details id="demais-sugestoes" open>/);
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
