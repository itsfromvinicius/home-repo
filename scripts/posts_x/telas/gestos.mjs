import { $, pendentes } from "./nucleo.mjs";
import { folhaAberta } from "./folhas.mjs";
import { trechoMarcado } from "./selecao.mjs";

const { document } = globalThis;
const LADOS = { ArrowLeft: -1, ArrowRight: 1 };
const ocupado = (e) => folhaAberta() || $("#app").inert || e.target.closest("input, textarea, select, video");
const comTecla = (e) => e.altKey || e.ctrlKey || e.metaKey;

export function ligarGestos(andar) {
  let toque;
  document.addEventListener(
    "touchstart",
    (e) => {
      toque = !e.target.closest("video") &&
        e.target.closest(".papel") && { x: e.touches[0].clientX, y: e.touches[0].clientY };
    },
    { passive: true },
  );
  document.addEventListener(
    "touchend",
    (e) => {
      if (!toque || trechoMarcado() || pendentes().length < 2) return;
      const { clientX, clientY } = e.changedTouches[0];
      const x = clientX - toque.x;
      if (Math.abs(x) > 60 && Math.abs(x) > 2 * Math.abs(clientY - toque.y)) andar(x < 0 ? 1 : -1);
    },
    { passive: true },
  );

  document.addEventListener("keydown", (e) => {
    if (["Enter", " "].includes(e.key) && e.target.matches(".linha[data-a]")) {
      e.preventDefault();
      e.target.click();
      return;
    }
    if (!LADOS[e.key] || comTecla(e) || ocupado(e) || !pendentes().length) return;
    e.preventDefault();
    andar(LADOS[e.key]);
  });
}
