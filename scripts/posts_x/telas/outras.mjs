const { document } = globalThis;
const modal = document.querySelector("#ideias");
const leitura = modal?.querySelector("div");
const fio = document.querySelector("#fio-para-avaliar");
let vez = 0;
let sessao;
let aba = "hoje";
let trabalho;
let mensagem = "";
let falha = false;
let ultimoToque = -Infinity;
let corpoDaSessao;
let arquivo;
const ARQUIVOS = { posts: "publicadas", aprovadas: "aprovadas" };
const POR_PAGINA = 20;
const CONFIRMACOES = {
  aprovar: "Aprovada · salvo.",
  recusar: "Recusada · salvo.",
  desfazer: "Decisão desfeita.",
};
const IDADES = { "24h": "24 horas", "7d": "7 dias", "30d": "30 dias" };
const METRICAS = {
  visualizacoes: "visualizações",
  curtidas: "curtidas",
  respostas: "respostas",
  reposts: "reposts",
  citacoes: "citações",
  salvos: "salvos",
  cliques_no_link: "cliques no link",
  cliques_no_perfil: "cliques no perfil",
};

function incluir(pai, tag, texto) {
  const filho = document.createElement(tag);
  filho.textContent = texto;
  pai.append(filho);
  return filho;
}

function acao(pai, rotulo, agir) {
  const botao = incluir(pai, "button", rotulo);
  botao.type = "button";
  botao.className = "leve";
  botao.onclick = agir;
  return botao;
}

async function pedir(pedido) {
  const resposta = await fetch("ideias", {
    method: "POST",
    cache: "no-store",
    headers: pedido ? { "X-Na-Mao": "1", "Content-Type": "application/json" } : { "X-Na-Mao": "1" },
    ...(pedido ? { body: JSON.stringify(pedido) } : {}),
  });
  if (resposta.status === 409 && pedido?.acao === "preparar") {
    const dados = await resposta.json();
    if (dados.falha) return dados;
  }
  if (resposta.status !== 200) throw new Error();
  return resposta.json();
}

function acrescentarBotaoDeVolta() {
  if (fio) acao(leitura, "Voltar à lista", () => desenhar());
}

