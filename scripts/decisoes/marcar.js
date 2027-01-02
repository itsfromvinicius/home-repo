"use strict";

(() => {
  const { criar } = globalThis.visual;
  let marca = { chave: "", ligada: false, nomes: new Set() };
  let pintar = () => {};

  function combina(d) {
    return !d.pagina && !d.tipo && !d.destrava && d.opcoes.length > 1 && !d.opcoes.some((o) => o.confirma);
  }

  function marcadas(d) {
    return d.opcoes.map((o) => o.nome).filter((nome) => marca.nomes.has(nome));
  }

  function soltar() {
    marca = { chave: "", ligada: false, nomes: new Set() };
    pintar = () => {};
  }

  function pintarBotoes(d, { caixa, linha, mandar, chaveador }) {
    for (const botao of caixa.querySelectorAll("[data-opcao]")) {
      if (marca.ligada) botao.setAttribute("aria-pressed", String(marca.nomes.has(botao.dataset.opcao)));
      else botao.removeAttribute("aria-pressed");
    }
    const quantas = marcadas(d).length;
    linha.querySelector("[data-so-texto]").hidden = marca.ligada;
    mandar.hidden = !marca.ligada;
    mandar.disabled = quantas < 2;
    mandar.textContent = quantas < 2 ? "Marque duas ou mais" : "Enviar as " + quantas + " marcadas";
    chaveador.textContent = marca.ligada ? "Marcar só uma" : "Marcar várias";
  }

  function montar(d, caixa, linha, { trocando, atalho, enviar }) {
    const chave = d.id + " " + trocando;
    if (marca.chave !== chave) marca = { chave, ligada: false, nomes: new Set(d.marcadas) };
    pintar = () => {};
    if (!combina(d)) {
      marca.ligada = false;
      return;
    }
    const mandar = criar("button", "", "enviar-marcadas");
    mandar.type = "button";
    mandar.addEventListener("click", () => enviar(marcadas(d)));
    const chaveador = atalho("", "", () => {
      marca.ligada = !marca.ligada;
      pintar();
    });
    linha.before(mandar);
    linha.append(chaveador);
    pintar = () => pintarBotoes(d, { caixa, linha, mandar, chaveador });
    pintar();
  }

  function tocar(nome) {
    if (!marca.ligada) return false;
    if (!marca.nomes.delete(nome)) marca.nomes.add(nome);
    pintar();
    return true;
  }

  globalThis.marcas = { montar, soltar, tocar };
})();
