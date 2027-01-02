const { document, visualViewport } = globalThis;
const TECLADO = 150;

const visiveis = (app) =>
  [...app.querySelectorAll("article[data-id], #sem-alvo")].filter((p) => p.getClientRects().length);
const idDe = (pagina) => pagina.dataset.id ?? pagina.id;
const leituraDe = (pagina) => pagina.querySelector(".ler") ?? pagina;

function noMeio(paginas, app) {
  const caixa = app.getBoundingClientRect();
  const meio = (caixa.top + caixa.bottom) / 2;
  return paginas.find((p) => p.getBoundingClientRect().top <= meio && p.getBoundingClientRect().bottom > meio);
}
const recuo = (app, pagina) => pagina.getBoundingClientRect().top - app.getBoundingClientRect().top;
function mostrar(app, pagina, antes = 0) {
  app.scrollTop += recuo(app, pagina) - antes;
}
export function guardarLugar(app) {
  if (!app.querySelectorAll) return () => {};
  const antes = visiveis(app);
  const atual = noMeio(antes, app);
  const ids = antes.map(idDe);
  const i = antes.indexOf(atual);
  const lido = atual && leituraDe(atual).scrollTop;
  const recuado = atual && recuo(app, atual);
  return (pedido) => {
    const agora = new Map(visiveis(app).map((p) => [idDe(p), p]));
    const vizinhos = i < 0 ? [] : [...ids.slice(i), ...ids.slice(0, i).reverse()];
    const id = [pedido, ...vizinhos].find((um) => agora.has(um));
    if (!id) return;
    const mesma = id === ids[i];
    mostrar(app, agora.get(id), mesma ? recuado : 0);
    if (mesma) leituraDe(agora.get(id)).scrollTop = lido;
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
