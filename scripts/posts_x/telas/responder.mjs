import { $, limpo, lembrar } from "./nucleo.mjs";

const { document, navigator } = globalThis;
const NOMES = { reply: "Reply", quote: "Quote" };
const DE_NOVO = 60e3;
const escrito = new Map();
const decidindo = new Set();
const rabisco = new Map();
let copia = null;
let tentativa = 0;
let itens = [];
let falha = false;

function haQuanto(iso) {
  const minutos = Math.max(0, Math.floor((Date.now() - Date.parse(iso)) / 60e3));
  return minutos < 60 ? `há ${minutos} min` : `há ${Math.floor(minutos / 60)} h`;
}
const textoDe = (item, tipo) => escrito.get(`${item.id}:${tipo}`) ?? item.rascunhos[tipo];
function endereco(item, tipo) {
  if (tipo === "quote") return item.link;
  return `https://x.com/intent/post?in_reply_to=${encodeURIComponent(item.id)}&text=${encodeURIComponent(textoDe(item, tipo))}`;
}
const COMO = '<p class="como">No X, toque em Repostar &gt; Citar e cole</p>';
const ABERTO = '<p class="aberto"><span>Aberto no X</span><button data-a="postei">Postei</button></p>';
const link = (item, tipo, rotulo, classe = "abrir") =>
  `<a class="${classe}" href="${limpo(endereco(item, tipo))}" target="_blank" rel="noopener noreferrer">${rotulo}</a>`;
const COPIAR = (rotulo) => `<button class="copiar">${rotulo}</button>`;
function acao(item, tipo) {
  if (tipo !== "quote") return link(item, tipo, "Abrir o reply no X");
  if (copia?.id !== item.id || copia.texto !== textoDe(item, tipo)) return COPIAR("Copiar o texto") + COMO;
  if (copia.certo) return link(item, tipo, "Copiado: abrir o post") + COMO;
  return `<p class="falhou" role="alert">Não consegui copiar. Selecione e copie o texto acima.</p>${COPIAR("Tentar copiar")}${link(item, tipo, "Já copiei: abrir o post")}${COMO}`;
}
const bloco = (item, tipo) =>
  item.refazendo.includes(tipo)
    ? pendencia(item, tipo)
    : `<div class="rascunho" data-tipo="${tipo}">
  <label><span class="selo">${NOMES[tipo]}</span><textarea rows="3" maxlength="280">${limpo(textoDe(item, tipo))}</textarea></label>
  <button class="ver-escrita" data-escrita="${limpo(item.id)}" data-base="${limpo(item.rascunhos[tipo])}">Ver a escrita</button>
  <div class="acao">${acao(item, tipo)}</div>${item.abertos.includes(tipo) ? ABERTO : ""}${decisao(item, tipo)}</div>`;
const daVersao = (item, tipo) => `${item.id}:${tipo}:${item.versoes[tipo]}`;
const notasDe = (item, tipo) =>
  item.notas[tipo]
    .map((n) => `<p class="nota-dada">Sua nota sobre «${limpo(n.rascunho)}»: ${limpo(n.texto)}</p>`)
    .join("");