function mostrarFio(partes) {
  leitura.replaceChildren();
  acrescentarBotaoDeVolta();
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

async function abrirFio() {
  const atual = ++vez;
  leitura.textContent = "Consultando…";
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
  try {
    const dados = await pedir();
    if (atual === vez && modal.open && !document.hidden) mostrarFio(dados.partes);
  } catch {
    if (atual === vez) {
      leitura.textContent = "Não há fio disponível para leitura agora.";
      acrescentarBotaoDeVolta();
    }
  }
}

function acessoAoTexto(pai, cartao, soRascunho = false) {
  const botao = acao(pai, soRascunho ? "Ver rascunho inteiro" : "Ler ideia", async () => {
    if (!area.hidden) {
      area.hidden = true;
      botao.setAttribute("aria-expanded", "false");
      return;
    }
    botao.disabled = true;
    try {
      const dados = await pedir({ acao: "abrir", id: cartao.id });
      preencherTexto(area, dados, soRascunho);
    } catch {
      area.textContent = "Leitura indisponível. Recolha a seção e reabra.";
      area.setAttribute("role", "alert");
    } finally {
      botao.disabled = false;
      area.hidden = false;
      botao.setAttribute("aria-expanded", "true");
    }
  });
  botao.classList.add("ideia-discreta");
  botao.setAttribute("aria-expanded", "false");
  const area = incluir(pai, "div", "");
  area.className = "ideia-leitura-extra";
  area.hidden = true;
}

function preencherTexto(area, { texto, rascunho }, soRascunho) {
  area.replaceChildren();
  area.removeAttribute("role");
  if (!soRascunho) incluir(area, "p", texto);
  if (!rascunho.length) return;
  incluir(area, "strong", "Rascunho inteiro");
  for (const parte of rascunho) incluir(area, "p", parte);
}

function mostrarPublicacao(li, post) {
  incluir(li, "p", post.texto);
  if (post.link) {
    const link = incluir(li, "a", "Ver original no X");
    link.href = post.link;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
  } else incluir(li, "small", "Publicação anotada sem link ou data.");
  if ("resultado" in post) mostrarResultado(li, post.resultado);
}

function mostrarResultado(li, resultado) {
  const area = incluir(li, "details", "");
  incluir(area, "summary", "Ver resultado");
  if (!resultado) {
    incluir(area, "p", "Resultado indisponível agora.");
    return;
  }
  const { ideia, leituras } = resultado;
  incluir(area, "strong", "Ideia original");
  incluir(area, "p", ideia ?? "Sem ideia de origem anotada.");
  for (const { marca, metricas } of leituras) {
    const numeros = Object.entries(METRICAS)
      .filter(([chave]) => metricas && chave in metricas)
      .map(([chave, nome]) => `${nome} ${metricas[chave] ?? "sem leitura"}`);
    incluir(area, "p", `${IDADES[marca]}: ${numeros.join(" · ") || "sem leitura"}`);
  }
}

function navegacaoDoArquivo(corpo, { inicio, total }) {
  if (total <= POR_PAGINA) return;
  incluir(corpo, "p", `${inicio + 1}–${Math.min(inicio + POR_PAGINA, total)} de ${total}`).className = "ideia-marcador";
  if (inicio) acao(corpo, "Página anterior", () => abrirArquivo(aba, inicio - POR_PAGINA));
  if (inicio + POR_PAGINA < total) acao(corpo, "Ver anteriores", () => abrirArquivo(aba, inicio + POR_PAGINA));
}

function renderizarArquivo(corpo) {
  const posts = aba === "posts";
  incluir(corpo, "h3", posts ? "Já viraram post" : "Aprovadas");
  if (!posts) incluir(corpo, "p", "Aprovar não publica. Aqui você pode reler o que aprovou.");
  if (arquivo?.erro) {
    incluir(corpo, "p", "Não deu para consultar agora.").setAttribute("role", "alert");
    acao(corpo, "Recarregar página", () => abrirArquivo(aba, arquivo.inicio));
    return;
  }
  if (!arquivo) {
    incluir(corpo, "p", "Consultando…").setAttribute("role", "status");
    return;
  }
  listarArquivo(corpo, posts);
  if (posts && fio) acao(corpo, "Fio · só para avaliar", abrirFio).classList.add("ideia-discreta");
}

function listarArquivo(corpo, posts) {
  const linhas = posts ? arquivo.publicadas : arquivo.ideias;
  if (!linhas.length) incluir(corpo, "p", posts ? "Nenhum post vinculado." : "Nenhuma ideia aprovada.");
  const lista = incluir(corpo, "ul", "");
  for (const linha of linhas) {
    const li = incluir(lista, "li", "");
    if (posts) mostrarPublicacao(li, linha);
    else {
      incluir(li, "p", linha.titulo);
      acessoAoTexto(li, linha);
    }
  }
  navegacaoDoArquivo(corpo, arquivo);
}

async function abrirArquivo(nome, inicio = 0) {
  aba = nome;
  arquivo = null;
  desenhar();
  const atual = vez;
  try {
    const dados = await pedir({ acao: ARQUIVOS[nome], inicio });
    if (!consultaAtual(atual)) return;
    arquivo = { ...dados, inicio };
  } catch {
    if (!consultaAtual(atual)) return;
    arquivo = { erro: true, inicio };
  }
  desenhar();
  corpoDaSessao.focus({ preventScroll: true });
}

function escolherAba(nome) {
  if (nome !== "hoje") return abrirArquivo(nome);
  aba = nome;
  desenhar();
}

function renderizarHoje(corpo, cartao) {
  if (!cartao) {
    incluir(corpo, "h3", "Por hoje é isso");
    incluir(corpo, "p", "As outras ideias continuam guardadas, sem decisão.");
    return;
  }
  const posicao = sessao.total - sessao.pendentes.length + 1;
  incluir(corpo, "p", `Ideia ${posicao} de ${sessao.total}`).className = "ideia-marcador";
  if (cartao.assunto) incluir(corpo, "p", cartao.assunto).className = "ideia-assunto";
  incluir(corpo, "p", cartao.texto).className = "ideia-texto";
  if (cartao.contexto) incluir(corpo, "p", cartao.contexto).className = "ideia-contexto";
  if (cartao.tem_rascunho) acessoAoTexto(corpo, cartao, true);
}

function desenhar(rolar = true) {
  const posicao = rolar || !corpoDaSessao ? 0 : corpoDaSessao.scrollTop;
  ++vez;
  leitura.replaceChildren();
  modal.classList.add("fila-ideias");
  const nav = incluir(leitura, "nav", "");
  nav.setAttribute("aria-label", "Visões da caixa");
  for (const [nome, rotulo] of [
    ["hoje", "Hoje"],
    ["aprovadas", "Aprovadas"],
    ["posts", "Já viraram post"],
  ]) {
    const botao = acao(nav, rotulo, () => escolherAba(nome));
    botao.setAttribute("aria-pressed", aba === nome);
    botao.disabled = Boolean(trabalho);
  }
  const corpo = incluir(leitura, "section", "");
  corpo.className = "ideia-conteudo";
  corpo.tabIndex = 0;
  corpoDaSessao = corpo;
  const cartao = sessao.pendentes[0];
  if (aba === "hoje") renderizarHoje(corpo, cartao);
  else renderizarArquivo(corpo);
  const rodape = incluir(leitura, "footer", "");
  renderizarAcoes(rodape, cartao);
  corpo.scrollTop = posicao;
  if (rolar) modal.scrollTop = 0;
}

const escrevendo = new Set();
const falhas = new Map();
let avisoPreparo;

function mostrarPreparo() {
  if (!avisoPreparo) return;
  avisoPreparo.replaceChildren();
  if (escrevendo.size) avisoPreparo.textContent = "Escrevendo… Desfazer não cancela o rascunho.";
  else if (!falhas.size) avisoPreparo.textContent = "Rascunho pronto em Posts. Desfazer não o apaga.";
  for (const { id, titulo, motivo, tentativa } of falhas.values()) {
    incluir(avisoPreparo, "strong", titulo);
    incluir(avisoPreparo, "p", motivo).setAttribute("role", "alert");
    acao(avisoPreparo, "Tentar de novo", () => preparar(id, titulo, tentativa));
  }
}

async function preparar(id, titulo, repetir) {
  if (escrevendo.has(id)) return;
  escrevendo.add(id);
  falhas.delete(id);
  mostrarPreparo();
  try {
    const { falha } = await pedir({ acao: "preparar", id, repetir });
    if (falha) falhas.set(id, falha);
    else document.dispatchEvent(new Event("rascunho-pronto"));
  } catch {
    falhas.set(id, { id, titulo: titulo || id, motivo: "Falha ao preparar rascunho.", tentativa: repetir });
  } finally {
    escrevendo.delete(id);
    mostrarPreparo();
  }
}

function renderizarRetorno(rodape) {
  avisoPreparo = incluir(rodape, "div", "");
  avisoPreparo.setAttribute("aria-live", "polite");
  if (escrevendo.size || falhas.size || mensagem === CONFIRMACOES.aprovar) mostrarPreparo();
  const ultima = sessao.voltas.at(-1);
  if (!mensagem && !ultima) return;
  const retorno = incluir(rodape, "div", "");
  retorno.className = "ideia-retorno";
  const texto = incluir(retorno, "span", mensagem);
  texto.setAttribute("role", falha ? "alert" : "status");
  if (ultima) acao(retorno, "Desfazer", () => gravar("desfazer", ultima)).disabled = Boolean(trabalho);
}

function renderizarAcoes(rodape, cartao) {
  renderizarRetorno(rodape);
  if (aba !== "hoje") return;
  if (cartao) {
    const acoes = incluir(rodape, "div", "");
    acoes.className = "ideia-decisoes";
    for (const [nome, rotulo] of [
      ["recusar", "Recusar"],
      ["aprovar", "Aprovar"],
    ]) {
      acao(acoes, rotulo, () => gravar(nome, { cartao })).disabled = Boolean(trabalho);
    }
  } else if (sessao.mais) {
    const botao = acao(rodape, "Ver mais 5", () => abrir({ acao: "mais", dia: sessao.dia, rodada: sessao.rodada }));
    botao.classList.add("ideia-discreta");
    botao.disabled = Boolean(trabalho);
  }
}

function aplicar(nome, operacao) {
  if (nome === "desfazer") {
    sessao.voltas.pop();
    sessao.pendentes.unshift(operacao.cartao);
  } else {
    sessao.pendentes.shift();
    sessao.voltas.push(operacao);
  }
}

function mesmaRodada(dados) {
  return dados.dia === sessao?.dia && dados.rodada === sessao?.rodada;
}

function estaPendente({ id }) {
  return sessao.pendentes.some((cartao) => cartao.id === id);
}

async function conferir(nome, { cartao, tentativa }) {
  const dados = await pedir({ acao: "hoje" });
  if (!mesmaRodada(dados)) return false;
  sessao = dados;
  return nome === "desfazer" ? estaPendente(cartao) : sessao.voltas.some((volta) => volta.tentativa === tentativa);
}

async function enviar(nome, operacao) {
  try {
    operacao.tentativa ??= globalThis.crypto.randomUUID();
    await pedir({ acao: nome, id: operacao.cartao.id, tentativa: operacao.tentativa });
    aplicar(nome, operacao);
    return true;
  } catch {
    return conferir(nome, operacao).catch(() => false);
  }
}

function avisoDeFalha(nome, cartao) {
  if (nome === "desfazer") return "Não deu para desfazer. A decisão foi mantida.";
  return estaPendente(cartao) ? "Não deu para salvar. A ideia voltou." : "Esta ideia já tinha uma decisão salva.";
}

function podeGravar(nome) {
  return !trabalho && (nome === "desfazer" || performance.now() - ultimoToque >= 350);
}

function concluir(nome, cartao, salvou) {
  trabalho = null;
  falha = !salvou;
  mensagem = salvou ? CONFIRMACOES[nome] : avisoDeFalha(nome, cartao);
  if (salvou && nome === "desfazer") aba = "hoje";
  if (salvou && nome === "aprovar") preparar(cartao.id, cartao.texto.slice(0, 135));
  ultimoToque = performance.now();
}

async function gravar(nome, operacao) {
  if (!podeGravar(nome)) return;
  const antes = sessao.pendentes[0]?.id;
  trabalho = enviar(nome, operacao);
  falha = false;
  mensagem = "Salvando…";
  desenhar(false);
  const atual = vez;
  concluir(nome, operacao.cartao, await trabalho);
  if (modal.open && vez === atual) {
    desenhar(sessao.pendentes[0]?.id !== antes);
    corpoDaSessao.focus({ preventScroll: true });
  }
}

function consultaAtual(atual) {
  return atual === vez && modal.open;
}

async function retomar(ids) {
  for (let i = 0; i < ids.length; i += 2) {
    await Promise.all(ids.slice(i, i + 2).map((id) => preparar(id)));
  }
}

function mostrarSessao(dados) {
  if (!mesmaRodada(dados)) {
    mensagem = "";
    falha = false;
  }
  sessao = dados;
  falhas.clear();
  for (const falha of dados.falhas ?? []) falhas.set(falha.id, falha);
  retomar(dados.preparar ?? []);
  aba = "hoje";
  desenhar();
}

function avisarFalhaNaConsulta(pedido) {
  if (pedido.acao === "mais" && sessao) {
    mensagem = "Não deu para abrir mais ideias.";
    falha = true;
    desenhar();
    return;
  }
  leitura.textContent = "Não deu para consultar as ideias.";
  acao(leitura, "Recarregar", () => abrir());
}

async function abrir(pedido = { acao: "hoje" }) {
  const atual = ++vez;
  if (!modal.open) modal.showModal();
  leitura.textContent = "Consultando…";
  try {
    if (trabalho) await trabalho.catch(() => {});
    const dados = await pedir(pedido);
    if (consultaAtual(atual)) mostrarSessao(dados);
  } catch {
    if (consultaAtual(atual)) avisarFalhaNaConsulta(pedido);
  }
}

function limpar() {
  ++vez;
  corpoDaSessao = null;
  modal.classList.remove("fila-ideias");
  leitura.replaceChildren();
}

function fechar() {
  limpar();
  if (modal.open) modal.close();
}

const botao = document.querySelector("#outras");
const sair = modal?.querySelector("button");
if (botao && leitura && sair) {
  botao.onclick = fio ? () => abrir() : abrirFio;
  sair.onclick = fechar;
  modal.onkeydown = (e) => e.stopPropagation();
  modal.onclose = () => {
    if (!modal.open) limpar();
  };
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) fechar();
  });
  globalThis.addEventListener("pagehide", fechar);
}
