const assert = require("node:assert/strict");
const { test } = require("node:test");

const TOPO_DO_APP = 44;
const ALTURA = 500;

function tela(titulo, ids) {
  const app = { scrollTop: 0, getBoundingClientRect: () => ({ top: TOPO_DO_APP, bottom: TOPO_DO_APP + ALTURA }) };
  const pagina = (id, n) => {
    const ler = { scrollTop: 0 };
    return {
      dataset: { id },
      ler,
      querySelector: () => ler,
      getClientRects: () => [1],
      getBoundingClientRect: () => {
        const top = TOPO_DO_APP + titulo + n * ALTURA - app.scrollTop;
        return { top, bottom: top + ALTURA };
      },
    };
  };
  app.pintar = (novos) => {
    app.paginas = novos.map(pagina);
    app.scrollTop = 0;
  };
  app.querySelectorAll = () => app.paginas;
  app.pintar(ids);
  return app;
}

test("o mesmo post volta na altura em que estava, e o vizinho ou o pedido, no topo", async () => {
  const { guardarLugar } = await import("./responder-paginas.mjs");
  const reler = (rolado, novos, pedido) => {
    const app = tela(44, ["1", "2", "3"]);
    app.scrollTop = rolado;
    for (const pagina of app.paginas) pagina.ler.scrollTop = 70;
    const voltar = guardarLugar(app);
    app.pintar(novos);
    voltar(pedido);
    return [app.scrollTop, app.paginas.map((pagina) => pagina.ler.scrollTop)];
  };
  assert.deepEqual(reler(0, ["1", "2", "3"]), [0, [70, 0, 0]]);
  assert.deepEqual(reler(44, ["1", "2", "3"]), [44, [70, 0, 0]]);
  assert.deepEqual(reler(544, ["0", "1", "2", "3"]), [1044, [0, 0, 70, 0]]);
  assert.deepEqual(reler(0, ["2", "3"]), [44, [0, 0]]);
  assert.deepEqual(reler(0, ["1", "2", "3"], "3"), [1044, [0, 0, 0]]);
});
