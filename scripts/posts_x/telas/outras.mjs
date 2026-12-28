const { document } = globalThis;
const modal = document.querySelector("#ideias");
const leitura = modal?.querySelector("div");
const fio = document.querySelector("#fio-para-avaliar");
let vez = 0;

function incluir(pai, tag, texto) {
  const filho = document.createElement(tag);
  filho.textContent = texto;
  pai.append(filho);
  return filho;
}

function voltarALista(inicio) {
  if (fio) acao(leitura, "Voltar à lista", () => listar(inicio));
}

function mostrar(partes) {
  leitura.replaceChildren();
  voltarALista();
  partes.forEach(({ blocos, pt }, i) => {
    const parte = incluir(leitura, "article", "");
    incluir(parte, "h3", `Parte ${i + 1} de ${partes.length}`);
    const original = incluir(parte, "div", "");
    original.lang = "en";
    for (const texto of blocos) incluir(original, "p", texto);
    const traducao = incluir(parte, "div", "");
    traducao.lang = "pt-BR";
    incluir(traducao, "strong", "Em português");
    for (const texto of pt) incluir(traducao, "p", texto);
  });
}

function limpar() {
  vez++;
  leitura.replaceChildren();
}

async function abrirFio() {
  const atual = ++vez;
  leitura.textContent = "Consultando…";
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
  try {
    const resposta = await fetch("ideias", {
      method: "POST",
      cache: "no-store",
      headers: { "X-Na-Mao": "1" },
    });
    if (!resposta.ok) throw new Error();
    const dados = await resposta.json();
    if (atual === vez && modal.open && !document.hidden) mostrar(dados.partes);
  } catch {
    if (atual === vez) {
      leitura.textContent = "Não há fio disponível para leitura agora.";
      voltarALista();
    }
  }
}

async function pedir(pedido) {
  const resposta = await fetch("ideias", {
    method: "POST",
    cache: "no-store",
    headers: { "X-Na-Mao": "1", "Content-Type": "application/json" },
    body: JSON.stringify(pedido),
  });
  if (!resposta.ok) throw new Error();
  return resposta.json();
}

function acao(pai, rotulo, agir) {
  const botao = incluir(pai, "button", rotulo);
  botao.type = "button";
  botao.className = "leve";
  botao.onclick = agir;
}

async function caixa(pedido, mostrarDados) {
  const atual = ++vez;
  leitura.textContent = "Consultando…";
  try {
    const dados = await pedir(pedido);
    if (atual === vez && modal.open && !document.hidden) {
      leitura.replaceChildren();
      mostrarDados(dados);
    }
  } catch {
    if (atual === vez) {
      leitura.textContent = "Não deu para consultar as ideias.";
      voltarALista();
    }
  }
}

function abrirIdeia(ideia, inicio) {
  return caixa({ acao: "abrir", id: ideia.id }, ({ texto, rascunho }) => {
    voltarALista(inicio);
    incluir(leitura, "h3", "Ideia");
    incluir(leitura, "p", texto);
    incluir(leitura, "h3", "Rascunho");
    for (const parte of rascunho.length ? rascunho : ["Ainda não escrito."]) incluir(leitura, "p", parte);
    if (ideia.estado !== "aprovada") {
      acao(leitura, "Aprovar ideia", () => decidir("aprovar", ideia.id, inicio));
    }
    acao(leitura, "Recusar ideia", () => decidir("recusar", ideia.id, inicio));
  });
}

function decidir(acao, id, inicio) {
  return caixa({ acao, id }, () => listar(inicio));
}

function listar(inicio = 0) {
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
  return caixa({ acao: "listar", inicio }, (dados) => {
    mostrarLista(dados, inicio);
    if (!inicio) acompanhar(vez, JSON.stringify(dados));
  });
}

function rotuloDaIdeia(ideia) {
  const marcas = [
    ideia.dono && "Sua ideia",
    ideia.vencida && "Notícia antiga",
    ideia.estado === "aprovada" && "Aprovada",
    ideia.tem_rascunho && "Com rascunho",
  ];
  return [ideia.titulo, ...marcas.filter(Boolean)].join(" · ");
}

function mostrarLista({ ideias, total, anterior }, inicio) {
  if (inicio && !ideias.length) return listar();
  incluir(leitura, "p", total ? `${inicio + 1}–${inicio + ideias.length} de ${total}` : "Nenhuma ideia por aqui.");
  const lista = incluir(leitura, "ul", "");
  for (const ideia of ideias) {
    acao(incluir(lista, "li", ""), rotuloDaIdeia(ideia), () => abrirIdeia(ideia, inicio));
  }
  if (anterior !== null) acao(leitura, "Anterior", () => listar(anterior));
  if (inicio + ideias.length < total) acao(leitura, "Próximas ideias", () => listar(inicio + ideias.length));
}

function acompanhar(atual, anterior) {
  const aberta = () => atual === vez && modal.open && !document.hidden;
  globalThis.setTimeout(async () => {
    if (!aberta()) return;
    try {
      const dados = await pedir({ acao: "listar", inicio: 0 });
      if (!aberta()) return;
      const nova = JSON.stringify(dados);
      if (nova !== anterior) {
        leitura.replaceChildren();
        mostrarLista(dados, 0);
      }
      acompanhar(atual, nova);
    } catch {
      if (aberta()) acompanhar(atual, anterior);
    }
  }, 4000);
}

function fechar() {
  limpar();
  if (modal.open) modal.close();
}
const botao = document.querySelector("#outras");
const sair = modal?.querySelector("button");
if (botao && leitura && sair) {
  botao.onclick = fio ? () => listar() : abrirFio;
  if (fio) fio.onclick = abrirFio;
  sair.onclick = fechar;
  modal.onkeydown = (e) => e.stopPropagation();
  modal.onclose = () => {
    if (!modal.open) limpar();
  };
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) fechar();
  });
  globalThis.addEventListener("pagehide", fechar);
}
