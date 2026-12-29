"use strict";

(() => {
  const doc = globalThis.document;
  const { criar } = globalThis.visual;
  const { envio, anotador } = globalThis;
  let pedido = 0;

  function botao(texto, id, fazer) {
    const feito = criar("button", texto);
    Object.assign(feito, { type: "button", id });
    feito.dataset.livre = "";
    feito.addEventListener("click", fazer);
    return feito;
  }

  const painel = criar("section");
  painel.id = "historico";
  painel.hidden = true;
  const busca = criar("input");
  Object.assign(busca, { type: "search", id: "historico-busca", placeholder: "Buscar" });
  busca.setAttribute("aria-label", "Buscar nos concluídos");
  const conta = criar("p", "", "historico-conta");
  conta.setAttribute("role", "status");
  const lista = criar("ul");

  function linha(item) {
    const feita = criar("li");
    feita.append(criar("span", item.situacao, "situacao"), criar("strong", item.titulo));
    feita.append(...item.detalhes.map((texto) => criar("p", texto)));
    return feita;
  }

  async function procurar() {
    const vez = ++pedido;
    let lido;
    try {
      lido = await envio.pedir("/api/historico?busca=" + encodeURIComponent(busca.value));
    } catch (erro) {
      if (vez === pedido) conta.textContent = "NÃO consegui ler: " + envio.motivo(erro);
      return;
    }
    if (vez !== pedido) return;
    const quantos = lido.itens.length;
    conta.textContent = quantos ? quantos + (quantos === 1 ? " item" : " itens") : "Nada encontrado";
    lista.replaceChildren(...lido.itens.map(linha));
  }

  function mostrar(sim) {
    painel.hidden = !sim;
    doc.body.classList.toggle("no-historico", sim);
    abrir.setAttribute("aria-expanded", String(sim));
  }

  function fechar() {
    mostrar(false);
    abrir.focus();
    globalThis.dispatchEvent(new Event("resize"));
  }

  const voltar = botao("← Voltar", "historico-voltar", fechar);
  const abrir = botao("Concluídos", "abrir-historico", () => {
    anotador.ligar(false);
    busca.value = "";
    mostrar(true);
    voltar.focus();
    procurar();
  });
  abrir.setAttribute("aria-expanded", "false");

  function semVoto(evento) {
    if (painel.hidden) return;
    evento.stopPropagation();
    if (evento.key === "Escape") fechar();
  }

  painel.append(voltar, criar("h2", "Concluídos"));
  painel.append(criar("p", "Dados de ensaio: nada aqui é real.", "historico-aviso"), busca, conta, lista);
  busca.addEventListener("input", procurar);
  globalThis.addEventListener("keydown", semVoto, true);
  doc.querySelector("header").prepend(abrir);
  doc.getElementById("slide").after(painel);
})();
