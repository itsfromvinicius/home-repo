const { document } = globalThis;
const modal = document.querySelector("#ideias");
const leitura = modal?.querySelector("div");
let vez = 0;

function incluir(pai, tag, texto) {
  const filho = document.createElement(tag);
  filho.textContent = texto;
  pai.append(filho);
  return filho;
}

function mostrar(partes) {
  leitura.replaceChildren();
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
  leitura.replaceChildren();
}

async function abrir() {
  const atual = ++vez;
  leitura.textContent = "Consultando…";
  modal.showModal();
  modal.scrollTop = 0;
  try {
    const resposta = await fetch("ideias", { method: "POST", cache: "no-store", headers: { "X-Na-Mao": "1" } });
    if (!resposta.ok) throw new Error();
    const dados = await resposta.json();
    if (atual === vez && modal.open && !document.hidden) mostrar(dados.partes);
  } catch {
    if (atual === vez) leitura.textContent = "Não há fio disponível para leitura agora.";
  }
}

function fechar() {
  limpar();
  if (modal.open) modal.close();
}
const botao = document.querySelector("#outras");
const sair = modal?.querySelector("button");
if (botao && leitura && sair) {
  botao.onclick = abrir;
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
