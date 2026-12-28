const { document } = globalThis;
const modal = document.querySelector("#ideias");
const leitura = modal?.querySelector("div");
const fio = document.querySelector("#fio-para-avaliar");
let vez = 0;
let fila;
let revisao = 0;
let depoisDoToque = -Infinity;
let pressionando = false;
const ocupadas = new Set();
const JANELA = 6000;
const TAMANHO_RODADA = 10;
const INTERVALO_TOQUE = 350;

function incluir(pai, tag, texto) {
  const filho = document.createElement(tag);
  filho.textContent = texto;
  pai.append(filho);
  return filho;
}

function voltarALista() {
  if (fio) acao(leitura, "Voltar à lista", listar);
}

function mostrar(partes) {
  leitura.replaceChildren();
  voltarALista();
  partes.forEach(({ blocos, pt }, i) => {
    const parte = incluir(leitura, "article", "");
    incluir(parte, "h3", `Parte ${i + 1} de ${partes.length}`);
    const original = incluir(parte, "div", "");
    original.lang = "en";
    for (const texto of blocos) incluir(original, "p", texto);
    const traducao = incluir(parte, "div", "");
    traducao.lang = "pt-BR";
    incluir(traducao, "strong", "Em português");
    for (const texto of pt) incluir(traducao, "p", texto);
  });
}

function limpar() {
  vez++;
  fila = null;
  pressionando = false;
  modal.classList.remove("fila-ideias");
  leitura.replaceChildren();
}

async function abrirFio() {
  limpar();
  const atual = vez;
  leitura.textContent = "Consultando…";
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
  try {
    const resposta = await fetch("ideias", {
      method: "POST",
      cache: "no-store",
      headers: { "X-Na-Mao": "1" },
    });
    if (!resposta.ok) throw new Error();
    const dados = await resposta.json();
    if (atual === vez && modal.open && !document.hidden) mostrar(dados.partes);
  } catch {
    if (atual === vez) {
      leitura.textContent = "Não há fio disponível para leitura agora.";
      voltarALista();
    }
  }
}

async function pedir(pedido) {
  const resposta = await fetch("ideias", {
    method: "POST",
    cache: "no-store",
    headers: { "X-Na-Mao": "1", "Content-Type": "application/json" },
    body: JSON.stringify(pedido),
  });
  if (!resposta.ok) throw new Error();
  return resposta.json();
}

function acao(pai, rotulo, agir) {
  const botao = incluir(pai, "button", rotulo);
  botao.type = "button";
  botao.className = "leve";
  botao.onclick = agir;
  return botao;
}

function rotuloDaIdeia(ideia) {
  const partes = [ideia.titulo];
  if (ideia.dono) partes.push("Autoral");
  if (ideia.vencida) partes.push("Vencida");
  if (ideia.tem_rascunho) partes.push("Com rascunho");
  return partes.join(" · ");
}

function visiveis() {
  return fila.ideias.filter((i) => i.estado === fila.aba && (fila.aba !== "pendente" || fila.rodada.has(i.id)));
}

function resumo() {
  const total = fila.ideias.filter(({ estado }) => estado === "pendente").length;
  const visao = visiveis();
  const pendente = fila.aba === "pendente";
  fila.total.textContent = `${total} sem decisão`;
  fila.aprovadas.textContent = `Aprovadas (${fila.ideias.filter(({ estado }) => estado === "aprovada").length})`;
  fila.vazio.textContent = pendente && total ? "Rodada concluída." : "Nenhuma ideia nesta aba.";
  fila.vazio.hidden = visao.length > 0;
  fila.lote.hidden = !pendente || !visao.length;
  fila.resto.textContent = visao.length === 1 ? "Recusar 1 restante" : `Recusar ${visao.length} restantes`;
  fila.resto.disabled = visao.some(({ id }) => ocupadas.has(id));
  fila.proxima.hidden = !pendente || !!visao.length || !total;
  fila.proxima.disabled = ocupadas.size > 0;
  fila.parar.hidden = !pendente || !!visao.length;
  fila.rodape.hidden = fila.proxima.hidden && fila.parar.hidden;
}

function novaRodada() {
  fila.rodada = new Set(
    fila.ideias
      .filter(({ estado }) => estado === "pendente")
      .slice(0, TAMANHO_RODADA)
      .map(({ id }) => id),
  );
  desenhar("pendente");
}

