import {
  S,
  adiado,
  caminhoDe,
  falhas,
  horaEm,
  icone,
  limpo,
  nomeDia,
  oQueMudou,
  parado,
  pelo,
  quando,
  situacao,
} from "./nucleo.mjs";

export const noRobo = (p) => p.caminho === "site";
const comoSai = (p) => (noRobo(p) ? "Reservado" : "Sai");
export function comEscritor(p) {
  if (p.guardado) return "Ainda neste aparelho";
  if (p.espera_cota * 1000 > Date.now()) return `Esperando cota até ${horaEm(p.espera_cota * 1000)}`;
  return p.recebido ? "O escritor recebeu" : "Indo para o escritor";
}
const ESTADOS = {
  marcado: (p) => `${parado() ? "Parado, era para" : comoSai(p)} ${quando(p)}`,
  mao: () => "Você está postando",
  duvida: (p) => (p.robo?.estado === "duvida" ? "NÃO SEI: confira no X" : "Não sei, confira"),
  robo: () => "Postando agora",
  falhou: (p) => p.saida?.frase ?? `Não saiu ${quando(p)}`,
  mudando: comEscritor,
  saiu: (p) => `Saiu ${quando(p)}`,
  decidir: (p) => (p.estado === "aprovado" ? "Você já aprovou" : p.anterior ? "Revisado" : "Falta decidir"),
};
export const estadoDe = (p) => ESTADOS[situacao(p)](p);

export const nota = (texto, classe = "") => `<p class="recado ${classe}">${texto}</p>`;
const entre = (lista) => lista.map((t) => `“${limpo(t)}”`).join(", ");
function pedidos(p) {
  const locais = p.comentarios.filter((c) => c.alvo !== "barra");
  const desta = locais.filter((c) => c.versao === undefined || c.versao === p.versao);
  const textos = entre((desta.length ? desta : locais.slice(-1)).map((c) => c.comentario));
  return textos ? `<b>Você pediu:</b> ${textos}. ` : "";
}
function notasDaBarra(p) {
  return p.comentarios
    .filter((c) => c.alvo === "barra")
    .map((c) => {
      const origem = c.origem === "manual" ? "Tela manual" : `Versão ${limpo(c.versao)}`;
      return nota(`<b>${origem}:</b> ${c.so_imagem ? "(só imagem)" : entre([c.comentario])}`);
    })
    .join("");
}
const RECADOS = {
  mao: (p) =>
    nota(
      `Até você responder, nenhum outro caminho envia este post.${p.saida?.falhas?.length ? ` <b>${limpo(p.saida.falhas.join(", "))}.</b>` : ""}`,
    ),
  duvida: (p) =>
    nota(
      p.robo?.estado === "duvida"
        ? limpo(p.robo.frase)
        : `<b>Pode já ter saído.</b> A fila inteira espera. ${limpo((p.saida?.falhas ?? []).join(", "))}`,
      "ruim",
    ),
  robo: (p) => nota(limpo(p.robo.frase)),
  falhou: (p) =>
    nota(`<b>${limpo(estadoDe(p))}.</b> ${limpo((p.saida?.falhas ?? []).join(", ") || p.agenda.aviso)}`, "ruim"),
  mudando: (p) => nota(`${pedidos(p)}${comEscritor(p)}. Ele só sai depois do seu novo sim.`),
  decidir: (p) =>
    (p.estado === "aprovado" ? nota("<b>Você já aprovou.</b> Falta marcar.") : "") +
    (adiado(p)
      ? nota("<b>Ficou para depois nesta rodada.</b>")
      : p.retomada && p.estado !== "aprovado"
        ? nota("<b>De volta para decidir.</b>")
        : "") +
    (p.anterior && p.mudou
      ? `<details class="recado"><summary><b>Revisado. Mudou:</b> ${limpo(oQueMudou(p))}</summary><button data-a="antes" data-id="${limpo(p.id)}">Ver como era</button></details>`
      : ""),
  marcado: (p) => (noRobo(p) && !parado() ? reserva(p) : semSaida(p)),
  saiu: (p) =>
    p.saida?.frase
      ? nota(
          `<b>${limpo(p.saida.frase)}</b>${p.saida.falhas.length ? `: ${limpo(p.saida.falhas.join(", "))}` : ""}`,
          p.saida.falhas.length ? "ruim" : "",
        )
      : "",
};
const comeca = (m) => (m > 0 ? `<b>Começa em ${m} min.</b> ` : "<b>Começa agora.</b> ");
function reserva(p) {
  const { em_min: min, aviso, segura } = p.agenda;
  if (segura)
    return nota(`<b>Não vai sair: ${limpo(segura)}.</b> Se ainda quer, toque na hora e escolha de novo.`, "ruim");
  const falta = aviso ? ` <b>Agora falta: ${limpo(aviso)}.</b>` : "";
  return nota(
    `<b>Reservado: ${quando(p)}, pelo Robô, na VPS.</b> ${min === null || min === undefined ? "" : comeca(min)}Sai sem precisar do seu PC.${falta}`,
    aviso ? "ruim" : "",
  );
}
export function porqueNaoSai(p) {
  if (p.guardado) return "está guardado só neste aparelho";
  if (p.agenda.segura) return p.agenda.segura;
  return p.agenda.sai_sozinho ? "" : p.agenda.aviso || "o envio está desligado ou a fila está travada";
}
function semSaida(p) {
  if (p.guardado) return nota("<b>Guardado só neste aparelho.</b> Vale quando a internet voltar.");
  return p.agenda.sai_sozinho || parado()
    ? ""
    : nota(
        `<b>Marcado, mas ainda não sai sozinho.</b> ${limpo(p.agenda.aviso || "O envio está desligado ou a fila está travada.")}`,
        "ruim",
      );
}
const roboNaoSaiu = (p) =>
  p.robo?.estado === "nao_saiu" && situacao(p) === "decidir" ? nota(limpo(p.robo.frase), "ruim") : "";