const SEM_REFAZER = {
  desligado: "Refazer ainda não está ligado. Nota e recusa continuam.",
  prazo: "Refazer só vale para post de até 3 h. Nota e recusa continuam.",
};
const ANDAMENTO = {
  gerando: "Gerando outro rascunho.",
  teto: "Refazer pedido. Aguardando cota.",
  vazia: "A tentativa não trouxe texto.",
  invalida: "A tentativa trouxe um texto que não serve.",
  repetida: "A tentativa repetiu um texto já visto.",
  erro: "A tentativa falhou.",
  expirado: "O pedido venceu antes de sair outro rascunho.",
};
const SEM_RASCUNHO = ["vazia", "invalida", "repetida", "erro", "expirado"];
const botao = (a, rotulo) => `<button data-a="${a}">${rotulo}</button>`;
function pendencia(item, tipo) {
  const motivo = item.andamento[tipo];
  const falha = SEM_RASCUNHO.includes(motivo);
  const porque = [ANDAMENTO[motivo], SEM_REFAZER[item.sem_refazer]].filter(Boolean).join(" ");
  const pedido = item.pedidos[tipo] ? `<p class="nota-dada">Seu pedido: ${limpo(item.pedidos[tipo])}</p>` : "";
  const denovo = falha && !item.sem_refazer ? botao("devolvida", "Tentar de novo") : "";
  return `<div class="rascunho" data-tipo="${tipo}"><span class="selo">${NOMES[tipo]}</span>
  <p class="como">${porque || "Refazer pedido. Ainda não veio outro rascunho."}</p><p class="nota-dada">«${limpo(textoDe(item, tipo))}»</p>${pedido}${notasDe(item, tipo)}
  <div class="decisao">${denovo}${botao("retomada", "Voltar a este")}${botao("recusada", "Recusar este")}</div>${item.abertos.includes(tipo) ? ABERTO : ""}</div>`;
}
function decisao(item, tipo) {
  const nota = notasDe(item, tipo);
  const chave = daVersao(item, tipo);
  if (!decidindo.has(chave))
    return `${nota}<button class="mais" data-a="decidir">${item.sem_refazer ? "Nota ou recusar" : "Nota, refazer ou recusar"}</button>`;
  const refazer = item.sem_refazer ? "" : botao("devolvida", "Refazer este");
  const porque = item.sem_refazer ? `<p class="como">${SEM_REFAZER[item.sem_refazer]}</p>` : "";
  return `${nota}<textarea class="nota" rows="2" maxlength="500" aria-label="Nota sobre este rascunho">${limpo(rabisco.get(chave) ?? "")}</textarea>
  ${porque}<div class="decisao">${botao("nota", "Guardar nota")}${refazer}${botao("recusada", "Recusar este")}</div>`;
}
const foto = (nome, classe) => `<img class="${classe}" src="responder/img/${limpo(nome)}" alt="">`;
const midia = (post) => {
  const capas = post.imagens.map((nome) => foto(nome, "anexo")).join("");
  const video = post.video ? `<span class="video">${foto(post.video, "anexo")}<b>▶ Vídeo</b></span>` : "";
  return capas || video
    ? `<div class="midia" data-n="${post.imagens.length + (post.video ? 1 : 0)}">${capas}${video}</div>`
    : "";
};
const quem = (post, depois = "") =>
  `<p class="quem">${post.foto ? foto(post.foto, "rosto") : ""}<span>${post.nome ? `<b>${limpo(post.nome)}</b> ` : ""}<span class="arroba">@${limpo(post.autor)}</span>${depois}</span></p>`;
const outro = (post, classe) =>
  post ? `<div class="${classe}">${quem(post)}<p class="texto">${limpo(post.texto)}</p>${midia(post)}</div>` : "";
const RESPONDEU = '<p class="selo">Respondeu a você</p>';
const contexto = (item) =>
  item.respondeu_a_voce && item.acima
    ? `<small class="seu">Seu post</small>${outro(item.acima, "acima")}`
    : outro(item.acima, "acima");
const cartao = (item) => `<article data-id="${limpo(item.id)}">
  ${item.respondeu_a_voce ? RESPONDEU : ""}
  ${contexto(item)}
  ${item.resposta_a ? `<p class="resposta">Em resposta a @${limpo(item.resposta_a)}</p>` : ""}
  ${quem(item, ` · ${haQuanto(item.publicado_em)}`)}
  <p class="dele">${limpo(item.texto)}</p>
  ${midia(item)}${outro(item.citado, "citado")}
  <a class="ver" href="${limpo(item.link)}" target="_blank" rel="noopener noreferrer">Ver o post no X</a>
  ${Object.keys(item.rascunhos)
    .map((tipo) => bloco(item, tipo))
    .join("")}
  <button class="nao" data-a="nao">Não serve</button></article>`;

function pintar() {
  const quebrado = falha ? '<p class="nada ruim">Não consegui ler os rascunhos.</p>' : "";
  const vazio = itens.length || falha ? "" : '<p class="nada">Nada para responder agora.</p>';
  $("#app").innerHTML = quebrado + vazio + itens.map(cartao).join("");
  const prontos = itens.filter((item) => Object.keys(item.rascunhos).some((tipo) => !item.refazendo.includes(tipo)));
  $(".abas b").textContent = prontos.length || "";
}
let some;
function avisar(texto, desfazer) {
  $("#aviso").innerHTML =
    `<span>${limpo(texto)}</span>${desfazer ? `<button data-a="desfazer" data-id="${limpo(desfazer)}">Desfazer</button>` : ""}`;
  $("#aviso").hidden = false;
  clearTimeout(some);
  some = setTimeout(
    () => {
      $("#aviso").hidden = true;
    },
    desfazer ? 15e3 : 7e3,
  );
}
async function ler() {
  const resposta = await fetch("responder.json", { cache: "no-store" }).catch(() => null);
  if (!resposta?.ok) {
    avisar("Sem resposta do servidor. A lista pode estar velha.");
    return;
  }
  const lido = await resposta.json();
  if (lido.aviso) lembrar("aviso-responder", lido.aviso.quando);
  if (document.activeElement?.tagName === "TEXTAREA") return;
  ({ itens, falha } = lido);
  pintar();
}
async function anotar(corpo) {
  const resposta = await fetch("responder", {
    method: "POST",
    keepalive: true,
    headers: { "Content-Type": "application/json", "X-Na-Mao": "1" },
    body: JSON.stringify(corpo),
  }).catch(() => null);
  if (!resposta?.ok) avisar("Não consegui anotar este toque.");
  await ler();
  return resposta?.ok;
}
async function postei(id, tipo) {
  if (await anotar({ id, o_que: "postei", tipo })) avisar("Postado: saiu da lista.", id);
}
function repintarAcao(item, caixa) {
  $(".acao", caixa).innerHTML = acao(item, caixa.dataset.tipo);
}
function repintarQuote(id) {
  const item = itens.find((outro) => outro.id === id);
  const caixa = document.querySelector(`article[data-id="${id}"] [data-tipo="quote"]`);
  if (item && caixa) repintarAcao(item, caixa);
  return caixa;
}
function esquecerCopia() {
  const antes = copia;
  copia = null;
  if (antes) repintarQuote(antes.id);
}
async function copiar(botao) {
  const item = deQuem(botao);
  const texto = textoDe(item, "quote");
  if (!texto.trim()) {
    avisar("Escreva algo antes de copiar.");
    return;
  }
  esquecerCopia();
  const minha = ++tentativa;
  const certo = await Promise.resolve()
    .then(() => navigator.clipboard.writeText(texto))
    .then(
      () => true,
      () => false,
    );
  if (minha !== tentativa) {
    if (certo) esquecerCopia();
    return;
  }
  copia = { id: item.id, texto, certo };
  const caixa = repintarQuote(item.id);
  if (caixa && !certo) $("textarea", caixa).select();
}
function desfazer(id) {
  $("#aviso").hidden = true;
  anotar({ id, o_que: "desfazer" });
}
const deQuem = (alvo) => itens.find((item) => item.id === alvo.closest("article").dataset.id);