function cartao(ideia) {
  const item = document.createElement("li");
  incluir(item, "h3", rotuloDaIdeia(ideia));
  incluir(item, "p", ideia.texto);
  if (ideia.rascunho.length) {
    const detalhe = incluir(item, "details", "");
    incluir(detalhe, "summary", "Rascunho");
    for (const parte of ideia.rascunho) incluir(detalhe, "p", parte);
  }
  if (ideia.estado === "pendente") {
    const acoes = incluir(item, "div", "");
    acoes.className = "decisoes";
    acao(acoes, "Aprovar", (evento) => decidir([ideia], "aprovar", evento));
    acao(acoes, "Recusar", (evento) => decidir([ideia], "recusar", evento));
  }
  fila.cartoes.set(ideia.id, item);
  return item;
}

function desenhar(aba) {
  fila.aba = aba;
  fila.cartoes.clear();
  fila.lista.replaceChildren(...visiveis().map(cartao));
  fila.pendentes.setAttribute("aria-pressed", aba === "pendente");
  fila.aprovadas.setAttribute("aria-pressed", aba === "aprovada");
  fila.corpo.scrollTop = 0;
  resumo();
}

function mudar(ideia, estado, moverFoco = false) {
  const atual = fila.cartoes.get(ideia.id);
  ideia.estado = estado;
  if (atual) {
    const foco = atual.nextElementSibling?.querySelector("button") || fila.pendentes;
    atual.remove();
    fila.cartoes.delete(ideia.id);
    if (moverFoco) foco.focus({ preventScroll: true });
  }
  const outras = visiveis();
  const posicao = outras.indexOf(ideia);
  if (posicao >= 0) {
    const proxima = outras[posicao + 1];
    fila.lista.insertBefore(cartao(ideia), fila.cartoes.get(proxima?.id) || null);
  }
}

function aviso(sessao, texto) {
  if (fila === sessao) fila.aviso.textContent = texto;
}

function oferecerVolta(operacao) {
  const sessao = fila;
  sessao.voltas.push(operacao);
  atualizarVolta(sessao);
  globalThis.setTimeout(() => {
    sessao.voltas = sessao.voltas.filter((op) => op !== operacao);
    atualizarVolta(sessao);
  }, JANELA);
}

function atualizarVolta(sessao) {
  if (fila !== sessao) return;
  const ultima = sessao.voltas.at(-1);
  sessao.voltar.hidden = !ultima;
  sessao.voltar.onclick = ultima ? () => desfazer(ultima) : null;
}

function aplicar(sessao, ideias, estado, foco = false) {
  if (fila !== sessao) return;
  const ordenadas = estado === "pendente" ? [...ideias].reverse() : ideias;
  for (const ideia of ordenadas) mudar(ideia, estado, foco);
  resumo();
}

async function decidir(ideias, acaoDaIdeia, evento) {
  if (
    !ideias.length ||
    performance.now() - depoisDoToque < INTERVALO_TOQUE ||
    ideias.some(({ id, estado }) => estado !== "pendente" || ocupadas.has(id))
  )
    return;
  depoisDoToque = performance.now();
  const sessao = fila;
  const tentativa = globalThis.crypto.randomUUID();
  const ids = ideias.map(({ id }) => id);
  const pedido = { tentativa, ...(ids.length === 1 ? { id: ids[0] } : { ids }) };
  const estado = acaoDaIdeia === "aprovar" ? "aprovada" : "recusada";
  revisao++;
  ids.forEach((id) => ocupadas.add(id));
  aviso(sessao, "");
  aplicar(sessao, ideias, estado, evento.detail === 0);
  const grava = pedir({ acao: acaoDaIdeia, ...pedido });
  oferecerVolta({ ideias, pedido, estado, grava });
  try {
    await grava;
  } catch {
    sessao.voltas = sessao.voltas.filter((op) => op.pedido !== pedido);
    atualizarVolta(sessao);
    aplicar(sessao, ideias, "pendente");
    aviso(
      sessao,
      ideias.length === 1 ? "Não deu para salvar. A ideia voltou." : "Não deu para salvar. As ideias voltaram.",
    );
  } finally {
    ids.forEach((id) => ocupadas.delete(id));
    if (fila === sessao) resumo();
  }
}

