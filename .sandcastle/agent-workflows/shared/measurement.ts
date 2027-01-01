import type { AgentProvider } from "@ai-hero/sandcastle";
import { writeFileSync } from "node:fs";

type Reading = Record<string, number | string | undefined>;
const count = (n: unknown) => (typeof n === "number" && Number.isSafeInteger(n) && n >= 0 ? n : undefined);
const model = (name: unknown) =>
  typeof name === "string" && /^claude-(sonnet|haiku|opus)-[0-9-]{1,16}$/.test(name) ? name : undefined;

const microusd = (usd: unknown) => {
  const value = typeof usd === "number" ? count(Math.round(usd * 1_000_000)) : undefined;
  return value || undefined;
};

const total = (rows: Reading[], key: string) => {
  const values = rows.map((row) => count(row[key]));
  if (!values.length || values.includes(undefined)) return undefined;
  return values.reduce<number>((sum, value) => sum + value!, 0);
};

function totals(event: Record<string, unknown>) {
  const models = (event.modelUsage ?? {}) as Record<string, Reading>;
  const rows = Object.values(models);
  return {
    entrada: total(rows, "inputTokens"),
    cache_escrito: total(rows, "cacheCreationInputTokens"),
    cache_lido: total(rows, "cacheReadInputTokens"),
    saida: total(rows, "outputTokens"),
    api_ms: count(event.duration_api_ms),
    tabela_microusd: microusd(event.total_cost_usd),
  };
}

function context(usage?: Reading) {
  const sizes = [usage?.input_tokens, usage?.cache_creation_input_tokens, usage?.cache_read_input_tokens];
  if (!sizes.every((n) => count(n) !== undefined)) return undefined;
  return sizes.reduce<number>((sum, n) => sum + Number(n), 0);
}

function updateContext(reading: Reading, size: number | undefined, first: boolean) {
  if (first) reading.contexto_inicio = size;
  reading.contexto_fim = size;
  const peak = count(reading.contexto_pico);
  if (first) reading.contexto_pico = size;
  else reading.contexto_pico = size === undefined || peak === undefined ? undefined : Math.max(peak, size);
}

type Block = { type?: string; id?: string; name?: string; tool_use_id?: string };
type Event = { parent_tool_use_id?: string; message?: { content?: Block[] | string } };

function waiting(reading: Reading) {
  const open = new Set<string>();
  let since = 0;
  const start = (id: string) => {
    if (!open.size) since = Date.now();
    open.add(id);
  };
  const finish = (id: string) => {
    if (open.delete(id) && !open.size) reading.espera_ms = Number(reading.espera_ms ?? 0) + Date.now() - since;
  };
  return (event: Event) => {
    const content = event.parent_tool_use_id ? undefined : event.message?.content;
    for (const block of Array.isArray(content) ? content : []) {
      if (block.type === "tool_use" && block.name === "Bash") start(block.id!);
      if (block.type === "tool_result") finish(block.tool_use_id!);
    }
  };
}

type Call = { id?: string; usage?: Reading; model?: unknown };

function calling(reading: Reading) {
  const calls = new Set<string>();
  return ({ id, usage, model: name }: Call) => {
    if (!id || calls.has(id)) return false;
    calls.add(id);
    reading.chamadas = calls.size;
    reading.modelo = model(name);
    reading.espera_ms ??= 0;
    updateContext(reading, context(usage), calls.size === 1);
    Object.assign(reading, totals({}));
    return true;
  };
}

export function observe(save: (reading: Reading) => void, effort?: string) {
  const reading: Reading = { esforco: effort };
  const wait = waiting(reading);
  const call = calling(reading);
  return (line: string) => {
    try {
      if (!line.startsWith("{")) return;
      const event = JSON.parse(line);
      wait(event);
      if (event.type === "result") {
        Object.assign(reading, totals(event));
      } else if (event.type === "assistant" && !event.parent_tool_use_id) {
        if (!call(event.message)) return;
      } else if (event.type !== "user") return;
      save({ ...reading });
    } catch {
      return;
    }
  };
}

export function measured<T extends AgentProvider>(agent: T): T {
  const file = process.env.FABRICA_MEDIDA;
  if (!file || !agent) return agent;
  let effort: string | undefined;
  const read = observe((data) => writeFileSync(file, JSON.stringify({ ...data, esforco: effort })));
  return {
    ...agent,
    buildPrintCommand(options) {
      const command = agent.buildPrintCommand(options);
      effort = command.command.match(/ --effort (low|medium|high|xhigh|max)\b/)?.[1];
      return command;
    },
    parseStreamLine(line) {
      read(line);
      return agent.parseStreamLine(line);
    },
  };
}
