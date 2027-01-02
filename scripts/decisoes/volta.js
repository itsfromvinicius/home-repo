"use strict";

(() => {
  const doc = globalThis.document;

  async function mandar(caixa, botao) {
    const situacao = caixa.querySelector(".resposta");
    const campo = caixa.querySelector("textarea");
    const resposta = botao.dataset.resposta;
    const texto = resposta === "ajuste" ? campo.value : "";
    caixa.dataset.confirmada ??= situacao.textContent;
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
      caixa.dataset.confirmada = lido.frase;
      caixa.querySelector('[data-resposta="bom"]').setAttribute("aria-pressed", String(lido.resposta === "bom"));
      if (lido.resposta === "bom") campo.value = "";
      abrirAjuste(caixa, false);
      guardarRespondida(caixa);
    } catch (erro) {
      situacao.textContent = fraseDaFalha(erro, caixa.dataset.confirmada);
    } finally {
      botao.disabled = false;
    }
  }

  function fraseDaFalha(erro, confirmada) {
    const semRede = erro instanceof TypeError || erro.name === "TimeoutError" || erro instanceof SyntaxError;
    const motivo = semRede ? "Sem conexão com a máquina; toque de novo." : erro.message;
    return "Não confirmei. " + motivo + (confirmada ? " Última resposta confirmada: " + confirmada : "");
  }

  function guardarRespondida(caixa) {
    const respondidas = doc.querySelector("#respondidas");
    if (respondidas.contains(caixa)) return;
    respondidas.querySelector("ul").append(caixa.closest("li"));
    respondidas.hidden = false;
    respondidas.querySelector("summary span").textContent = respondidas.querySelectorAll("li").length;
    contarFaltam(doc.querySelectorAll("#pronto li").length);
  }

  function contarFaltam(faltam) {
    const atalho = doc.querySelector('.numero-pronto[href="#pronto"]');
    atalho.querySelector("b").textContent = faltam;
    atalho.lastChild.textContent = faltam === 1 ? " entrega para testar" : " entregas para testar";
    const limpa = doc.querySelector("#respondidas").dataset.limpa;
    if (!faltam && limpa) doc.querySelector("h1").textContent = limpa;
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
