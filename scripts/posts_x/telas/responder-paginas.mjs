const { document, visualViewport } = globalThis;
const TECLADO = 150;

const visiveis = (app) => [...app.querySelectorAll("article[data-id]")].filter((a) => a.getClientRects().length);

function noMeio(artigos, app) {
  const caixa = app.getBoundingClientRect();
  const meio = (caixa.top + caixa.bottom) / 2;
  return artigos.find((a) => a.getBoundingClientRect().top <= meio && a.getBoundingClientRect().bottom > meio);
}
function mostrar(app, artigo) {
  app.scrollTop += artigo.getBoundingClientRect().top - app.getBoundingClientRect().top;
}
export function guardarLugar(app) {
  if (!app.querySelectorAll) return () => {};
  const antes = visiveis(app);
  const atual = noMeio(antes, app);
  const ids = antes.map((a) => a.dataset.id);
  const lido = atual?.querySelector(".ler").scrollTop;
  return (pedido) => {
    const agora = new Map(visiveis(app).map((a) => [a.dataset.id, a]));
    const i = ids.indexOf(atual?.dataset.id);
    const vizinhos = i < 0 ? [] : [...ids.slice(i), ...ids.slice(0, i).reverse()];
    const id = [pedido, ...vizinhos].find((um) => agora.has(um));
    if (!id) return;
    mostrar(app, agora.get(id));
    if (id === atual?.dataset.id) agora.get(id).querySelector(".ler").scrollTop = lido;
  };
}
export function acompanharTeclado() {
  if (!visualViewport) return;
  let inteira = visualViewport.height;
  visualViewport.addEventListener("resize", () => {
    inteira = Math.max(inteira, visualViewport.height);
    const campo = document.activeElement?.tagName === "TEXTAREA" ? document.activeElement : null;
    const aberto = Boolean(campo) && inteira - visualViewport.height > TECLADO;
    document.body.classList.toggle("teclado", aberto);
    document.body.style.height = aberto ? `${visualViewport.height}px` : "";
    if (!aberto) return;
    globalThis.scrollTo(0, 0);
    mostrar(campo.closest("#app"), campo.closest("article"));
  });
}
