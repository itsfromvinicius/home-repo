const LIMITE = 3;

const abertoNoX = (item) => item.abertos.length > 0;

function escolher(itens, jaDestacados) {
  const motivo = (item) => typeof item.contribuicao === "string" && item.contribuicao;
  const mantidos = itens.filter((item) => !motivo(item) && jaDestacados.has(item.id) && abertoNoX(item));
  const novos = itens.filter(motivo).slice(0, Math.max(0, LIMITE - mantidos.length));
  const ids = new Set([...mantidos, ...novos].map((item) => item.id));
  for (const id of ids) jaDestacados.add(id);
  return ids;
}

export function listaDeRespostas(itens, cartao, aberta, memoria) {
  if (!itens.length) return "";
  const ids = escolher(itens, memoria.jaDestacados);
  const escolhidos = itens.filter((item) => ids.has(item.id));
  const acabaram = memoria.haviaDestaque && !escolhidos.length;
  memoria.haviaDestaque = escolhidos.length > 0;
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
  const expandir = acabaram || (aberta ?? (!escolhidos.length || outros.some(abertoNoX)));
  const demais = outros.length
    ? `<details id="demais-sugestoes"${expandir ? " open" : ""}><summary>Demais sugestões (${outros.length})</summary>${outros.map((item) => cartao(item)).join("")}</details>`
    : "";
  return `<section aria-labelledby="contribuicao"><h2 id="contribuicao">Com contribuição própria</h2>${topo}</section>${diretas}${demais}`;
}
