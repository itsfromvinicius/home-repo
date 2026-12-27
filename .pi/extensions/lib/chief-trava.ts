export const TETO_SEGUNDOS = 120;
const SLEEP_MAXIMO = 20;
const SLEEP_DE_AGENTE = 30;

export const SAIDA =
  'Rode em segundo plano e siga com o dono: `python3 scripts/crew.py avise --nome "o que é" -- <comando>`. ' +
  "O aviso com o resultado chega sozinho quando acabar; não fique perguntando se já acabou. " +
  "Com laço ou pipe: `avise -- bash -c '...'`. Para juntar PR: `crew.py mesclar <repo>#N <SHA>`.";

export const SAIDA_DO_MERGE =
  "Use `python3 scripts/crew.py mesclar <repo>#N <SHA conferido>`: o vigia junta quando tudo ficar verde e avisa. " +
  "Se um check antigo ficou vermelho ou cancelado, rode-o de novo com `gh run rerun`, um por vez. Passar por cima da proteção é só com o dono, clicando no GitHub.";

export const SAIDA_DO_AGENTE =
  "Esperar não gasta modelo quando um comando só espera: rode em primeiro plano `gh run watch <id> --exit-status`, `gh pr checks <N> --watch`, " +
  "`python3 ~/home-repo/scripts/crew.py pronto --pr N`, `tail --pid=<pid> -f /dev/null` (processo) ou `curl --retry 30 --retry-delay 1 --retry-connrefused <url>` (servidor). " +
  "Dê ao comando um limite de até 20 min (`timeout 20m <comando>`): enquanto espera, os recados ficam presos na fila. " +
  "`crew.py avise` é só do chief: worker espera no próprio terminal.";

const INICIO = String.raw`(?<=(?:^|[;&|({!\n]|\b(?:do|then|else|time)|\s-\w*c|\bssh\s[^\n;&|]*\s)\s*)`;
const LACO = new RegExp(
  String.raw`${INICIO}(?:for|while|until)\b(?:(?!${INICIO}(?:for|while|until|done)\b)[\s\S])*${INICIO}done\b`,
  "g",
);

const FIM = String.raw`(?=[;\n&|]|$)`;
const TEXTO = String.raw`'[^']*'|"(?:\\.|[^"\\])*"`;

const ABRE_SHELL = /(?:^|[;&|]|\s)(?:bash|sh|ssh)\b[^;&|]*$/;
const ESCREVE_SCRIPT = />\s*\S+\.sh\b/;

