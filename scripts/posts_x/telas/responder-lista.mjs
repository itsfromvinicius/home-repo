const LIMITE = 3;

export function listaDeRespostas(itens, cartao, aberta) {
  if (!itens.length) return "";
  const escolhidos = itens
    .filter((item) => typeof item.contribuicao === "string" && item.contribuicao)
    .slice(0, LIMITE);
  const ids = new Set(escolhidos.map((item) => item.id));
  const resto = itens.filter((item) => !ids.has(item.id));
  const respostas = resto
    .filter((item) => item.responderam)
    .map((item) => cartao(item))
    .join("");
  const outros = resto.filter((item) => !item.responderam);
  const topo = escolhidos.length
    ? escolhidos.map((item) => cartao(item, item.contribuicao)).join("")
    : '<p class="nada">Nenhuma sugestão com contribuição própria confirmada.</p>';
  const diretas = respostas
    ? `<section aria-labelledby="responderam"><h2 id="responderam">Responderam a você</h2>${respostas}</section>`
    : "";
  const expandir = aberta ?? escolhidos.length === 0;
  const demais = outros.length
    ? `<details id="demais-sugestoes"${expandir ? " open" : ""}><summary>Demais sugestões (${outros.length})</summary>${outros.map((item) => cartao(item)).join("")}</details>`
    : "";
  return `<section aria-labelledby="contribuicao"><h2 id="contribuicao">Com contribuição própria</h2>${topo}</section>${diretas}${demais}`;
}
