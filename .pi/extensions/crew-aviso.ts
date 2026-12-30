import { execFile } from "node:child_process";
import { randomUUID } from "node:crypto";
import * as fs from "node:fs";
import * as path from "node:path";
import { chiefFolder, inboxOf, returnOf } from "./lib/crew-chief.ts";

const POLL_MS = Number(process.env.TIME_AVISO_MS || process.env.CREW_AVISO_MS) || 2000;
const RESUMO = "[resumo]";
const ROTINA = "[rotina]";
const LOTE_MS = 15 * 60 * 1000;
const TROCA_MS = 5 * 60 * 1000;
const TENTATIVAS = 3;
const REPETIDA =
  " || REPETIDA: a entrega anterior desta fala ficou incerta. Se ela já está na conversa, não a execute de novo.";
const PARADA = `Uma fala do dono não entrou na conversa depois de ${TENTATIVAS} tentativas. Ela está guardada na caixa; confira o disco e a permissão do arquivo da conversa.`;

const sessionIdOf = (ctx: any): string | undefined => ctx?.sessionManager?.getSessionId?.();

function takeLines(inbox: string): string[] {
  const taken = `${inbox}.taken`;
  if (!fs.existsSync(inbox)) return [];
  fs.renameSync(inbox, taken);
  return fs
    .readFileSync(taken, "utf8")
    .split(/\r?\n/)
    .filter((line) => line.trim());
}

type Fala = { id: string; at: string; line: string; vezes: number; incerta: boolean; parada: boolean };

const falasOf = (inbox: string) => `${inbox}.falas`;

function readFalas(inbox: string): Fala[] {
  const file = falasOf(inbox);
  return fs.existsSync(file)
    ? fs
        .readFileSync(file, "utf8")
        .split("\n")
        .filter(Boolean)
        .map((text) => JSON.parse(text))
    : [];
}

function writeFalas(inbox: string, falas: Fala[]) {
  const file = falasOf(inbox);
  if (!falas.length) return fs.rmSync(file, { force: true });
  fs.rmSync(`${file}.nova`, { force: true });
  append(`${file}.nova`, falas);
  fs.renameSync(`${file}.nova`, file);
}

function restore(file: string, inbox: string) {
  const stored = new Set(
    readFalas(inbox)
      .filter((fala) => !fala.vezes)
      .map((fala) => fala.line),
  );
  const lines = fs.readFileSync(`${file}.taken`, "utf8").split(/\r?\n/);
  giveBack(
    file,
    lines.filter((line) => line.trim() && !stored.has(line)),
  );
}

function finish(files: string[], inbox: string, delivered: boolean) {
  for (const file of files) {
    const taken = `${file}.taken`;
    if (!fs.existsSync(taken)) continue;
    if (!delivered) restore(file, inbox);
    fs.rmSync(taken);
  }
}

function takeNotices(file: string, inbox: string) {
  const lines = takeLines(file);
  const said = lines.filter(saidByOwner);
  if (!said.length) return lines;
  const at = new Date().toISOString();
  const falas = said.map((line) => ({ id: randomUUID(), at, line, vezes: 0, incerta: false, parada: false }));
  writeFalas(inbox, [...readFalas(inbox), ...falas]);
  return lines.filter((line) => !saidByOwner(line));
}

function separateFalas(file: string, inbox: string) {
  if (!fs.existsSync(file) || !fs.readFileSync(file, "utf8").split(/\r?\n/).some(saidByOwner)) return;
  giveBack(file, takeNotices(file, inbox));
  fs.rmSync(`${file}.taken`);
}

function dropArrived(inbox: string, session: any) {
  const falas = readFalas(inbox),
    file = session.getSessionFile?.();
  if (!falas.length || (file && !fs.existsSync(file))) return;
  const entries: any[] = session.getEntries?.() ?? [];
  const arrived = new Set(
    entries.flatMap(
      (entry) => (entry.type === "custom_message" && entry.customType === "time" && entry.details?.falas) || [],
    ),
  );
  const waiting = falas.filter((fala) => !arrived.has(fala.id));
  if (waiting.length < falas.length) writeFalas(inbox, waiting);
}

const prefix = "[time] aviso automático: ";
const urgent = new Set(["spawn_failed", "gone", "maquina_muda", "main_vermelha"]);

function batch(line: string): any[] {
  try {
    return line.startsWith(prefix + "[{") ? JSON.parse(line.slice(prefix.length)) : [];
  } catch {
    return [];
  }
}
const plain = (e: any) => prefix + (e.motivo ? e.motivo + ": " : "") + e.texto;

