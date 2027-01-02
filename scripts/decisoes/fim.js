"use strict";

(() => {
  const { criar } = globalThis.visual;
  const { envio, notas, recibo, anotador } = globalThis;
  const ENCERRADA = "decisoes-encerrada";
  const VOLTA_MS = 1500;

  function botao(texto, classe, fazer) {
    const feito = criar("button", texto, classe);
    feito.type = "button";
    feito.dataset.livre = "";
    feito.addEventListener("click", () => fazer(feito));
    return feito;
  }

  function rodadaDe(respostas, lista) {
    return JSON.stringify([
      respostas.map((r) => [r.id, r.quando || ""]),
      lista.map((n) => [n.evento, n.texto, n.quantas]),
    ]);
  }

  async function encerrar(onde, conversa) {
    anotador.fechar();
    await envio.tentar();
    await envio.quieta();
    if (envio.fila().length) throw new Error("há coisa sua ainda não enviada");
    if (conversa)
      await envio.pedir("/api/conversa", {
        evento: onde.evento,
        texto: "",
        encerra: true,
        assunto: "Fim das decisões",
      });
  }

  function sair(volta) {
    if (volta) globalThis.location.assign(volta);
  }

  function botaoDeEncerrar({ respostas, lista, volta, conversa, falhar }) {
    const rodada = rodadaDe(respostas, lista);
    const jaFoi = envio.guardado(ENCERRADA) === rodada;
    if (jaFoi)
      return volta
        ? botao("Voltar para a sua página", "opcao encerrar", () => sair(volta))
        : criar("p", "Encerrada ✓ Pode fechar.", "encerrada");
    const onde = { evento: envio.novoEvento() };
    return botao("Encerrar", "opcao encerrar recomendada", async (feito) => {
      feito.disabled = true;
      feito.textContent = "Salvando";
      try {
        await encerrar(onde, conversa);
      } catch (erro) {
        feito.disabled = false;
        feito.textContent = "Encerrar";
        falhar("NÃO encerrei: " + envio.motivo(erro) + ". Toque de novo.");
        return;
      }
      envio.guardado(ENCERRADA, rodada);
      falhar("");
      feito.textContent = volta ? "Encerrada ✓ Voltando" : "Encerrada ✓ Pode fechar";
      setTimeout(() => sair(volta), VOLTA_MS);
    });
  }

  function secao(titulo, linhas) {
    if (!linhas.length) return [];
    const lista = criar("ul");
    lista.append(...linhas);
    return [criar("h2", titulo), lista];
  }

  function atalhoDoPainel() {
    const feito = criar("a", "Painel da volta", "opcao");
    feito.href = "/volta";
    feito.dataset.livre = "";
    return feito;
  }

  const liberadas = new Set();
  let verGuardadas = false;

  function fila({ faltam, guardadas, teto }, depois) {
    if (verGuardadas)
      for (const { id } of guardadas) {
        liberadas.add(id);
        depois.delete(id);
      }
    verGuardadas = false;
    const vistas = guardadas.filter((d) => liberadas.has(d.id));
    return { faltam: [...faltam, ...vistas], esperam: guardadas.length - vistas.length, teto };
  }

  function avisoDoTeto({ esperam, teto, reler }) {
    if (!esperam) return [];
    const quantas = esperam === 1 ? "Mais 1 fica para amanhã." : "Mais " + esperam + " ficam para amanhã.";
    const limite = " O limite é de " + teto + (teto === 1 ? " resposta" : " respostas") + " por dia.";
    const verAgora = botao("Ver agora", "opcao", () => {
      verGuardadas = true;
      reler();
    });
    return [criar("p", quantas + limite), verAgora];
  }

  function pintar(tudo) {
    const { respostas, depois, esperam, lista } = tudo;
    const fim = recibo.fecho(respostas, notas.presas());
    const feito = [criar("h1", fim.titulo, fim.classe)];
    if (fim.fim) feito.push(criar("p", fim.fim, "fecho"));
    if (!depois && !esperam && fim.classe !== "nao") feito.push(criar("p", "Nada depende de você agora.", "fecho"));
    if (depois) feito.push(botao("Ver as que deixei para depois (" + depois + ")", "opcao", tudo.verDepois));
    feito.push(...avisoDoTeto(tudo), botaoDeEncerrar(tudo), atalhoDoPainel());
    const linhas = respostas.map((r) => {
      const linha = recibo.linha(r, () => tudo.trocar(r.id));
      linha.dataset.decisao = r.id;
      return linha;
    });
    feito.push(
      ...secao("Suas respostas", linhas),
      ...secao(
        "Suas notas",
        lista.map((n, i) => notas.linha(n, i, anotador.abrir)),
      ),
    );
    return feito;
  }

  globalThis.fim = { fila, pintar };
})();
