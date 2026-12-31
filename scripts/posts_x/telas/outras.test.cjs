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
    assert.ok(nome, "o navegador rejeita nome de atributo vazio");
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
    createElement: (tag) => {
      assert.ok(tag, "o navegador rejeita nome de elemento vazio");
      return new Elemento();
    },
    addEventListener() {},
    dispatchEvent() {},
  };
  globalThis.addEventListener = () => {};
  return { abrir, leitura, fechar, fio };
}

const linha = (id) => ({ id, texto: `Texto de ${id}`, assunto: "Cometas" });
const hoje = { total: 2, pendentes: [linha("A"), linha("B")], publicadas: [], voltas: [] };
const resposta = (dados, status = 200) => new Response(JSON.stringify(dados), { status });

function aviso(no) {
  if (no["aria-live"] === "polite") return no;
  return no.filhos.map(aviso).find(Boolean);
}

function achar(no, rotulo) {
  if (no.texto === rotulo) return no;
  return no.filhos.map((filho) => achar(filho, rotulo)).find(Boolean);
}

const textos = (no) => [no.texto, ...no.filhos.flatMap(textos)].filter(Boolean);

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
  assert.equal(aviso(leitura).texto, "");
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
  resolver(resposta({}));
  await new Promise(setImmediate);
  achar(leitura, "Hoje").onclick();
  assert.equal(aviso(leitura).texto, "Rascunho pronto em Posts. Desfazer não o apaga.");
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
  assert.ok(achar(aviso(leitura), "A"));
  assert.equal(achar(leitura, erro).role, "alert");
  achar(leitura, "Hoje").onclick();
  achar(leitura, "Tentar de novo").onclick();
  assert.equal(aviso(leitura).texto, "Escrevendo… Desfazer não cancela o rascunho.");
  await new Promise(setImmediate);
  assert.deepEqual(pedidos, [preparo, preparo]);
  assert.ok(!achar(leitura, erro));
  assert.ok(achar(leitura, "Rascunho pronto em Posts. Desfazer não o apaga."));
});

test("reabrir durante a escrita não repete o pedido nem duplica o aviso por ideia", async () => {
  const { abrir, leitura, fechar } = pagina();
  const pendentes = [];
  globalThis.fetch = async (_, opcoes) => {
    const { acao } = JSON.parse(opcoes.body);
    if (acao === "hoje") return resposta({ ...hoje, preparar: ["A", "B"] });
    return new Promise((ok) => pendentes.push(ok));
  };
  await import("./outras.mjs?caso=duas");
  await abrir.onclick();
  fechar.onclick();
  await abrir.onclick();
  assert.equal(pendentes.length, 2);
  assert.equal(aviso(leitura).texto, "Escrevendo… Desfazer não cancela o rascunho.");
  for (const resolver of pendentes) resolver(resposta({}, 409));
  await new Promise(setImmediate);
  assert.equal(aviso(leitura).filhos.filter((no) => no.role === "alert").length, 2);
});

test("só o toque na falha escolhida repete a escrita daquela ideia", async () => {
  const { abrir, leitura } = pagina();
  const pedidos = [];
  const falhas = [
    { id: "A", titulo: "Lua", motivo: "Sem cota.", tentativa: "primeira" },
    { id: "B", titulo: "Sol", motivo: "Falta data.", tentativa: "segunda" },
  ];
  globalThis.fetch = async (_, opcoes) => {
    const pedido = JSON.parse(opcoes.body);
    if (pedido.acao === "hoje") return resposta({ ...hoje, falhas });
    pedidos.push(pedido);
    return resposta({});
  };
  await import("./outras.mjs?caso=escolher");
  await abrir.onclick();
  await abrir.onclick();
  assert.deepEqual(pedidos, []);
  assert.ok(achar(leitura, "Lua") && achar(leitura, "Sem cota."));
  assert.ok(achar(leitura, "Sol") && achar(leitura, "Falta data."));
  await achar(leitura, "Tentar de novo").onclick();
  assert.deepEqual(pedidos, [{ acao: "preparar", id: "A", repetir: "primeira" }]);
  assert.ok(!achar(leitura, "Lua") && achar(leitura, "Sol"));
});

const semCota = {
  id: "A",
  titulo: "Lua de papel",
  motivo: "Sem cota para escrever. Tente mais tarde.",
  tentativa: "token-da-falha",
};

