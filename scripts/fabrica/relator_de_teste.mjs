const situacao = (tipo, dados) => {
  if (tipo === "test:pass") return "passou";
  return dados.details.error.cause?.code === "ERR_ASSERTION" ? "asserção" : "erro";
};

export default async function* relator(eventos) {
  for await (const { type, data } of eventos) {
    if (type !== "test:pass" && type !== "test:fail") continue;
    if (data.details.type === "suite" || data.skip !== undefined || data.todo !== undefined) continue;
    yield `${JSON.stringify([data.name, situacao(type, data)])}\n`;
  }
}
