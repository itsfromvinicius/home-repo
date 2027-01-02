"use strict";

(() => {
  const doc = globalThis.document;

  async function mandar(caixa, botao) {
    const situacao = caixa.querySelector(".resposta");
    const campo = caixa.querySelector("textarea");
    const resposta = botao.dataset.resposta;
    const texto = resposta === "ajuste" ? campo.value : "";
    botao.disabled = true;
    situacao.textContent = "Enviando…";
    try {
      const volta = await fetch("/api/volta", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ entrega: Number(caixa.dataset.entrega), resposta, texto }),
        cache: "no-store",
        signal: AbortSignal.timeout(20000),
      });
      const lido = await volta.json();
      if (!volta.ok) throw new Error(lido.erro);
      situacao.textContent = lido.frase;
      caixa.querySelector('[data-resposta="bom"]').setAttribute("aria-pressed", String(lido.resposta === "bom"));
      if (lido.resposta === "bom") {
        campo.value = "";
        abrirAjuste(caixa, false);
      }
    } catch (erro) {
      const semRede = erro instanceof TypeError || erro.name === "TimeoutError" || erro instanceof SyntaxError;
      situacao.textContent = "Não confirmei. " + (semRede ? "Sem conexão com a máquina; toque de novo." : erro.message);
    } finally {
      botao.disabled = false;
    }
  }

  function abrirAjuste(caixa, aberto) {
    caixa.querySelector(".ajuste").hidden = !aberto;
    caixa.querySelector("[data-pedir]").setAttribute("aria-expanded", String(aberto));
    if (aberto) caixa.querySelector("textarea").focus();
  }

  doc.addEventListener("click", (evento) => {
    const botao = evento.target.closest(".entrega button");
    if (!botao) return;
    const caixa = botao.closest(".entrega");
    if (botao.dataset.resposta) mandar(caixa, botao);
    else abrirAjuste(caixa, caixa.querySelector(".ajuste").hidden);
  });
})();
