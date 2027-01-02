import { $, limpo, lembrar } from "./nucleo.mjs";
import { listaDeRespostas } from "./responder-lista.mjs";
import { acompanharTeclado, guardarLugar } from "./responder-paginas.mjs";

const { document, navigator } = globalThis;
const NOMES = { reply: "Reply", quote: "Quote" };
const DE_NOVO = 60e3;
const escrito = new Map();
const tipoEscolhido = new Map();
let voltarPara;
const memoria = { jaDestacados: new Set() };
let copia = null;
let tentativa = 0;
let itens = [];
let falha = false;
let pendentes = [];
let leitura = 0;

function haQuanto(iso) {
  const minutos = Math.max(0, Math.floor((Date.now() - Date.parse(iso)) / 60e3));
  const horas = Math.floor(minutos / 60);
  if (minutos < 60) return `há ${minutos} min`;
  return horas < 48 ? `há ${horas} h` : `há ${Math.floor(horas / 24)} dias`;
}
const textoDe = (item, tipo) => escrito.get(`${item.id}:${tipo}`) ?? item.rascunhos[tipo];
const editado = (item) => Object.keys(item.rascunhos).some((tipo) => textoDe(item, tipo) !== item.rascunhos[tipo]);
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
const tipoDe = (item) =>
  [tipoEscolhido.get(item.id), item.abertos[0]].find((tipo) => tipo in item.rascunhos) ??
  Object.keys(item.rascunhos)[0];
const aba = (item, tipo) =>
  `<button class="tipo" data-ver="${tipo}" aria-pressed="${tipo === tipoDe(item)}">${NOMES[tipo]}</button>`;
const bloco = (item, tipo) => `<div class="rascunho" data-tipo="${tipo}"${tipo === tipoDe(item) ? "" : " hidden"}>
  <textarea rows="3" maxlength="280" aria-label="${NOMES[tipo]}">${limpo(textoDe(item, tipo))}</textarea>
  <button class="ver-escrita" data-escrita="${limpo(item.id)}" data-base="${limpo(item.rascunhos[tipo])}">Ver a escrita</button>
  <div class="acao">${acao(item, tipo)}</div>${item.abertos.includes(tipo) ? ABERTO : ""}</div>`;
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
const cartao = (item, motivo) => `<article data-id="${limpo(item.id)}">
  <div class="ler" tabindex="0">
  ${motivo ? `<p class="resposta" data-motivo${editado(item) ? " hidden" : ""}>Por que responder: ${limpo(motivo)}</p>` : ""}
  ${item.responderam ? '<p class="resposta">Sua fala no fio</p>' : ""}${outro(item.acima, "acima")}
  ${item.responderam ? `<p class="resposta">${item.mencao_no_fio ? "Menção no mesmo fio" : "Resposta direta"}</p>` : ""}
  ${!item.responderam && item.resposta_a ? `<p class="resposta">Em resposta a @${limpo(item.resposta_a)}</p>` : ""}
  ${quem(item, ` · ${haQuanto(item.publicado_em)}`)}
  <p class="dele">${limpo(item.texto)}</p>
  ${midia(item)}${outro(item.citado, "citado")}
  <a class="ver" href="${limpo(item.link)}" target="_blank" rel="noopener noreferrer">Ver o post no X</a>
  </div>
  <div class="rodape"><div class="tipos">${Object.keys(item.rascunhos)
    .map((tipo) => aba(item, tipo))
    .join("")}<button class="nao" data-a="nao">Não serve</button></div>
  ${Object.keys(item.rascunhos)
    .map((tipo) => bloco(item, tipo))
    .join("")}
  </div></article>`;

