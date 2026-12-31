import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { required, writeJson } from "../shared/common";
import { batch } from "./batch";

function counters(numbers: number[], file: string) {
  const rows = numbers.map((n) => {
    try {
      return JSON.parse(readFileSync(file + "." + n, "utf8"));
    } catch {
      return {};
    }
  });
  const result: Record<string, unknown> = { modelo: rows[0].modelo, esforco: rows[0].esforco };
  for (const key of ["chamadas", "entrada", "saida", "cache_escrito", "cache_lido", "api_ms", "contexto_pico"]) {
    const values = rows.map((row) => row[key]);
    if (values.every(Number.isSafeInteger))
      result[key] = key === "contexto_pico" ? Math.max(...values) : values.reduce((a, b) => a + b, 0);
  }
  if (numbers.length === 1) Object.assign(result, rows[0]);
  writeFileSync(file, JSON.stringify(result));
}

const minute = 60_000;
try {
  const issues = JSON.parse(readFileSync("/tmp/explore/issues.json", "utf8"));
  const numbers = issues.map((issue: { number: number }) => issue.number);
  const end = Number(required("EXPLORE_END"));
  if (!Number.isSafeInteger(end) || !numbers.length || !numbers.every(Number.isSafeInteger)) throw new Error();
  const worker = join(import.meta.dirname, "explore.ts");
  const refused = new Set<number>(
    issues.filter((issue: { refused?: boolean }) => issue.refused).map((issue: { number: number }) => issue.number),
  );
  const plan = await batch(numbers, worker, { tool: 6 * minute, agent: 12 * minute, end }, console.log, refused);
  writeJson("plan.json", plan);
  try {
    if (process.env.FABRICA_MEDIDA) counters(numbers, process.env.FABRICA_MEDIDA);
  } catch {
    console.log("failed Counters 0ms");
  }
} catch {
  console.log("failed Explore 0ms");
  process.exitCode = 1;
}