test("409 do preparo mostra o motivo e só anuncia o post após repetir com o token", async () => {
  const { abrir, leitura } = pagina();
  const pedidos = [];
  const eventos = [];
  globalThis.document.dispatchEvent = (evento) => eventos.push(evento.type);
  globalThis.fetch = async (_, opcoes) => {
    const pedido = JSON.parse(opcoes.body);
    if (pedido.acao === "hoje") return resposta({ ...hoje, preparar: ["A"] });
    pedidos.push(pedido);
    return pedidos.length === 1 ? resposta({ falha: semCota }, 409) : resposta({});
  };
  await import("./outras.mjs?caso=cota");
  await abrir.onclick();
  await new Promise(setImmediate);
  const alerta = aviso(leitura);
  assert.equal(alerta.texto, "");
  assert.ok(achar(alerta, semCota.titulo));
  assert.equal(achar(alerta, semCota.motivo).role, "alert");
  assert.deepEqual(eventos, []);
  const repetindo = achar(alerta, "Tentar de novo").onclick();
  assert.equal(alerta.texto, "Escrevendo… Desfazer não cancela o rascunho.");
  assert.equal(alerta.filhos.length, 0);
  await repetindo;
  assert.deepEqual(pedidos, [
    { acao: "preparar", id: "A" },
    { acao: "preparar", id: "A", repetir: semCota.tentativa },
  ]);
  assert.deepEqual(eventos, ["rascunho-pronto"]);
  assert.equal(alerta.texto, "Rascunho pronto em Posts. Desfazer não o apaga.");
  assert.equal(alerta.filhos.length, 0);
});

test("409 na decisão não vira falha do escritor nem aprovação", async () => {
  const { abrir, leitura } = pagina();
  globalThis.fetch = async (_, opcoes) =>
    JSON.parse(opcoes.body).acao === "hoje" ? resposta(hoje) : resposta({ falha: semCota }, 409);
  await import("./outras.mjs?caso=conflito");
  await abrir.onclick();
  await achar(leitura, "Aprovar").onclick();
  assert.equal(achar(leitura, "Não deu para salvar. A ideia voltou.").role, "alert");
  assert.ok(achar(leitura, "Texto de A"));
  assert.ok(!achar(leitura, semCota.motivo));
});

test("fora do 409 usa o título curto do cartão e descarta o aviso ao reabrir sem falhas", async () => {
  const { abrir, leitura, fechar } = pagina();
  const titulo = "x".repeat(135);
  globalThis.fetch = async (_, opcoes) => {
    const { acao } = JSON.parse(opcoes.body);
    if (acao === "hoje") return resposta({ ...hoje, pendentes: [{ ...linha("A"), texto: titulo + " fim" }] });
    if (acao === "aprovar") return resposta({});
    return resposta({ falha: semCota }, 500);
  };
  await import("./outras.mjs?caso=titulo");
  await abrir.onclick();
  await achar(leitura, "Aprovar").onclick();
  await new Promise(setImmediate);
  assert.ok(achar(aviso(leitura), titulo));
  assert.equal(achar(leitura, "Falha ao preparar rascunho.").role, "alert");
  assert.ok(!achar(leitura, semCota.motivo));
  fechar.onclick();
  await abrir.onclick();
  assert.ok(!achar(leitura, "Tentar de novo"));
});

test("retoma três ideias em lotes de duas, sem pular nem repetir nenhuma", async () => {
  const { abrir, leitura } = pagina();
  const ids = [];
  const liberar = [];
  globalThis.fetch = async (_, opcoes) => {
    const { acao, id } = JSON.parse(opcoes.body);
    if (acao === "hoje") return resposta({ ...hoje, preparar: ["A", "B", "C"] });
    ids.push(id);
    return new Promise((ok) => liberar.push(() => ok(resposta({}))));
  };
  await import("./outras.mjs?caso=lotes");
  await abrir.onclick();
  assert.deepEqual(ids, ["A", "B"]);
  liberar[0]();
  await new Promise(setImmediate);
  assert.deepEqual(ids, ["A", "B"]);
  liberar[1]();
  await new Promise(setImmediate);
  assert.deepEqual(ids, ["A", "B", "C"]);
  liberar[2]();
  await new Promise(setImmediate);
  assert.deepEqual(ids, ["A", "B", "C"]);
  assert.equal(aviso(leitura).texto, "Rascunho pronto em Posts. Desfazer não o apaga.");
});

