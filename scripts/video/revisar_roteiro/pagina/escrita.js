var R = globalThis.R || (globalThis.R = {});
var relatorio = R.dados.escrita;
var pecas = new Map((relatorio?.pecas || []).map((p) => [p.id, p]));
var nomes = { conjunto: "Roteiro", cena: "Cena", narracao: "Narração", titulo: "Título", legenda: "Legenda" };

function linha(caixa, rotulo, valor) {
  if (!valor) return;
  const p = R.criar("p");
  p.append(R.criar("b", "", rotulo + " "), valor);
  caixa.append(p);
}

function mostrarJuncao(caixa, j) {
  if (!j) return;
  linha(caixa, j.gravada ? "Já gravado (transcrição):" : "Antes:", j.anterior);
  linha(caixa, "Entrada:", j.entrada);
  linha(caixa, "A seguir:", j.proxima);
  linha(caixa, "Saída:", j.saida);
}

function pontuacao(n) {
  return n == null ? "—" : n + "/5";
}

function mostrarParecer(caixa, a) {
  linha(caixa, a.criterio + " · " + a.origem + ":", pontuacao(a.nota));
  linha(caixa, "Trecho:", a.trecho);
  linha(caixa, "Motivo:", a.justificativa);
  linha(caixa, "Alternativa:", a.alternativa);
}

function minhaNota(caixa, p) {
  const rotulo = R.criar("label", "", "Minha nota ");
  const campo = R.criar("select");
  const id = "escrita-" + relatorio.chave + "-" + p.id;
  const prefixo = "Escrita · " + p.id + " · ";
  const achar = () => R.notas.estado().notas[id];
  for (const valor of ["", 0, 1, 2, 3, 4, 5]) {
    const opcao = R.criar("option", "", valor === "" ? "—" : pontuacao(valor));
    opcao.value = valor;
    campo.append(opcao);
  }
  function atualizar() {
    const nota = achar();
    const base = p.notas.find((n) => n.criterio === "geral");
    campo.value = nota ? (nota.apagada ? "" : nota.texto.slice(prefixo.length)) : (base?.nota ?? "");
  }
  campo.addEventListener("change", () => {
    const unidade = R.unidade(p.id + (p.tipo === "legenda" ? ".pt" : ".en"));
    R.notas.avaliar(id, p.cena, campo.value === "" ? "" : prefixo + campo.value, unidade);
  });
  R.ouvir("mudou", atualizar);
  atualizar();
  rotulo.append(campo);
  caixa.append(rotulo);
}

function abrir(caixa, p) {
  linha(caixa, "Análise de texto.", "Áudio não ouvido.");
  linha(caixa, "Critérios:", p.criterios.join(" · "));
  if (p.tipo === "conjunto") {
    linha(caixa, "Abertura:", p.texto.split("\n")[0]);
    linha(caixa, "Fechamento:", p.texto.split("\n").at(-1));
    linha(caixa, "Escala:", relatorio.escala.map((s, i) => i + ": " + s).join(" · "));
    linha(caixa, "Versão:", relatorio.versao);
    linha(caixa, "Histórico:", relatorio.historico);
    linha(caixa, "Revisão por modelo:", relatorio.estado_papel);
    if (relatorio.vencidas.length) linha(caixa, "Notas vencidas:", String(relatorio.vencidas.length));
  }
  if (p.tipo === "titulo") linha(caixa, "Título:", p.texto);
  if (p.tipo === "narracao")
    linha(
      caixa,
      "Para ler em voz alta:",
      p.texto.trim().split(/\s+/).length + " palavras. Confira a pausa antes e depois.",
    );
  mostrarJuncao(caixa, p.juncao);
  for (const a of p.avaliacoes) mostrarParecer(caixa, a);
  for (const n of p.notas) if (n.criterio !== "geral") mostrarParecer(caixa, n);
  minhaNota(caixa, p);
}

function anexar(no, id) {
  const p = pecas.get(id);
  if (!p) return;
  const caixa = R.criar("details", "escrita");
  caixa.dataset.peca = id;
  const n = Number(!!p.juncao?.entrada) + Number(!!p.juncao?.saida);
  const notas = p.avaliacoes.map((a) => a.criterio + ": " + pontuacao(a.nota));
  const resumo = nomes[p.tipo] + " · " + (notas.join(" · ") || "—") + (n ? " · Avisos: " + n : "");
  caixa.append(R.criar("summary", "", resumo));
  caixa.addEventListener("toggle", () => abrir(caixa, p), { once: true });
  no.append(caixa);
}

const vigentes = new Set([...pecas.keys()].map((id) => "escrita-" + relatorio.chave + "-" + id));
R.escrita = { anexar, vigentes };