function pedidos() {
  const cartaoPendente = (p) => `<div class="sem-alvo" data-pedido="${limpo(p.pedido)}" data-versao="${p.versao}">
    <strong>${NOMES[p.tipo]} · versão ${p.versao}</strong>
    ${p.truncado ? '<p class="ruim">Captura incompleta. O comentário pode ter continuação.</p>' : ""}
    <p class="texto">${limpo(p.texto)}</p></div>`;
  if (!pendentes.length) return "";
  return `<section id="sem-alvo"><h2>Aguardando identificar o comentário</h2>
    <p class="como">Seus pedidos · somente leitura. Falta confirmar o post ou comentário exato no X.</p>
    ${pendentes.map(cartaoPendente).join("")}</section>`;
}
function limparPedidos() {
  pendentes = [];
  $("#sem-alvo")?.remove();
}
function repintarPedidos() {
  $("#sem-alvo")?.remove();
  $("#app").insertAdjacentHTML("beforeend", pedidos());
}
function pintar() {
  const quebrado = falha ? '<p class="nada ruim">Não consegui ler os rascunhos.</p>' : "";
  const vazio = itens.length || pendentes.length || falha ? "" : '<p class="nada">Nada para responder agora.</p>';
  const lista = listaDeRespostas(itens, cartao, $("#demais-sugestoes")?.open, memoria);
  const app = $("#app");
  const voltar = guardarLugar(app);
  app.innerHTML = quebrado + vazio + lista + pedidos();
  voltar(voltarPara);
  voltarPara = undefined;
  $(".abas b").textContent = itens.length || "";
}
function verTipo(botao) {
  const artigo = botao.closest("article");
  const { ver } = botao.dataset;
  tipoEscolhido.set(artigo.dataset.id, ver);
  for (const aba of artigo.querySelectorAll("[data-ver]")) aba.setAttribute("aria-pressed", aba.dataset.ver === ver);
  for (const caixa of artigo.querySelectorAll(".rascunho")) caixa.hidden = caixa.dataset.tipo !== ver;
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
  const vez = ++leitura;
  const lido = await fetch("responder.json", { cache: "no-store" })
    .then((r) => (r.ok ? r.json() : null))
    .catch(() => null);
  if (vez !== leitura || document.hidden) return;
  if (!lido) {
    voltarPara = undefined;
    limparPedidos();
    avisar("Sem resposta do servidor. A lista pode estar velha.");
    return;
  }
  pendentes = lido.pendentes ?? [];
  if (document.activeElement?.tagName === "TEXTAREA") {
    repintarPedidos();
    return;
  }
  ({ itens, falha } = lido);
  pintar();
  if (lido.aviso) lembrar("aviso-responder", lido.aviso.quando);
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
  voltarPara = id;
  anotar({ id, o_que: "desfazer" });
}
const deQuem = (alvo) => itens.find((item) => item.id === alvo.closest("article").dataset.id);

$("#app")?.addEventListener?.("click", (e) => {
  const aba = e.target.closest("[data-ver]");
  if (aba) verTipo(aba);
});
document.addEventListener("input", (e) => {
  const caixa = e.target.closest(".rascunho");
  if (!caixa) return;
  const item = deQuem(caixa);
  const { tipo } = caixa.dataset;
  escrito.set(`${item.id}:${tipo}`, e.target.value);
  const motivo = $("[data-motivo]", caixa.closest("article"));
  if (motivo) motivo.hidden = editado(item);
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
  if (e.target.closest('.abrir, .nao, [data-a="postei"], [data-a="desfazer"]')) document.activeElement?.blur();
  const abrir = e.target.closest(".abrir");
  const botaoCopiar = e.target.closest(".copiar");
  if (abrir) abrirNoX(abrir, e);
  else if (botaoCopiar) copiar(botaoCopiar);
  else if (e.target.closest('[data-a="postei"]')) {
    postei(deQuem(e.target).id, e.target.closest(".rascunho").dataset.tipo);
  } else if (e.target.closest('[data-a="desfazer"]')) {
    desfazer(e.target.dataset.id);
  } else if (e.target.closest('[data-a="nao"]')) anotar({ id: deQuem(e.target).id, o_que: "nao_serve" });
});
document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    leitura++;
    limparPedidos();
  } else ler();
});
setInterval(() => {
  if (!document.hidden && navigator.onLine) ler();
}, DE_NOVO);
acompanharTeclado();
await ler();