function servidorQuePerdeRespostas(t) {
  const estado = { pendentes: [linha("A"), linha("B")], voltas: [], grava: true, preparos: [] };
  let agora = 0;
  t.mock.method(performance, "now", () => (agora += 1000));
  globalThis.fetch = async (_url, opcoes) => {
    const { acao, id, tentativa } = JSON.parse(opcoes.body);
    if (acao === "hoje") return resposta(structuredClone({ ...hoje, ...estado }));
    if (acao === "publicadas") return resposta({ publicadas: [], total: 0 });
    if (acao === "preparar") {
      estado.preparos.push(id);
      return resposta({});
    }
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
  assert.deepEqual(estado.preparos, ["A"]);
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

const [ORIGINAL, DETALHES] = ["original no X", "resultado"].map((alvo) => `Ver ${alvo}`);

test("o resultado mostra a ideia original e as leituras de cada idade", async (t) => {
  const { abrir, leitura } = pagina();
  const metricas = { visualizacoes: 120, curtidas: 4, respostas: 1, reposts: 0 };
  const extras = { citacoes: 5, salvos: 6, cliques_no_link: 7, cliques_no_perfil: 8 };
  const leituras = [
    { marca: "24h", metricas: { ...metricas, ...extras } },
    { marca: "7d", metricas: { ...metricas, visualizacoes: 0 } },
    { marca: "30d", metricas: null },
  ];
  const post = (ideia) => ({ texto: "post", link: "https://x.com/i/web/status/1", resultado: { ideia, leituras } });
  const publicadas = [post("Tema do cartão A"), post(null), { texto: "Anotada", link: "" }];
  t.mock.method(globalThis, "fetch", async (_url, opcoes) =>
    JSON.parse(opcoes.body).acao === "hoje" ? resposta(hoje) : resposta({ publicadas, total: 3 }),
  );
  await import("./outras.mjs?caso=resultado");
  await abrir.onclick();
  await achar(leitura, "Já viraram post").onclick();
  const interacoes = [
    ["curtidas", 4],
    ["respostas", 1],
    ["reposts", 0],
  ]
    .map((par) => par.join(" "))
    .join(" · ");
  const opcionais = ["citações 5", "salvos 6", "cliques no link 7", "cliques no perfil 8"].join(" · ");
  const resultado = (ideia) => [
    DETALHES,
    "Ideia original",
    ideia,
    `24 horas: visualizações 120 · ${interacoes} · ${opcionais}`,
    `7 dias: visualizações 0 · ${interacoes}`,
    "30 dias: sem leitura",
  ];
  const vistos = textos(leitura);
  assert.deepEqual(vistos.slice(vistos.indexOf("post"), vistos.indexOf("Fio · só para avaliar")), [
    ...["post", ORIGINAL, ...resultado("Tema do cartão A")],
    ...["post", ORIGINAL, ...resultado("Sem ideia de origem anotada.")],
    ...["Anotada", "Publicação anotada sem link ou data."],
  ]);
});

test("métrica nula aparece sem leitura e resultado indisponível não diz que falta ideia", async (t) => {
  const { abrir, leitura } = pagina();
  const link = "https://x.com/i/web/status/1";
  const leituras = [
    { marca: "24h", metricas: { visualizacoes: null, curtidas: 0 } },
    { marca: "7d", metricas: { visualizacoes: null } },
  ];
  const publicadas = [
    { texto: "nula", link, resultado: { ideia: "Tema", leituras } },
    { texto: "ilegível", link, resultado: null },
  ];
  t.mock.method(globalThis, "fetch", async (_url, opcoes) =>
    JSON.parse(opcoes.body).acao === "hoje" ? resposta(hoje) : resposta({ publicadas, total: 2 }),
  );
  await import("./outras.mjs?caso=torto");
  await abrir.onclick();
  await achar(leitura, "Já viraram post").onclick();
  const vistos = textos(leitura);
  assert.deepEqual(vistos.slice(vistos.indexOf("nula"), vistos.indexOf("Fio · só para avaliar")), [
    ...["nula", ORIGINAL, DETALHES, "Ideia original", "Tema"],
    ...["24 horas: visualizações sem leitura · curtidas 0", "7 dias: visualizações sem leitura"],
    ...["ilegível", ORIGINAL, DETALHES, "Resultado indisponível agora."],
  ]);
});
