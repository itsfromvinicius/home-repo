import { $ } from "./nucleo.mjs";

const { document } = globalThis;
const POR_CENTO = 100;
const ESPERA = 250;
let relogio;

export function pontoDoToque(e, alvo) {
  if (!e.detail || !alvo.matches(".anotavel")) return {};
  const r = $("img", alvo).getBoundingClientRect();
  const ponto = (v, inicio, tamanho) =>
    Math.min(POR_CENTO, Math.max(0, Math.round(((v - inicio) / tamanho) * POR_CENTO)));
  return { x: ponto(e.clientX, r.left, r.width), y: ponto(e.clientY, r.top, r.height) };
}

function pedacoEm(texto, marcado) {
  const pedaco = document.createRange();
  pedaco.selectNodeContents(texto);
  if (marcado.compareBoundaryPoints(globalThis.Range.START_TO_START, pedaco) > 0)
    pedaco.setStart(marcado.startContainer, marcado.startOffset);
  if (marcado.compareBoundaryPoints(globalThis.Range.END_TO_END, pedaco) < 0)
    pedaco.setEnd(marcado.endContainer, marcado.endOffset);
  const copia = pedaco.cloneContents();
  copia.querySelectorAll(".bilhete").forEach((b) => b.remove());
  return copia.textContent.trim();
}
export function trechoMarcado() {
  const selecao = document.getSelection();
  if (!selecao?.rangeCount || selecao.isCollapsed) return null;
  const marcado = selecao.getRangeAt(0);
  const textos = [...document.querySelectorAll(".papel .x .texto")].filter((t) => marcado.intersectsNode(t));
  const trecho = textos
    .map((t) => pedacoEm(t, marcado))
    .filter(Boolean)
    .join("\n");
  const tocadas = [...document.querySelectorAll(".papel .x .linha[data-a]")].filter((l) => marcado.intersectsNode(l));
  const fim = trecho.split("\n").at(-1);
  const linha = tocadas.findLast((l) => l.textContent.includes(fim));
  return trecho && linha ? { id: linha.dataset.id, onde: linha.dataset.onde, trecho } : null;
}

function mostrar() {
  const b = $("#marcado");
  const marcado = trechoMarcado();
  b.hidden = !marcado;
  if (marcado) Object.assign(b.dataset, marcado);
}
export function esquecerMarcado() {
  document.getSelection()?.removeAllRanges();
  $("#marcado").hidden = true;
}
document.addEventListener("selectionchange", () => {
  clearTimeout(relogio);
  relogio = setTimeout(mostrar, ESPERA);
});
