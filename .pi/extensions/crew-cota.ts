import { execFile } from "node:child_process";
import * as fs from "node:fs";
import * as path from "node:path";
import { fileURLToPath } from "node:url";
import { stateFolder } from "./lib/crew-chief.ts";

const PREFIX = "anthropic-ratelimit-unified-";
const WINDOWS = ["5h", "7d"];
const HOSTS: Record<string, string> = { win32: "pc", darwin: "mac" };

type Headers = Record<string, string | undefined>;
type Window = { usado: number; reset: string | null; status: string } | null;
type Quota = {
  at: string;
  fonte: string;
  host: string;
  status: string;
  limitante: string | null;
  janelas: Record<string, Window>;
  extra: { status: string | null; reset: string | null; ligado: null; gasto_usd: null; limite_usd: null };
};

function stateDir(cwd: string): string | undefined {
  const pasta = process.env.TIME_STATE_DIR || process.env.CREW_STATE_DIR;
  if (pasta) return pasta;
  return fs.existsSync(path.join(cwd, "scripts", "crew.py")) ? stateFolder(cwd) : undefined;
}

function replaceFile(target: string, text: string): void {
  fs.mkdirSync(path.dirname(target), { recursive: true });
  const temp = `${target}.${process.pid}.tmp`;
  try {
    fs.writeFileSync(temp, text);
    fs.renameSync(temp, target);
  } catch (error) {
    fs.rmSync(temp, { force: true });
    throw error;
  }
}

function isoOf(seconds: string | undefined): string | null {
  if (!seconds || !Number.isFinite(Number(seconds))) return null;
  return new Date(Number(seconds) * 1000).toISOString().replace(/\.\d+Z$/, "Z");
}

function windowOf(headers: Headers, name: string, status: string): Window {
  const used = headers[`${PREFIX}${name}-utilization`];
  if (!used?.trim() || !Number.isFinite(Number(used))) return null;
  return { usado: Math.round(Number(used) * 100), reset: isoOf(headers[`${PREFIX}${name}-reset`]), status };
}

function quotaOf(headers: Headers): Quota | undefined {
  const status = headers[`${PREFIX}status`];
  if (!status) return undefined;
  const janelas: Record<string, Window> = {};
  for (const name of WINDOWS) janelas[name] = windowOf(headers, name, status);
  return {
    at: new Date().toISOString().replace(/\.\d+Z$/, "Z"),
    fonte: "bridge",
    host: HOSTS[process.platform] ?? "vps",
    status,
    limitante: headers[`${PREFIX}representative-claim`] ?? null,
    janelas,
    extra: {
      status: headers[`${PREFIX}overage-status`] ?? null,
      reset: isoOf(headers[`${PREFIX}overage-reset`]),
      ligado: null,
      gasto_usd: null,
      limite_usd: null,
    },
  };
}

type Used = number | null;
type Windows = { semana: Used; horas: Used };
type Accounts = {
  at: number;
  ate: number;
  claude: Used[];
  codex: Windows[];
  gemini: Windows[];
};

function percent(value: Used): string {
  return typeof value === "number" && value >= 0 && value <= 100 ? `${Math.round(value)}%` : "—";
}

function labelled(provider: string, values: string[]): string[] {
  return values.map((value, i) => `${provider}${values.length > 1 ? ` ${i + 1}` : ""} ${value}`);
}

function both(w: Windows): string {
  return `${percent(w.semana)}/${percent(w.horas)}`;
}

function codexOf(codex: Windows[], registry: any): string[] {
  const values = codex.map((w) => (w.horas != null && w.horas > 80 ? both(w) : percent(w.semana)));
  const oauth = (provider: string) => registry?.isUsingOAuth?.({ provider });
  if (!values.length && oauth("openai-codex")) values.push("—");
  if (oauth("openai")) values.splice(1, 0, "—");
  return values;
}

function namedOnce(provider: string, lines: string[]): string[] {
  return lines.map((line, i) => (i ? line.slice(provider.length + 1) : line));
}

function fitted(title: string, groups: [string, string[]][]): string {
  const lines = groups.flatMap(([, own]) => own);
  const full = `${title}: ${lines.join(" · ")}`;
  if (!(full.length > process.stdout.columns)) return full;
  const compact = `${title} ${lines.join(" ")}`;
  if (!(compact.length > process.stdout.columns)) return compact;
  return `${title} ${groups.flatMap(([provider, own]) => namedOnce(provider, own)).join(" ")}`;
}

function footerOf(accounts: Accounts, registry: any): string | undefined {
  const values: [string, string[]][] = [
    ["Claude", accounts.claude.map(percent)],
    ["Codex", codexOf(accounts.codex, registry)],
    ["Gemini", accounts.gemini.map(both)],
  ];
  const groups = values.map(([provider, own]): [string, string[]] => [provider, labelled(provider, own)]);
  const lines = groups.flatMap(([, own]) => own);
  if (!lines.length) return;
  const title = lines.some((line) => line.includes("/")) ? "Uso 7d/5h" : "Uso 7d";
  return fitted(title, groups);
}

function reading(text: string): Accounts | undefined {
  try {
    const data = JSON.parse(text);
    if (![data.claude, data.codex, data.gemini].every(Array.isArray)) return;
    if (![...data.gemini, ...data.codex].every((g: unknown) => g && typeof g === "object")) return;
    if (Number.isFinite(data.ate) && data.ate * 1000 > Date.now()) return data;
  } catch {
    return;
  }
}

function save(dir: string, quota: Quota): void {
  try {
    replaceFile(path.join(dir, "_cota.json"), JSON.stringify(quota));
  } catch {
    return;
  }
}

const ROOT = fileURLToPath(new URL("../../", import.meta.url));
const PYTHON = process.platform === "win32" ? "python" : "python3";

export default function (pi: any) {
  let accounts: Accounts = { at: 0, ate: 0, claude: [], codex: [], gemini: [] };
  let bridgeAt = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let child: ReturnType<typeof execFile> | undefined;
  let closed = false;

  const render = (ctx: any) => ctx.ui.setStatus("cota", footerOf(accounts, ctx.modelRegistry));
  const refresh = (ctx: any) => {
    const options = { cwd: ROOT, timeout: 30000, windowsHide: true };
    child = execFile(PYTHON, ["-m", "scripts.crew_cota_inline"], options, (error, stdout) => {
      if (closed) return;
      const next = error ? undefined : reading(stdout);
      if (next) {
        if (bridgeAt >= next.at) next.claude[0] = accounts.claude[0];
        accounts = next;
      }
      render(ctx);
      timer = setTimeout(
        () => {
          accounts.claude.fill(null);
          accounts.codex.fill({ semana: null, horas: null });
          accounts.gemini.fill({ semana: null, horas: null });
          render(ctx);
          refresh(ctx);
        },
        next ? next.ate * 1000 - Date.now() + 50 : 60000,
      );
      timer.unref();
    });
  };

  pi.on("session_start", (_event: any, ctx: any) => {
    if ((!ctx.mode || ctx.mode === "tui") && stateDir(ctx.cwd)) refresh(ctx);
  });
  pi.on("session_shutdown", () => {
    closed = true;
    clearTimeout(timer);
    child?.kill();
  });
  pi.on("after_provider_response", (event: any, ctx: any) => {
    const dir = stateDir(ctx.cwd);
    const quota = dir ? quotaOf(event.headers ?? {}) : undefined;
    if (!dir || !quota) return;
    save(dir, quota);
    bridgeAt = Date.now() / 1000;
    accounts.claude[0] = quota.janelas["7d"]?.usado ?? null;
    render(ctx);
  });
}