function semHeredoc(comando: string, executa: (linha: string, antes: string) => boolean): string {
  return comando.replace(
    /^([^\n]*)<<-?[ \t]*(['"]?)(\w+)\2([^\n]*)\n([\s\S]*?)\n[ \t]*\3[ \t]*(?=\n|$)/gm,
    (...partes) => {
      const [, antes, , , depois, corpo] = partes;
      return executa(`${antes}${depois}`, antes) ? `${antes}${depois}\n${corpo}` : `${antes}${depois}`;
    },
  );
}

function semAspas(comando: string): string {
  const executado = new RegExp(String.raw`(\b(?:bash|sh)\s+-\w*c\s+|\bssh\s+[^'"\n;|&]*\s)(${TEXTO})|(${TEXTO})`, "g");
  return comando.replace(executado, (_tudo, abre, corpo) => (abre ? `${abre}(${corpo.slice(1, -1)})` : "Q"));
}

function semDestacado(comando: string): string {
  const resto = String.raw`(?:${TEXTO}|\\\n|[^;\n&|'"])*`;
  return comando
    .replace(new RegExp(String.raw`\bcrew\.py["']?\s+avise\b${resto}`, "g"), " ")
    .replace(new RegExp(String.raw`\btimeout\s+(?:-\S+\s+)*1?\ds?\s${resto}`, "g"), " ")
    .replace(new RegExp(String.raw`\bsystemd-run\b${resto}`, "g"), (trecho) =>
      /\s--(?:scope|wait|pipe|pty)\b/.test(trecho) ? trecho : " ",
    );
}

function semParenteses(comando: string): string {
  let antes = comando;
  for (;;) {
    const depois = antes.replace(/\$\(([^()]*)\)|\(([^()]*)\)([^\n;&|()]*&(?!&))?/g, (_tudo, trocado, corpo, fundo) =>
      fundo ? " " : ` ${trocado ?? corpo} `,
    );
    if (depois === antes) return depois;
    antes = depois;
  }
}

function semFundo(comando: string): string {
  return semParenteses(comando)
    .replace(/\b(?:for|while|until)\b(?:(?!\bdone\b)[\s\S])*\bdone\b[^\n;&|]*&(?!&)/g, " ")
    .replace(/(^|[\n;]|(?<!&)&(?!&))(?:[^\n;&]|&&)*(?<!&)&(?!&)/g, "$1 ");
}

function semRedirecionar(comando: string): string {
  return comando.replace(/\d?>&\d|&>>?/g, " ");
}

export function comandoLimpo(comando: string): string {
  return semFundo(
    semRedirecionar(
      semAspas(semDestacado(semRedirecionar(semHeredoc(comando, (_linha, antes) => ABRE_SHELL.test(antes))))),
    ),
  );
}

function comArgumentos(comando: string): string {
  const executado = new RegExp(
    String.raw`(\b(?:bash|sh)(?:\s+-[\w-]+|\s+pipefail)*\s+-\w*c\s+|\beval\s+|\bssh\s+[^'"\n;|&]*\s)(${TEXTO})|(${TEXTO})`,
    "g",
  );
  return comando.replace(/\\\n/g, " ").replace(executado, (_tudo, abre, corpo, solto) => {
    if (abre) return `${abre};${comArgumentos(corpo.slice(1, -1))};`;
    if (!/\s/.test(solto)) return solto[1] === "#" ? "Q" : solto.slice(1, -1);
    return solto.startsWith('"')
      ? (solto.match(/\$\([^()]*\)/g) ?? ["Q"]).map((dentro: string) => `;${dentro.slice(2, -1)};`).join(" ")
      : "Q";
  });
}

const GH_MERGE = /\bgh\s+pr\s+(?:(?:-R|--repo)[\s=]*\S+\s+)?merge\b/;
const pelaApi = (parte: string) =>
  /\bgh\s+api\b/.test(parte) && /\/pulls\/\S+\/merge\b/.test(parte) && /(?:-X|--method)[\s=]*PUT\b/i.test(parte);

function partesDe(comando: string): string[] {
  const corpo = semHeredoc(comando, (linha, antes) => ABRE_SHELL.test(antes) || ESCREVE_SCRIPT.test(linha));
  return comArgumentos(semRedirecionar(corpo))
    .split(/[;\n&|]/)
    .map((parte) => parte.replace(/(^|\s)#.*/, ""));
}

export function atalhoDeMerge(comando: string): string | undefined {
  const partes = partesDe(comando);
  if (partes.some((parte) => GH_MERGE.test(parte) && /merge\b.*\s--admin\b/.test(parte)))
    return "`gh pr merge --admin`";
  return partes.some(pelaApi) ? "`gh api …/merge`" : undefined;
}

export function recusaDaFrente(comando: string): string | undefined {
  if (/\bresponder\.py\b/.test(comando))
    return 'Só o superior fala com o dono. Mande o texto a ele: `python3 scripts/crew.py tell chief "..."`.';
  const junta = partesDe(comando).some((parte) => GH_MERGE.test(parte) || pelaApi(parte));
  return junta
    ? 'A frente junta só as PRs dela que têm volta, por `python3 scripts/crew.py mesclar <repo>#N <SHA conferido>`. O que não tem volta sobe: `python3 scripts/crew.py tell chief "SEM VOLTA ..."`.'
    : undefined;
}

function sleeps(comando: string, semNumero = SLEEP_MAXIMO): number[] {
  const unidades: Record<string, number> = { s: 1, m: 60, h: 3600, d: 86400 };
  const achados = [...comando.matchAll(/(?<!\becho\s+)\bsleep\s+(?:(\d+(?:\.\d+)?)([smhd]?)(?![\d>])|\$|Q)/g)];
  return achados.map(([, numero, unidade]) => (numero ? Number(numero) * (unidades[unidade] ?? 1) : semNumero));
}

function lacoQueEspera(comando: string): boolean {
  let resto = comando;
  for (;;) {
    const internos = resto.match(LACO);
    if (!internos) return false;
    if (internos.some((laco) => sleeps(laco).length > 0)) return true;
    resto = resto.replace(LACO, "Q");
  }
}

const PRENDEM: [RegExp, string][] = [
  [/\bgh\s+run\b[^\n;|&]*\swatch\b/, "`gh run watch`"],
  [/\bgh\s+pr\s+checks\b[^\n;|&]*--watch/, "`gh pr checks --watch`"],
  [/(?:^|[\n;&])\s*wait(?=\s*(?:[\n;|&]|$|[$%\d-]))/, "`wait`"],
  [/\btail\b[^\n;|&]*\s(?:-\w*[fF]\b|--follow|--pid)/, "`tail -f`"],
];

function mesclaQueEspera(comando: string): boolean {
  const chamada = new RegExp(String.raw`(?:^|[\s/])mescla\.sh\b[^\n;|&]*${FIM}`);
  return (
    chamada.test(comando) &&
    !/\b(?:cat|sed|rm|chmod|ls|grep|mv|cp|head|tail|git|wc|diff)\s[^\n;|&]*mescla\.sh/.test(comando)
  );
}

export function espera(comando: string): string | undefined {
  const limpo = comandoLimpo(comando);
  const preso = PRENDEM.find(([forma]) => forma.test(limpo));
  if (preso) return preso[1];
  if (mesclaQueEspera(limpo)) return "`mescla.sh`";
  if (lacoQueEspera(limpo)) return "laço com `sleep`";
  const segundos = sleeps(limpo).reduce((soma, valor) => soma + valor, 0);
  return segundos >= SLEEP_MAXIMO ? `\`sleep\` de ${segundos} s` : undefined;
}

export function recusarEspera(evento: any): { block: true; reason: string } | undefined {
  if (evento?.toolName !== "bash") return undefined;
  const limpo = comandoLimpo(String(evento.input?.command ?? ""));
  const longo = sleeps(limpo, 0).find((segundos) => segundos > SLEEP_DE_AGENTE);
  const motivo = lacoQueEspera(limpo)
    ? "laço com `sleep`"
    : longo
      ? `\`sleep\` de ${longo} s (o máximo é ${SLEEP_DE_AGENTE} s)`
      : undefined;
  return motivo ? { block: true, reason: `Nada foi rodado: ${motivo} é espera parada. ${SAIDA_DO_AGENTE}` } : undefined;
}