const readable = (line: string): string[] => (batch(line).length ? batch(line).map(plain) : [line]);

function append(file: string, items: object[]) {
  const open = fs.openSync(file, "a");
  try {
    fs.writeSync(open, items.map((item) => JSON.stringify(item) + "\n").join(""));
    fs.fsyncSync(open);
  } finally {
    fs.closeSync(open);
  }
}

function waited(text: string): { at: string; line: string } {
  try {
    return JSON.parse(text);
  } catch {
    return { at: new Date(0).toISOString(), line: text };
  }
}

function waitingIn(file: string) {
  return fs.existsSync(file) ? fs.readFileSync(file, "utf8").split("\n").filter(Boolean).map(waited) : [];
}

function waitingFor(inbox: string) {
  const waiting = waitingIn(`${inbox}.espera`);
  const due = waiting.length > 0 && Math.abs(Date.now() - Date.parse(waiting[0].at)) >= LOTE_MS;
  return { held: waiting.map((item) => item.line), due };
}

function giveBack(inbox: string, notices: string[]) {
  if (notices.length) fs.appendFileSync(inbox, notices.join("\n") + "\n");
}

function hold(inbox: string, lines: string[]) {
  const at = new Date().toISOString();
  append(
    `${inbox}.espera`,
    lines.map((line) => ({ at, line })),
  );
  append(
    path.join(path.dirname(inbox), "rotina.jsonl"),
    lines.flatMap(readable).map((texto) => ({ at, texto })),
  );
}

const fromOwnerPage = (line: string) => /^\[(?:mesa|superior)\]/.test(line);
const saidByOwner = (line: string) =>
  /^\[superior\]|^\[mesa\] (D\d+ \(|(\([^)]*\) )?(o dono|resposta do dono) )/.test(line);
const reportsError = (line: string) =>
  /^\[mesa\] (\([^)]*\) o dono relatou ERRO|o dono escreveu na página dele \([^)]*\), com ERRO)/.test(line);

const errorsFirst = (falas: Fala[]) => [
  ...falas.filter((fala) => reportsError(fala.line)),
  ...falas.filter((fala) => !reportsError(fala.line)),
];

type Send = (text: string, triggerTurn?: boolean, deliverAs?: "steer" | "followUp", details?: object) => Promise<void>;

const needsNow = (line: string) => fromOwnerPage(line) || batch(line).some((e) => urgent.has(e.kind));

function splitUrgent(lines: string[]) {
  const keep: string[] = [],
    now: string[] = [];
  for (const line of lines) {
    const items = batch(line);
    if (!items.length) (fromOwnerPage(line) ? now : keep).push(line);
    const rest = items.filter((e) => !urgent.has(e.kind));
    now.push(...items.filter((e) => urgent.has(e.kind)).map(plain));
    if (rest.length) keep.push(prefix + JSON.stringify(rest));
  }
  return { keep, now };
}

async function sendFalas(
  inbox: string,
  lost: boolean,
  send: Send,
  warn: () => void,
): Promise<"nada" | "falhou" | "foi"> {
  const falas = readFalas(inbox);
  const due = falas.filter((fala) => !fala.parada && (lost || !fala.incerta));
  if (!due.length) return "nada";
  const now = errorsFirst(due.filter((fala) => fala.vezes < TENTATIVAS));
  const before = now.map((fala) => fala.incerta);
  const content = now.map((fala) => fala.line + (fala.incerta ? REPETIDA : "")).join("\n");
  for (const fala of due) {
    if (now.includes(fala)) Object.assign(fala, { vezes: fala.vezes + 1, incerta: true });
    else fala.parada = true;
  }
  writeFalas(inbox, falas);
  if (now.length < due.length) warn();
  if (!now.length) return "nada";
  try {
    await send(content, true, "steer", { falas: now.map((fala) => fala.id) });
    return "foi";
  } catch {
    now.forEach((fala, n) => {
      fala.incerta = before[n];
    });
    writeFalas(inbox, falas);
    return "falhou";
  }
}

function ownerDelivery(send: Send) {
  let deferred = false;
  return {
    runStarted: () => {
      deferred = false;
    },
    deliver: async (inbox: string, files: string[], ctx: any, idle: () => boolean): Promise<boolean> => {
      const parked = idle();
      dropArrived(inbox, ctx.sessionManager);
      for (const file of files) separateFalas(file, inbox);
      const sent = await sendFalas(inbox, parked && !deferred, send, () => ctx.ui?.notify?.(PARADA, "error"));
      if (sent === "foi" && parked) deferred = idle();
      return sent !== "nada";
    },
  };
}