const naoCancelou = () => nota("<b>Ainda não cancelou. O post pode sair.</b> Sem resposta do servidor.", "ruim");
function naoMarcou(p) {
  const { dia, hora } = p.pendente;
  const feito = p.agenda ? ` Continua confirmado só ${quando(p)}.` : "";
  return nota(
    `<b>Ainda não ${p.agenda ? "mudou a hora" : "reservou"}.</b> Sem resposta do servidor para ${nomeDia(dia)}, ${hora}.${feito}`,
    "ruim",
  );
}
export const esperaServidor = (p) => Boolean(p.tirando || p.pendente);
function semResposta(p) {
  if (p.tirando || p.pendente?.acao === "tirar") return naoCancelou(p);
  return p.pendente ? naoMarcou(p) : "";
}

const conectar = (f) => (f.id === "conta" ? ' <a href="../conectar">Conectar</a>' : "");
function checks(p) {
  if (esperaServidor(p) || !["decidir", "marcado", "falhou"].includes(situacao(p))) return "";
  const c = caminhoDe(p);
  const itens = falhas(p).map((f) => nota(`${limpo(f.frase)}${conectar(f)}`, f.bloqueia ? "barra" : ""));
  if (c && !c.pronto)
    itens.unshift(
      nota(`<b>${limpo(c.nome)}: ${limpo(c.motivo)}.</b> Toque em “${pelo(p)}” embaixo e escolha outro`, "barra"),
    );
  return itens.join("");
}

export function recado(p) {
  const notas = notasDaBarra(p);
  if (S.trocou?.id === p.id)
    return nota("<b>O texto mudou enquanto você lia.</b> Leia a parte marcada antes de tocar.", "aviso-troca") + notas;
  return (semResposta(p) || roboNaoSaiu(p) + (RECADOS[situacao(p)]?.(p) ?? "")) + notas + checks(p);
}

export function faixas(guardadas, quantos, presos) {
  const partes = [];
  if (parado())
    partes.push(
      `<p class="faixa parada"><span><b>Envio parado.</b> Nada sai sozinho.</span><button data-a="soltar" ${S.semRede ? "disabled" : ""}>Voltar a enviar</button></p>`,
    );
  if (presos.length)
    partes.push(
      `<p class="faixa parada"><span><b>Fila travada.</b> Não sei se um post saiu.</span><button data-a="focar" data-id="${limpo(presos[0].id)}">Ver</button></p>`,
    );
  if (S.so)
    partes.push(
      `<p class="faixa"><span>Só os posts deste link: <b>${quantos} para decidir</b></span><button data-a="verTodos">Ver todos</button></p>`,
    );
  if (S.semRede) {
    const texto = guardadas
      ? `${guardadas} ${guardadas > 1 ? "mudanças guardadas" : "mudança guardada"} aqui. Só vale quando a internet voltar.`
      : "O que já está marcado sai na hora.";
    partes.push(`<p class="faixa">${icone("sem")}<span><b>Sem internet.</b> ${texto}</span></p>`);
  }
  return partes.join("");
}
