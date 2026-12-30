import { S, ehVideo, limpo, nomeDaImagem } from "./nucleo.mjs";
import { notasDe } from "./notas.mjs";

const MEIO = 50;
const RECORTE = 60;
const curto = (t) => (t.length > RECORTE ? `${t.slice(0, RECORTE - 1)}…` : t);
const linhas = (parte) => parte.texto.split("\n");
const lugar = (onde) => onde.slice(1).split("-").map(Number);

function noLugar(p, { alvo, onde, trecho }) {
  if (alvo === "geral") return false;
  const [i, k] = lugar(onde);
  const parte = p.partes[i];
  if (!parte) return false;
  return alvo === "imagem"
    ? nomeDaImagem(parte.imagem) === trecho
    : Boolean(linhas(parte)[k]?.includes(trecho.split("\n").at(-1)));
}
const bilhete = (p, n, antes = "") =>
  `<button class="bilhete" data-a="anotar" data-id="${limpo(p.id)}" data-uid="${limpo(n.uid)}">${antes}${limpo(n.comentario)}</button>`;
const citado = (n) => `<small>${n.alvo === "imagem" ? "na imagem de antes" : `“${limpo(curto(n.trecho))}”`}</small>`;

export function notasSoltas(p) {
  return notasDe(p.id)
    .filter((n) => !noLugar(p, n))
    .map((n) => bilhete(p, n, n.alvo === "geral" ? "<small>No post todo</small>" : citado(n)))
    .join("");
}

function comMarcas(texto, trechos) {
  const trecho = trechos.find((t) => texto.includes(t));
  if (!trecho) return limpo(texto);
  const i = texto.indexOf(trecho);
  return `${limpo(texto.slice(0, i))}<mark class="meu">${limpo(trecho)}</mark>${comMarcas(texto.slice(i + trecho.length), trechos)}`;
}
function linha(p, texto, onde, toca) {
  const novo = S.trocou?.id === p.id && texto && !S.trocou.antes.includes(texto);
  const notas = toca ? notasDe(p.id).filter((n) => n.onde === onde && noLugar(p, n)) : [];
  const dentro = comMarcas(
    texto,
    notas.map((n) => n.trecho.split("\n").at(-1)),
  );
  const pintada = novo ? `<mark>${dentro}</mark>` : dentro;
  if (!texto.trim()) return '<i class="vao"></i>';
  if (!toca) return `<span class="linha">${pintada}</span>`;
  const bilhetes = notas.map((n) => bilhete(p, n, n.trecho === texto ? "" : citado(n))).join("");
  return `<span class="linha" role="button" tabindex="0" data-a="anotar" data-id="${limpo(p.id)}" data-onde="${onde}">${pintada}</span>${bilhetes}`;
}
const notasNaImagem = (p, i) => notasDe(p.id).filter((n) => n.onde === `i${i}` && noLugar(p, n));
export const pontosDe = (p, i) =>
  notasNaImagem(p, i)
    .map((n, k) => `<i style="left:${Number(n.x)}%;top:${Number(n.y)}%">${k + 1}</i>`)
    .join("");
function imagem(p, url, i, toca) {
  if (!url) return "";
  const cheia = toca
    ? `data-id="${limpo(p.id)}" data-a="ampliar" data-onde="i${i}" aria-label="Abrir ${ehVideo(url) ? "o vídeo" : "a imagem"} da parte ${i + 1} em tela cheia"`
    : "";
  if (ehVideo(url))
    return `<video class="filme" controls playsinline preload="metadata" src="${limpo(url)}" aria-label="Vídeo da parte ${i + 1}"></video>${toca ? `<button class="ver-cheia" ${cheia}>Tela cheia</button>` : ""}`;
  const img = `<img src="${limpo(url)}" alt="Imagem da parte ${i + 1}">`;
  if (!toca) return `<span class="midia">${img}</span>`;
  const notas = notasNaImagem(p, i);
  return `<button class="midia anotavel" ${cheia}>${img}${pontosDe(p, i)}</button>${notas.map((n, k) => bilhete(p, n, `<small>Ponto ${k + 1}</small>`)).join("")}`;
}
export function xPost(p, toca = false) {
  const total = p.partes.length;
  const parte = (t, i) => `<article class="${i < total - 1 ? "segue" : ""}">
    <span class="foto" aria-hidden="true">V</span><div><p class="quem"><b>Vinicius</b> @fromvinicius</p>
    ${total > 1 ? `<span class="contador">${i + 1} de ${total}</span>` : ""}
    <div class="texto">${linhas(t)
      .map((l, k) => linha(p, l, `t${i}-${k}`, toca))
      .join("\n")}</div>${imagem(p, t.imagem, i, toca)}</div></article>`;
  const comparar = S.dados?.posts?.includes(p)
    ? `<button class="ver-escrita" data-escrita="${limpo(p.id)}" data-versao="${p.versao}">${p.anterior ? "Ver o que mudou" : "Ver a escrita"}</button>`
    : "";
  return `<div class="x">${p.partes.map(parte).join("")}</div>${comparar}`;
}

export function pontoDe(p, { onde, trecho, x, y }) {
  const base = { uid: null, versao: p.versao };
  if (!onde) return { ...base, onde: "", alvo: "geral", trecho: null };
  const [i, k] = lugar(onde);
  if (onde[0] === "i")
    return { ...base, onde, alvo: "imagem", trecho: nomeDaImagem(p.partes[i].imagem), x: x ?? MEIO, y: y ?? MEIO };
  return { ...base, onde, alvo: "texto", trecho: trecho ?? linhas(p.partes[i])[k] };
}
export const notaDaLinha = (p, { onde, trecho, alvo }) =>
  alvo === "texto" ? notasDe(p.id).find((n) => n.onde === onde && n.trecho === trecho) : null;