async function emergencies(inbox: string, send: Send) {
  if (!fs.existsSync(inbox)) return;
  const pending = fs.readFileSync(inbox, "utf8").split(/\r?\n/);
  if (!pending.some(needsNow)) return;
  const { keep, now } = splitUrgent(takeNotices(inbox, inbox));
  await send(now.join("\n"));
  if (keep.length) fs.appendFileSync(inbox, keep.join("\n") + "\n");
}

function check(folder: string, lines: string[]): Promise<string> {
  const input = lines.join("\n");
  if (!lines.some((line) => line.startsWith(prefix + "[{") || line.startsWith("[time] recados")))
    return Promise.resolve(input);
  const fallback = () => lines.flatMap(readable).join("\n");
  return new Promise((resolve) => {
    const child = execFile(
      "python",
      ["scripts/crew.py", "entregar-avisos"],
      { cwd: folder, timeout: 35000 },
      (error, stdout) => resolve(error ? fallback() : stdout.trimEnd()),
    );
    child.stdin!.on("error", () => resolve(fallback())).end(input);
  });
}

function delivery(pi: any) {
  const send: Send = async (content, triggerTurn = true, deliverAs = "followUp", details) => {
    if (content)
      await pi.sendMessage(
        { customType: "time", display: false, content, ...(details ? { details } : {}) },
        { deliverAs, triggerTurn },
      );
  };

  const falas = ownerDelivery(send);

  const deliverNotices = async (inbox: string, folder: string, notices: string[], idle: () => boolean) => {
    const { held, due } = waitingFor(inbox);
    if (!notices.length && !due) return;
    const content = await check(folder, [...held, ...notices]);
    if (!idle()) return giveBack(inbox, notices);
    if (content.startsWith(ROTINA) && !due)
      return hold(
        inbox,
        notices.filter((line) => !held.includes(line)),
      );
    takeLines(`${inbox}.espera`);
    await send(content);
  };

  const deliver = async (inbox: string, comeback: string | undefined, folder: string, ctx: any) => {
    const idle = () => ctx.isIdle?.() ?? true;
    const busy = !idle();
    const sent = await falas.deliver(inbox, comeback ? [comeback, inbox] : [inbox], ctx, idle);
    if (busy) return sent ? undefined : emergencies(inbox, send);
    const lines = [...(comeback ? takeNotices(comeback, inbox) : []), ...takeNotices(inbox, inbox)];
    await send(lines.filter(fromOwnerPage).join("\n"));
    await send(lines.filter((line) => line.startsWith(RESUMO)).join("\n"), false);
    await deliverNotices(
      inbox,
      folder,
      lines.filter((line) => !fromOwnerPage(line) && !line.startsWith(RESUMO)),
      idle,
    );
  };

  return { deliver, runStarted: falas.runStarted };
}

export default function (pi: any) {
  let timer: ReturnType<typeof setInterval> | undefined;
  let swapping = 0;
  let swapOn = "";

  const { deliver, runStarted } = delivery(pi);

  pi.on("session_start", async (_event: any, ctx: any) => {
    if (timer) clearInterval(timer);
    timer = undefined;
    const folder = chiefFolder(ctx?.cwd ?? process.cwd());
    if (!folder) return;
    const inbox = inboxOf(folder, sessionIdOf(ctx));
    const comeback = returnOf(folder, sessionIdOf(ctx));
    runStarted();
    swapOn = inbox.replace(/inbox$/, "troca.json");
    const files = [...(comeback ? [comeback] : []), `${inbox}.espera`, inbox];
    let running = false;
    timer = setInterval(async () => {
      if (running || Date.now() - swapping < TROCA_MS) return;
      running = true;
      try {
        finish(files, inbox, false);
        let delivered = false;
        try {
          await deliver(inbox, comeback, folder, ctx);
          delivered = true;
        } finally {
          finish(files, inbox, delivered);
        }
      } catch {
        return;
      } finally {
        running = false;
      }
    }, POLL_MS);
    timer.unref?.();
  });

  pi.on("session_before_compact", async () => {
    if (fs.existsSync(swapOn)) swapping = Date.now();
  });
  for (const end of ["session_compact", "session_compact_failed", "agent_start"])
    pi.on(end, async () => {
      swapping = 0;
    });

  pi.on("before_agent_start", async () => runStarted());

  pi.on("session_shutdown", async () => {
    if (timer) clearInterval(timer);
    timer = undefined;
  });
}
