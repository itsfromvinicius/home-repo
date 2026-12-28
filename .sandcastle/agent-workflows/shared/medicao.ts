import { execFileSync } from "node:child_process";
import * as fs from "node:fs";
import * as path from "node:path";

export type Etapa = "exploracao" | "implementacao" | "revisao" | "retrabalho" | "atualizacao";

type Estado = "ok" | "falha" | "inconclusivo";
type Leitura = number | null;
type Objeto = Record<string, unknown>;

const TOKENS = {
  entrada: ["inputTokens", "input_tokens"],
  saida: ["outputTokens", "output_tokens"],
  cache_escrito: ["cacheCreationInputTokens", "cache_creation_input_tokens"],
  cache_lido: ["cacheReadInputTokens", "cache_read_input_tokens"],
} as const;

type Campo = keyof typeof TOKENS;
type Tokens = Record<Campo, Leitura>;

interface Fluxo {
  modelo: string | null;
  esforco: string | null;
  pendente: boolean;
  perdida: boolean;
  chamadas: Map<string, Objeto | null>;
  resultados: { sessao: string; dado: Objeto }[];
}

const numero = (value: unknown): Leitura =>
  Number.isSafeInteger(value) && (value as number) >= 0 ? (value as number) : null;

const objeto = (value: unknown): Objeto | null =>
  typeof value === "object" && value !== null ? (value as Objeto) : null;

const somar = (valores: Leitura[]): Leitura =>
  valores.length && valores.every((v) => v !== null) ? valores.reduce<number>((a, b) => a + (b as number), 0) : null;

const nomeDeModelo = (value: unknown): string | null =>
  typeof value === "string" && /^claude-(opus|sonnet|haiku|fable)(-\d+){1,3}(\[1m\])?$/.test(value) ? value : null;

const tokens = (ler: (campo: Campo) => Leitura): Tokens =>
  Object.fromEntries(Object.keys(TOKENS).map((campo) => [campo, ler(campo as Campo)])) as Tokens;

const usoZerado = (dado: Objeto): boolean =>
  dado.subtype === "error_during_execution" && Object.values(TOKENS).every(([, k]) => !objeto(dado.usage)?.[k]);

function anotar(fluxo: Fluxo, dado: Objeto): boolean {
  if (dado.type === "system" && dado.subtype === "init") {
    fluxo.perdida ||= fluxo.pendente;
    fluxo.pendente = true;
    fluxo.modelo = nomeDeModelo(dado.model);
    return true;
  }
  const mensagem = objeto(dado.message);
  if (dado.type === "assistant" && typeof mensagem?.id === "string") {
    const nova = !fluxo.chamadas.has(mensagem.id);
    const principal = !dado.parent_tool_use_id;
    fluxo.chamadas.set(mensagem.id, principal ? (objeto(mensagem.usage) ?? {}) : null);
    return nova;
  }
  if (dado.type === "result" && !usoZerado(dado)) {
    fluxo.pendente = false;
    fluxo.resultados.push({ sessao: String(dado.session_id), dado });
    return true;
  }
  return false;
}

const principais = (fluxo: Fluxo): Objeto[] =>
  [...fluxo.chamadas.values()].filter((uso): uso is Objeto => uso !== null);

function contexto(fluxo: Fluxo) {
  const tamanhos = principais(fluxo).map((uso) =>
    somar([uso.input_tokens, uso.cache_creation_input_tokens, uso.cache_read_input_tokens].map(numero)),
  );
  const completo = tamanhos.length > 0 && tamanhos.every((t) => t !== null);
  return {
    contexto_inicial: tamanhos[0] ?? null,
    contexto_final: tamanhos.at(-1) ?? null,
    contexto_pico: completo ? Math.max(...(tamanhos as number[])) : null,
  };
}

function tokensDaSessao(resultados: Objeto[]): Tokens {
  const porModelo = Object.values(objeto(resultados.at(-1)?.modelUsage) ?? {});
  if (porModelo.length) {
    return tokens((campo) => somar(porModelo.map((uso) => numero(objeto(uso)?.[TOKENS[campo][0]]))));
  }
  return tokens((campo) => somar(resultados.map((r) => numero(objeto(r.usage)?.[TOKENS[campo][1]]))));
}

function consumoCompleto(fluxo: Fluxo) {
  const sessoes = new Map<string, Objeto[]>();
  for (const { sessao, dado } of fluxo.resultados) {
    sessoes.set(sessao, [...(sessoes.get(sessao) ?? []), dado]);
  }
  const porSessao = [...sessoes.values()].map(tokensDaSessao);
  return {
    ...tokens((campo) => somar(porSessao.map((sessao) => sessao[campo]))),
    api_ms: somar([...sessoes.values()].map((r) => numero(r.at(-1)?.duration_api_ms))),
  };
}