const ANOTADO = {
  nota: "Nota guardada.",
  devolvida: "Pedido de refazer guardado.",
  retomada: "Rascunho de volta.",
  recusada: "Rascunho recusado.",
};
async function decidir(botao) {
  const caixa = botao.closest(".rascunho");
  const item = deQuem(caixa);
  const { tipo } = caixa.dataset;
  const chave = daVersao(item, tipo);
  const o_que = botao.dataset.a;
  if (o_que === "decidir") {
    decidindo.add(chave);
    pintar();
    return;
  }
  const texto = rabisco.get(chave) ?? item.pedidos[tipo] ?? "";
  if (o_que === "nota" && !texto.trim()) {
    avisar("Escreva a nota antes de guardar.");
    return;
  }
  botao.blur();
  const pedido = { id: item.id, o_que, tipo, versao: item.versoes[tipo], texto, rascunho: textoDe(item, tipo) };
  if (!(await anotar(pedido))) return;
  decidindo.delete(chave);
  rabisco.delete(chave);
  if (o_que === "recusada") escrito.delete(`${item.id}:${tipo}`);
  avisar(ANOTADO[o_que]);
  pintar();
}

document.addEventListener("input", (e) => {
  const caixa = e.target.closest(".rascunho");
  if (!caixa) return;
  const item = deQuem(caixa);
  const { tipo } = caixa.dataset;
  if (e.target.matches(".nota")) {
    rabisco.set(daVersao(item, tipo), e.target.value);
    return;
  }
  escrito.set(`${item.id}:${tipo}`, e.target.value);
  repintarAcao(item, caixa);
});
function abrirNoX(abrir, e) {
  const { tipo } = abrir.closest(".rascunho").dataset;
  const item = deQuem(abrir);
  const texto = textoDe(item, tipo);
  if (!texto.trim()) {
    e.preventDefault();
    avisar("Escreva algo antes de abrir o X.");
    return;
  }
  setTimeout(() => anotar({ id: item.id, o_que: "usei", tipo, texto }), 0);
}
document.addEventListener("click", (e) => {
  if (e.target.closest('.abrir, .nao, [data-a="postei"]')) document.activeElement?.blur();
  const abrir = e.target.closest(".abrir");
  const botaoCopiar = e.target.closest(".copiar");
  const botaoDecidir = e.target.closest(
    '[data-a="decidir"], [data-a="nota"], [data-a="devolvida"], [data-a="recusada"], [data-a="retomada"]',
  );
  if (botaoDecidir) return decidir(botaoDecidir);
  if (abrir) abrirNoX(abrir, e);
  else if (botaoCopiar) copiar(botaoCopiar);
  else if (e.target.closest('[data-a="postei"]')) {
    postei(deQuem(e.target).id, e.target.closest(".rascunho").dataset.tipo);
  } else if (e.target.closest('[data-a="desfazer"]')) {
    desfazer(e.target.dataset.id);
  } else if (e.target.closest('[data-a="nao"]')) anotar({ id: deQuem(e.target).id, o_que: "nao_serve" });
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) ler();
});
setInterval(() => {
  if (!document.hidden && navigator.onLine) ler();
}, DE_NOVO);
await ler();
