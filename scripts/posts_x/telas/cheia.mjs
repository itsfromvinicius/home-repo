import { $, S, ehVideo, limpo, post } from "./nucleo.mjs";
import { abrir, fecharFolha, refolha } from "./folhas.mjs";
import { pontosDe } from "./post.mjs";

const { document } = globalThis;
const MAIOR = 6;
const PASSO = 1.5;
const DOIS_TOQUES = 280;
const PERTO = 2.5;
const vista = { id: null, parte: 0, anotando: false, zoom: 1, base: 0 };
let espera, pinca, arrasto, arrastou, pequeno;
let ampliou = 0;

function esquecerToque() {
  clearTimeout(espera);
  espera = null;
}
const midia = () => $("#folha .rolo img, #folha .rolo video");
const BARRA = `<button data-a="zoomCheia" data-vezes="${1 / PASSO}" aria-label="Diminuir">−</button><button data-a="zoomCheia" data-vezes="${PASSO}" aria-label="Aumentar">+</button>`;
const SAIR = '<button data-a="fechar" aria-label="Fechar" autofocus>✕</button>';
const filmeCheio = (url, nome) => `<video controls playsinline src="${limpo(url)}" aria-label="Vídeo ${nome}"></video>`;
function imagemCheia(p, url, nome) {
  const [acao, dica] = vista.anotando ? ["anotar", "Anotar neste ponto"] : ["tocarCheia", "Fechar a tela cheia"];
  return `<button class="quadro anotavel" data-a="${acao}" data-id="${limpo(p.id)}" data-onde="i${vista.parte}" aria-label="${dica}"><img src="${limpo(url)}" alt="Imagem ${nome}" draggable="false">${pontosDe(p, vista.parte)}</button>`;
}
const anotarNela = () =>
  `<button data-a="anotarNaCheia" aria-pressed="${vista.anotando}">${vista.anotando ? "Toque no ponto" : "Anotar"}</button>`;
function folhaCheia() {
  Object.assign(vista, { zoom: 1, base: 0 });
  const p = post(vista.id);
  const url = p?.partes[vista.parte]?.imagem;
  if (!url)
    return '<div class="cabeca"><h2>A imagem mudou</h2><button class="volta" data-a="fechar">Fechar</button></div>';
  const nome = `da parte ${vista.parte + 1}`;
  const [dentro, anotar] = ehVideo(url) ? [filmeCheio(url, nome), ""] : [imagemCheia(p, url, nome), anotarNela()];
  return `<div class="rolo" data-a="fundoCheia">${dentro}</div><div class="barra-cheia">${BARRA}${anotar}${SAIR}</div>`;
}

function aproximar(zoom, x, y) {
  const alvo = midia();
  const rolo = $("#folha .rolo");
  if (!alvo) return;
  const antes = alvo.getBoundingClientRect();
  if (!antes.width) return;
  if (vista.zoom === 1) vista.base = antes.width;
  const lugar = rolo.getBoundingClientRect();
  const cx = x ?? lugar.left + lugar.width / 2;
  const cy = y ?? lugar.top + lugar.height / 2;
  vista.zoom = Math.min(MAIOR, Math.max(1, zoom));
  const perto = vista.zoom > 1;
  alvo.classList.toggle("perto", perto);
  alvo.style.width = perto ? `${vista.base * vista.zoom}px` : "";
  const depois = alvo.getBoundingClientRect();
  const vezes = depois.width / antes.width;
  rolo.scrollLeft += depois.left + (cx - antes.left) * vezes - cx;
  rolo.scrollTop += depois.top + (cy - antes.top) * vezes - cy;
}

function continuarFilme(tocando) {
  const filme = $("#folha .rolo video");
  if (!filme || !pequeno) return;
  filme.currentTime = pequeno.currentTime;
  if (tocando) filme.play().catch(() => {});
}
function abrirCheia(id, parte) {
  S.foco = id;
  Object.assign(vista, { id, parte: Number(parte), anotando: false });
  pequeno = $("video", document.querySelectorAll(".papel article")[vista.parte]);
  const tocando = pequeno && !pequeno.paused;
  pequeno?.pause();
  abrir(folhaCheia);
  continuarFilme(tocando);
}

export const ACOES_CHEIA = {
  ampliar({ id, onde }) {
    abrirCheia(id, onde.slice(1));
  },
  tocarCheia({ detalhe, clientX, clientY }) {
    const segundo = espera;
    esquecerToque();
    if (arrastou || Date.now() - ampliou < DOIS_TOQUES) return;
    if (!detalhe) {
      fecharFolha();
      return;
    }
    if (segundo) {
      ampliou = Date.now();
      aproximar(vista.zoom > 1 ? 1 : PERTO, clientX, clientY);
      return;
    }
    espera = setTimeout(fecharFolha, DOIS_TOQUES);
  },
  fundoCheia() {
    if (!arrastou && !vista.anotando) fecharFolha();
  },
  zoomCheia({ vezes }) {
    esquecerToque();
    aproximar(vista.zoom * Number(vezes));
  },
  anotarNaCheia() {
    esquecerToque();
    vista.anotando = !vista.anotando;
    refolha();
  },
};

const noRolo = (e) => e.target.closest?.("#folha .rolo");
const distancia = ([a, b]) => Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);
$("#folha").addEventListener(
  "touchstart",
  (e) => {
    if (e.touches.length !== 2 || !noRolo(e)) return;
    esquecerToque();
    pinca = { d: distancia([...e.touches]), zoom: vista.zoom };
  },
  { passive: true },
);
$("#folha").addEventListener(
  "touchmove",
  (e) => {
    if (!pinca || e.touches.length !== 2) return;
    e.preventDefault();
    const [a, b] = e.touches;
    aproximar((pinca.zoom * distancia([a, b])) / pinca.d, (a.clientX + b.clientX) / 2, (a.clientY + b.clientY) / 2);
  },
  { passive: false },
);
$("#folha").addEventListener("touchend", (e) => {
  if (e.touches.length < 2) pinca = null;
});
$("#folha").addEventListener(
  "wheel",
  (e) => {
    if (!e.ctrlKey || !noRolo(e)) return;
    e.preventDefault();
    aproximar(vista.zoom * Math.exp(-e.deltaY / 100), e.clientX, e.clientY);
  },
  { passive: false },
);

$("#folha").addEventListener("pointerdown", (e) => {
  arrastou = false;
  if (e.pointerType === "mouse" && noRolo(e) && vista.zoom > 1) arrasto = { x: e.clientX, y: e.clientY };
});
document.addEventListener("pointermove", (e) => {
  if (!arrasto) return;
  if (!arrastou && Math.hypot(e.clientX - arrasto.x, e.clientY - arrasto.y) < 5) return;
  arrastou = true;
  $("#folha .rolo")?.scrollBy(arrasto.x - e.clientX, arrasto.y - e.clientY);
  arrasto = { x: e.clientX, y: e.clientY };
});
document.addEventListener("pointerup", () => {
  arrasto = null;
});
$("#folha").addEventListener("close", () => {
  esquecerToque();
  ampliou = 0;
  const filme = $("#folha .rolo video");
  if (!filme) return;
  filme.pause();
  if (pequeno && filme.currentTime) pequeno.currentTime = filme.currentTime;
  pequeno = null;
});