function consumoParcial(fluxo: Fluxo) {
  const usos = principais(fluxo);
  return {
    ...tokens((campo) => (campo === "saida" ? null : somar(usos.map((uso) => numero(uso[TOKENS[campo][1]]))))),
    api_ms: null,
  };
}

function cobertura(fluxo: Fluxo): "completa" | "parcial" | "ausente" {
  if (fluxo.resultados.length && !fluxo.pendente && !fluxo.perdida) {
    return "completa";
  }
  return fluxo.chamadas.size ? "parcial" : "ausente";
}

function metricas(fluxo: Fluxo, duracao: number) {
  const consumo = cobertura(fluxo) === "completa" ? consumoCompleto(fluxo) : consumoParcial(fluxo);
  const taxa = consumo.saida !== null && consumo.api_ms ? Math.round((consumo.saida * 1e6) / consumo.api_ms) : null;
  return {
    duracao_ms: duracao,
    fila_ms: null,
    preparo_ms: null,
    chamadas: fluxo.chamadas.size || null,
    ...contexto(fluxo),
    ...consumo,
    taxa_saida_militokens_s: taxa,
  };
}

function tarefas(lote: string | null): number[] | null {
  const unica = Number(process.env.PR_NUMBER || process.env.ISSUE_NUMBER);
  if (unica) {
    return [unica];
  }
  if (!lote) {
    return null;
  }
  try {
    const itens = JSON.parse(fs.readFileSync(lote, "utf8")) as { number: unknown }[];
    return itens.map((item) => numero(item.number)).filter((n): n is number => n !== null);
  } catch {
    return null;
  }
}

function versao(): string | null {
  try {
    return execFileSync("git", ["rev-parse", "HEAD"], { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] }).trim();
  } catch {
    return null;
  }
}

function identidade(etapa: Etapa, lote: string) {
  const { GITHUB_RUN_ID: execucao, GITHUB_RUN_ATTEMPT: repeticao } = process.env;
  return {
    schema: 1,
    etapa,
    tarefa: tarefas(etapa === "exploracao" ? lote : null),
    versao: versao(),
    tentativa: execucao && repeticao ? `${execucao}.${repeticao}` : null,
    utc: new Date().toISOString(),
  };
}

function gravar(registro: object): void {
  const destino = path.join(process.env.OUTPUT_DIR ?? "/tmp", "medicao.json");
  fs.mkdirSync(path.dirname(destino), { recursive: true });
  fs.writeFileSync(`${destino}.parcial`, JSON.stringify(registro, null, 2));
  fs.renameSync(`${destino}.parcial`, destino);
}

function semInterromper(medir: () => void): void {
  try {
    medir();
  } catch (error) {
    console.error(`Measurement failed, the task goes on: ${(error as Error).name}`);
  }
}

export function criarMedicao(etapa: Etapa, lote = "/tmp/explore/issues.json") {
  const comeco = performance.now();
  const fluxo: Fluxo = {
    modelo: null,
    esforco: null,
    pendente: false,
    perdida: false,
    chamadas: new Map(),
    resultados: [],
  };
  let fixos: ReturnType<typeof identidade> | undefined;
  const salvar = (estado: Estado) =>
    semInterromper(() => {
      fixos ??= identidade(etapa, lote);
      gravar({
        ...fixos,
        estado,
        cobertura: cobertura(fluxo),
        modelo: fluxo.modelo,
        esforco: fluxo.esforco,
        metricas: metricas(fluxo, Math.round(performance.now() - comeco)),
      });
    });
  salvar("inconclusivo");
  return {
    linha(texto: string): void {
      let mudou = false;
      semInterromper(() => {
        mudou = texto.startsWith("{") && anotar(fluxo, JSON.parse(texto) as Objeto);
      });
      if (mudou) {
        salvar("inconclusivo");
      }
    },
    esforco(value: string | undefined): void {
      fluxo.esforco = value ?? null;
    },
    encerrar: salvar,
  };
}

let atual: ReturnType<typeof criarMedicao> | undefined;

export function medirEtapa(etapa: Etapa): void {
  const medicao = criarMedicao(etapa);
  atual = medicao;
  process.once("exit", (codigo) => medicao.encerrar(codigo === 0 ? "ok" : "falha"));
}

export function observar<T extends { parseStreamLine(line: string): unknown }>(
  agent: T,
  esforco: string | undefined,
): T {
  if (typeof agent?.parseStreamLine !== "function") {
    return agent;
  }
  return {
    ...agent,
    parseStreamLine(line: string) {
      atual?.esforco(esforco);
      atual?.linha(line);
      return agent.parseStreamLine(line);
    },
  };
}