async function desfazer(operacao) {
  const sessao = fila;
  const { ideias, pedido, estado, grava } = operacao;
  sessao.voltas = sessao.voltas.filter((op) => op !== operacao);
  atualizarVolta(sessao);
  revisao++;
  aplicar(sessao, ideias, "pendente");
  try {
    await grava;
  } catch {
    return;
  }
  ideias.forEach(({ id }) => ocupadas.add(id));
  try {
    await pedir({ acao: "desfazer", ...pedido });
  } catch {
    aplicar(sessao, ideias, estado);
    aviso(sessao, "Não deu para desfazer. A decisão foi mantida.");
  } finally {
    ideias.forEach(({ id }) => ocupadas.delete(id));
    if (fila === sessao) resumo();
  }
}

function iniciarFila() {
  modal.classList.add("fila-ideias");
  leitura.replaceChildren();
  const barra = incluir(leitura, "nav", "");
  barra.setAttribute("aria-label", "Estado das ideias");
  const pendentes = acao(barra, "Rodada", () => desenhar("pendente"));
  const aprovadas = acao(barra, "", () => desenhar("aprovada"));
  const mensagens = incluir(leitura, "div", "");
  mensagens.className = "mensagens-ideias";
  const voltar = acao(mensagens, "Desfazer", null);
  const aviso = incluir(mensagens, "span", "");
  aviso.setAttribute("role", "status");
  const total = incluir(mensagens, "small", "");
  voltar.hidden = true;
  const corpo = incluir(leitura, "section", "");
  const vazio = incluir(corpo, "p", "Nenhuma ideia nesta aba.");
  const lista = incluir(corpo, "ul", "");
  const lote = incluir(leitura, "div", "");
  lote.className = "lote-ideias";
  const resto = acao(lote, "", (evento) => decidir(visiveis(), "recusar", evento));
  const rodape = incluir(leitura, "div", "");
  rodape.className = "rodape-ideias";
  const proxima = acao(rodape, "Mais 10", novaRodada);
  const parar = acao(rodape, "Parar", fechar);
  return {
    pendentes,
    aprovadas,
    aviso,
    voltar,
    total,
    corpo,
    vazio,
    lista,
    lote,
    resto,
    proxima,
    parar,
    rodape,
    voltas: [],
    cartoes: new Map(),
    ideias: [],
  };
}

function podeAtualizar() {
  return (
    !pressionando &&
    !ocupadas.size &&
    !fila.voltas.length &&
    !fila.corpo.scrollTop &&
    !fila.lista.contains(document.activeElement) &&
    performance.now() - depoisDoToque >= INTERVALO_TOQUE
  );
}

async function buscar(atual, inicial = false) {
  const antes = revisao;
  const dados = await pedir({ acao: "listar", fila: true });
  if (atual !== vez || antes !== revisao) return;
  if (!fila) fila = iniciarFila();
  if (!inicial && !podeAtualizar()) return;
  const novas = [...dados.pendente, ...dados.aprovada];
  const visao = fila.ideias.filter(({ estado }) => estado !== "recusada");
  if (inicial || JSON.stringify(novas) !== JSON.stringify(visao)) {
    fila.ideias = novas;
    if (!fila.rodada) novaRodada();
    else desenhar(fila.aba);
  }
}

function acompanhar(atual) {
  globalThis.setTimeout(async () => {
    if (atual !== vez || !modal.open) return;
    if (!fila || podeAtualizar()) await buscar(atual).catch(() => undefined);
    if (atual === vez && modal.open) acompanhar(atual);
  }, 4000);
}

async function listar() {
  limpar();
  const atual = vez;
  if (!modal.open) modal.showModal();
  leitura.textContent = "Consultando…";
  try {
    if (!ocupadas.size) await buscar(atual, true);
  } catch {
    if (atual === vez) {
      leitura.textContent = "Não deu para consultar as ideias.";
      voltarALista();
    }
  }
  if (atual === vez) acompanhar(atual);
}

function fechar() {
  limpar();
  if (modal.open) modal.close();
}
const botao = document.querySelector("#outras");
const sair = modal?.querySelector("button");
if (botao && leitura && sair) {
  botao.onclick = fio ? () => listar() : abrirFio;
  if (fio) fio.onclick = abrirFio;
  sair.onclick = fechar;
  modal.onkeydown = (e) => e.stopPropagation();
  modal.onpointerdown = () => {
    pressionando = true;
  };
  globalThis.addEventListener("pointerup", () => {
    pressionando = false;
  });
  globalThis.addEventListener("pointercancel", () => {
    pressionando = false;
  });
  modal.onclose = () => {
    if (!modal.open) limpar();
  };
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) fechar();
  });
  globalThis.addEventListener("pagehide", fechar);
}
