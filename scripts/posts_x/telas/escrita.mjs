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
  if (!p) return '<div class="sem-peca">—</div>';
  return `<div><p>${limpo(p.texto)}</p><small>Sua nota: ${limpo(p.humana ?? "—")}</small>${p.avaliacoes.map(detalhe).join("") || "<small>Sugestão: —</small>"}</div>`;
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
function montar(d) {
  const versoes = d.outras.map((v, i) => opcao(i, v.rotulo, 0)).join("");
  const metas = Object.entries(d.acoes)
    .map(([k, nome]) => opcao(k, nome, d.historico.acao))
    .join("");
  const pedido = d.pedidos.length
    ? `<section><b>Pedido na versão anterior</b><p>${limpo(d.pedidos.join("\n"))}</p>
    <label>Foi atendido? <select name="atendida">${opcao("", "—", null)}${opcao("sim", "Sim", d.atendida === true ? "sim" : null)}${opcao("nao", "Não", d.atendida === false ? "nao" : null)}</select></label></section>`
    : "";
  const vencidas = d.atual.vencidas;
  const parecer = {
    ausente: "Sem parecer do revisor para esta versão.",
    vencido: "O parecer anterior venceu.",
    atual: "Parecer desta versão.",
  };
  return `<p>${limpo(d.atual.rotulo)} · As notas não bloqueiam a publicação.</p><small>${parecer[d.atual.estado_papel] ?? ""}</small>
    ${versoes ? `<label>Comparar com <select name="versao">${versoes}</select></label>` : "<p>Sem outra versão.</p>"}
    ${d.atual.mudou ? `<p>${limpo(d.atual.mudou)}</p>` : ""}${pedido}<div class="comparacao"></div>
    ${vencidas.length ? `<details><summary>Notas vencidas · ${vencidas.length}</summary>${vencidas.map(detalhe).join("")}</details>` : ""}
    <label>Ação pedida <select name="acao">${opcao("", "Não definida", "")}${metas}</select></label>${historico(d.historico)}`;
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
function abrir(botao) {
  const caixa = botao.closest(".rascunho");
  const pedido = { id: botao.dataset.escrita };
  if (caixa)
    Object.assign(pedido, { tipo: caixa.dataset.tipo, base: botao.dataset.base, texto: $("textarea", caixa).value });
  else pedido.versao = Number(botao.dataset.versao);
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
    $(".comparacao", corpo).innerHTML = comparar(dados.atual, dados.outras[indice]);
  };
  async function atualizar(salvar) {
    corpo.disabled = true;
    try {
      dados = await consultar({ ...pedido, salvar });
      if (!modal.open) return;
      const posicao = modal.scrollTop;
      corpo.innerHTML = montar(dados);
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
