import { $, limpo, lembrar } from './nucleo.mjs';

const { document, navigator } = globalThis;
const NOMES = { reply: 'Reply', quote: 'Quote' };
const DE_NOVO = 60e3;
const escrito = new Map();
let itens = [];
let falha = false;

function haQuanto(iso) {
  const minutos = Math.max(0, Math.floor((Date.now() - Date.parse(iso)) / 60e3));
  return minutos < 60 ? `há ${minutos} min` : `há ${Math.floor(minutos / 60)} h`;
}
const textoDe = (item, tipo) => escrito.get(`${item.id}:${tipo}`) ?? item.rascunhos[tipo];
function endereco(item, tipo) {
  const texto = encodeURIComponent(textoDe(item, tipo));
  if (tipo === 'reply') return `https://x.com/intent/post?in_reply_to=${encodeURIComponent(item.id)}&text=${texto}`;
  return `https://x.com/intent/post?text=${texto}&url=${encodeURIComponent(item.link)}`;
}
const ABERTO = '<p class="aberto"><span>Aberto no X</span><button data-a="postei">Postei</button></p>';
const bloco = (item, tipo) => `<div class="rascunho" data-tipo="${tipo}">
  <label><span class="selo">${NOMES[tipo]}</span><textarea rows="3" maxlength="280">${limpo(textoDe(item, tipo))}</textarea></label>
  <a class="abrir" href="${limpo(endereco(item, tipo))}" target="_blank" rel="noopener noreferrer">Abrir o ${NOMES[tipo].toLowerCase()} no X</a>${item.abertos.includes(tipo) ? ABERTO : ''}</div>`;
const foto = (nome, classe) => `<img class="${classe}" src="responder/img/${limpo(nome)}" alt="">`;
const midia = post => {
  const capas = post.imagens.map(nome => foto(nome, 'anexo')).join('');
  const video = post.video ? `<span class="video">${foto(post.video, 'anexo')}<b>▶ Vídeo</b></span>` : '';
  return capas || video ? `<div class="midia" data-n="${post.imagens.length + (post.video ? 1 : 0)}">${capas}${video}</div>` : '';
};
const quem = (post, depois = '') => `<p class="quem">${post.foto ? foto(post.foto, 'rosto') : ''}<span>${post.nome ? `<b>${limpo(post.nome)}</b> ` : ''}<span class="arroba">@${limpo(post.autor)}</span>${depois}</span></p>`;
const outro = (post, classe) => post ? `<div class="${classe}">${quem(post)}<p class="texto">${limpo(post.texto)}</p>${midia(post)}</div>` : '';
const cartao = item => `<article data-id="${limpo(item.id)}">
  ${outro(item.acima, 'acima')}
  ${item.resposta_a ? `<p class="resposta">Em resposta a @${limpo(item.resposta_a)}</p>` : ''}
  ${quem(item, ` · ${haQuanto(item.publicado_em)}`)}
  <p class="dele">${limpo(item.texto)}</p>
  ${midia(item)}${outro(item.citado, 'citado')}
  <a class="ver" href="${limpo(item.link)}" target="_blank" rel="noopener noreferrer">Ver o post no X</a>
  ${Object.keys(item.rascunhos).map(tipo => bloco(item, tipo)).join('')}
  <button class="nao" data-a="nao">Não serve</button></article>`;

function pintar() {
  const quebrado = falha ? '<p class="nada ruim">Não consegui ler os rascunhos.</p>' : '';
  const vazio = itens.length || falha ? '' : '<p class="nada">Nada para responder agora.</p>';
  $('#app').innerHTML = quebrado + vazio + itens.map(cartao).join('');
  $('.abas b').textContent = itens.length || '';
}
function avisar(texto) {
  $('#aviso').textContent = texto;
  $('#aviso').hidden = false;
  setTimeout(() => { $('#aviso').hidden = true; }, 7e3);
}
async function ler() {
  const resposta = await fetch('responder.json', { cache: 'no-store' }).catch(() => null);
  if (!resposta?.ok) { avisar('Sem resposta do servidor. A lista pode estar velha.'); return; }
  const lido = await resposta.json();
  if (lido.aviso) lembrar('aviso-responder', lido.aviso.quando);
  if (document.activeElement?.tagName === 'TEXTAREA') return;
  ({ itens, falha } = lido);
  pintar();
}
async function anotar(corpo) {
  const resposta = await fetch('responder', {
    method: 'POST', keepalive: true, headers: { 'Content-Type': 'application/json', 'X-Na-Mao': '1' }, body: JSON.stringify(corpo),
  }).catch(() => null);
  if (!resposta?.ok) avisar('Não consegui anotar este toque.');
  await ler();
}
const deQuem = alvo => itens.find(item => item.id === alvo.closest('article').dataset.id);

document.addEventListener('input', e => {
  const caixa = e.target.closest('.rascunho');
  if (!caixa) return;
  const item = deQuem(caixa);
  const { tipo } = caixa.dataset;
  escrito.set(`${item.id}:${tipo}`, e.target.value);
  $('.abrir', caixa).href = endereco(item, tipo);
});
document.addEventListener('click', e => {
  if (e.target.closest('.abrir, .nao, [data-a="postei"]')) document.activeElement?.blur();
  const abrir = e.target.closest('.abrir');
  if (abrir) {
    const { tipo } = abrir.parentElement.dataset;
    const item = deQuem(abrir);
    const texto = textoDe(item, tipo);
    if (!texto.trim()) { e.preventDefault(); avisar('Escreva algo antes de abrir o X.'); return; }
    setTimeout(() => anotar({ id: item.id, o_que: 'usei', tipo, texto }), 0);
  } else if (e.target.closest('[data-a="postei"]')) {
    anotar({ id: deQuem(e.target).id, o_que: 'postei', tipo: e.target.closest('.rascunho').dataset.tipo });
  } else if (e.target.closest('[data-a="nao"]')) anotar({ id: deQuem(e.target).id, o_que: 'nao_serve' });
});
document.addEventListener('visibilitychange', () => { if (!document.hidden) ler(); });
setInterval(() => { if (!document.hidden && navigator.onLine) ler(); }, DE_NOVO);
await ler();
