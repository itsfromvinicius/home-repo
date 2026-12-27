import { $, limpo } from "./nucleo.mjs";

const { document, fetch } = globalThis;
const nomes = {
  titulo: "Título",
  gancho: "Gancho",
  corpo: "Corpo",
  final: "Final",
  cta: "Chamada à ação",
  arte: "Texto da arte",
};
const escala = ["Contradiz a intenção", "Problema grave", "Fraco", "Cumpre", "Forte", "Referência"];
const opcao = (valor, nome, atual) =>
  `<option value="${limpo(valor)}" ${valor === atual ? "selected" : ""}>${limpo(nome)}</option>`;
const detalhe = (a) => `<details><summary>${limpo(a.criterio)} · ${limpo(a.nota ?? "—")} · ${limpo(a.origem)}</summary>
  <p>${limpo(a.trecho)}</p><p>${limpo(a.justificativa)}</p>${a.alternativa ? `<p>Alternativa: ${limpo(a.alternativa)}</p>` : ""}</details>`;

function coluna(p) {
  if (!p) return "<div></div>";
  return `<div><p>${limpo(p.texto)}</p>${p.avaliacoes.map(detalhe).join("")}</div>`;
}
function diferencas(a, b) {
  if (!a || !b) return a ? "Nova nesta versão" : "Não está nesta versão";
  const comparar = (antes, agora) => (agora === antes ? "igual" : agora > antes ? "melhorou" : "piorou");
  const linhas = [a.texto === b.texto ? "Mesmo texto" : "Texto diferente"];
  if (a.humana != null && b.humana != null) linhas.push(`Sua nota: ${comparar(b.humana, a.humana)}`);
  return [...linhas, ...mudancas(a, b, comparar)].join(" · ");
}
function mudancas(a, b, comparar) {
  const linhas = [];
  for (const q of a.avaliacoes) {
    const antes = b.avaliacoes.filter((v) => v.criterio === q.criterio && v.origem === q.origem);
    if (antes.length === 1 && antes[0].nota != null && q.nota != null)
      linhas.push(`${limpo(q.criterio)}: ${comparar(antes[0].nota, q.nota)}`);
  }
  return linhas;
}
function notaDe(p, v, nome) {
  if (!p) return "";
  return `<label>${nome} <select data-peca="${limpo(p.id)}" data-versao="${limpo(v.versao)}">${opcao("", "—", p.humana)}${escala.map((nome, n) => opcao(n, `${n} · ${nome}`, p.humana)).join("")}</select></label>`;
}
function comparar(atual, outra) {
  const ids = new Set([...atual.pecas, ...(outra?.pecas ?? [])].map((p) => p.id));
  const titulo = `<div class="par"><b>Atual</b>${outra ? `<b>${limpo(outra.rotulo)}</b>` : ""}</div>`;
  return (
    titulo +
    [...ids]
      .map((id) => {
        const a = atual.pecas.find((p) => p.id === id),
          b = outra?.pecas.find((p) => p.id === id);
        const nota = notaDe(a, atual, "Nota da atual") + notaDe(b, outra, "Nota da outra");
        return `<section><h3>${limpo(nomes[id] ?? id)}</h3><div class="par">${coluna(a)}${outra ? coluna(b) : ""}</div>
      ${outra ? `<small>${diferencas(a, b)}</small>` : ""}${nota}</section>`;
      })
      .join("")
  );
}
function historico(h) {
  const escolhas = h.escolhas
    .map(
      (
        e,
      ) => `<p>${limpo(String(e.quando ?? "Sem data").slice(0, 10))} · ${limpo(e.decisao ?? "—")} ${e.versao ? `· v${limpo(e.versao)}` : ""}
    ${e.vistas ? `· ${e.observadas} em ${e.vistas} visualizações` : "· resultado: —"}</p>`,
    )
    .join("");
  const anos = h.anos
    .map(
      (a) =>
        `<p>${a.ano} · n=${a.amostra} · ${a.observadas} ações em ${a.vistas} visualizações · ${a.por_mil} por mil</p>`,
    )
    .join("");
  return `<details><summary>Escolhas e resultados · ${h.escolhas.length}</summary>${escolhas || "Sem escolhas registradas."}
    <p>Aprovar não prova que o leitor agiu.</p>${h.incompleto ? "<p>Histórico incompleto.</p>" : ""}
    <p>Mesma ação, formato e presença de imagem, de 24 a 27 h. Amostra: ${h.amostra}.</p>${anos || "Sem dois anos comparáveis."}</details>`;
}
function pedidoAnterior(d) {
  if (!d.pedidos.length) return "";
  return `<div class="pedido-escrita"><b>Seu último pedido · versão ${d.origem_pedido}</b>
  ${d.pedidos.map((p) => `<p>${limpo(p)}</p>`).join("")}<button type="button" data-origem></button></div>`;
}
function trechos(outra, lado, tag) {
  return outra.diferencas
    .map((par) => {
      const t = limpo(par[lado]);
      return par[0] === par[1] || !t.trim() ? t : `<${tag}>${t}</${tag}>`;
    })
    .join("");
}
function tituloDaLeitura(outra) {
  if (!outra) return "Texto atual";
  const anterior = /^\d+$/.test(outra.versao) || outra.rotulo === "Antes de editar";
  return anterior ? "O que mudou no texto" : "Alternativas";
}
function leitura(atual, outra, indice) {
  const antes = outra
    ? `<div><b>${indice === 0 && /^\d+$/.test(outra.versao) ? "Anterior · " : ""}${limpo(outra.rotulo)}</b><p>${trechos(outra, 0, "del")}</p></div>`
    : "";
  const texto = outra ? trechos(outra, 1, "ins") : limpo(atual.leitura);
  const rotulo = /^\d+$/.test(atual.versao) ? " · " + limpo(atual.rotulo) : "";
  return `<div class="par leitura">${antes}<div class="atual"><b>Atual${rotulo}</b><p>${texto}</p></div></div>`;
}
function escolhas(d) {
  if (!d.outras.length) return "";
  const antigos = [],
    alternativas = [];
  d.outras.forEach((v, i) => {
    const lista = /^\d+$/.test(v.versao) ? antigos : alternativas;
    lista.push(opcao(i, v.rotulo, 0));
  });
  const grupo = (nome, lista) => (lista.length ? `<optgroup label="${nome}">${lista.join("")}</optgroup>` : "");
  return `<label>Comparar com <select name="versao">${grupo("Versões anteriores", antigos)}${grupo("Alternativas", alternativas)}</select></label>`;
}
function extras(d) {
  const metas = Object.entries(d.acoes)
    .map(([k, nome]) => opcao(k, nome, d.historico.acao))
    .join("");
  const atendida = d.pedidos.length
    ? `<label>Pedido atendido? <select name="atendida">${opcao("", "—", null)}${opcao("sim", "Sim", d.atendida === true ? "sim" : null)}${opcao("nao", "Não", d.atendida === false ? "nao" : null)}</select></label>`
    : "";
  const vencidas = d.atual.vencidas;
  const aviso = d.atual.estado_papel === "vencido" ? "<p>O parecer anterior venceu.</p>" : "";
  return `<details class="notas-escrita"><summary>Notas e sugestões (opcional)</summary>${aviso}${atendida}<div class="comparacao"></div>
  ${vencidas.length ? `<details><summary>Notas vencidas · ${vencidas.length}</summary>${vencidas.map(detalhe).join("")}</details>` : ""}
  <label>Ação pedida <select name="acao">${opcao("", "Não definida", "")}${metas}</select></label></details>`;
}
function montar(d) {
  const mudou =
    d.atual.mudou && d.outras.length
      ? `<details><summary>Explicação do escritor</summary><p>${limpo(d.atual.mudou)}</p></details>`
      : "";
  const h = d.historico;
  return (
    pedidoAnterior(d) +
    escolhas(d) +
    '<div class="resumo-escrita"></div>' +
    mudou +
    extras(d) +
    (h.escolhas.length || h.anos.length ? historico(h) : "")
  );
}
async function consultar(pedido) {
  const r = await fetch("escrita", {
    method: "POST",
    headers: { "X-Na-Mao": "1", "Content-Type": "application/json" },
    body: JSON.stringify(pedido),
  });
  const dados = await r.json();
  if (!r.ok) throw new Error(dados.erro ?? "Não consegui consultar a escrita.");
  return dados;
}
function pedidoDe(botao) {
  const caixa = botao.closest(".rascunho");
  const pedido = { id: botao.dataset.escrita };
  if (caixa)
    Object.assign(pedido, { tipo: caixa.dataset.tipo, base: botao.dataset.base, texto: $("textarea", caixa).value });
  else pedido.versao = Number(botao.dataset.versao);
  return pedido;
}
function abrir(botao) {
  const pedido = pedidoDe(botao);
  const modal = document.createElement("dialog");
  modal.id = "escrita";
  modal.innerHTML =
    '<header><h2>Escrita</h2><button autofocus>Voltar</button></header><p role="status">Lendo…</p><fieldset></fieldset>';
  document.body.append(modal);
  const status = $("[role=status]", modal),
    corpo = $("fieldset", modal);
  let dados,
    indice = 0;
  const mostrar = () => {
    const outra = dados.outras[indice];
    $("h2", modal).textContent = tituloDaLeitura(outra);
    $(".resumo-escrita", corpo).innerHTML = leitura(dados.atual, outra, indice);
    $(".comparacao", corpo).innerHTML = comparar(dados.atual, outra);
    const ir = $("[data-origem]", corpo);
    if (ir) {
      const origem = dados.outras.findIndex((v) => v.versao === String(dados.origem_pedido));
      ir.hidden = origem <= 0;
      ir.textContent = indice === origem ? "Voltar à anterior" : "Comparar com a versão " + dados.origem_pedido;
      ir.onclick = () => {
        indice = indice === origem ? 0 : origem;
        $("[name=versao]", corpo).value = String(indice);
        mostrar();
      };
    }
  };
  async function atualizar(salvar) {
    corpo.disabled = true;
    try {
      dados = await consultar({ ...pedido, salvar });
      if (!modal.open) return;
      const posicao = modal.scrollTop;
      const abertas = $(".notas-escrita", corpo)?.open;
      corpo.innerHTML = montar(dados);
      $(".notas-escrita", corpo).open = Boolean(abertas);
      const seletor = $("[name=versao]", corpo);
      if (seletor) seletor.value = String(indice);
      mostrar();
      modal.scrollTop = posicao;
      status.textContent = salvar ? "Guardado." : "";
      corpo.disabled = false;
    } catch (erro) {
      status.textContent = `${salvar ? "Não confirmei a gravação. " : ""}${erro.message} Reabra para conferir.`;
    }
  }
  corpo.onchange = ({ target: t }) => {
    if (t.name === "versao") {
      indice = Number(t.value);
      mostrar();
      return;
    }
    const valor = t.dataset.peca
      ? { versao: t.dataset.versao, peca: t.dataset.peca, nota: t.value === "" ? null : Number(t.value) }
      : t.name === "acao"
        ? { acao: t.value }
        : { atendida: t.value === "" ? null : t.value === "sim" };
    status.textContent = "Guardando…";
    atualizar({ ...valor, selo: dados.selo });
  };
  $("button", modal).onclick = () => modal.close();
  modal.onclose = () => modal.remove();
  modal.onkeydown = (e) => e.stopPropagation();
  modal.showModal();
  atualizar();
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-escrita]");
  if (b) abrir(b);
});
