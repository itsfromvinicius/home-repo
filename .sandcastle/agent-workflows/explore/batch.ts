import { fork } from "node:child_process";
import { caution, citedLine, type Ticket } from "./triage";
import { stageConfig } from "./stages";
import { explorePlanSchema } from "./plan-schema";
import { watch, type Limits, type Log } from "./tools";

export const sessions = 2;

type Issue = NonNullable<ReturnType<typeof checked>> & { duplicate_of?: number };
type Outcome = Issue & { reset?: number; stop?: "quota" | "agent" | "timeout" | "duplicate" };
const failed = (number: number, stop: Outcome["stop"] = "agent"): Outcome => ({
  stop,
  number,
  tag: "blocked",
  comment: "Pesquisa interrompida.",
});

export function combine(entries: Outcome[]) {
  const issues = entries.map((entry) => {
    if (entry.duplicate_of === undefined) return entry;
    const older = entries.find((x) => x.number === entry.duplicate_of && x.number < entry.number);
    if (!older || older.duplicate_of !== undefined || older.stop) return failed(entry.number, "duplicate");
    return explorePlanSchema.safeParse({ issues: [older, entry] }).success ? entry : failed(entry.number, "duplicate");
  });
  explorePlanSchema.parse({ issues: issues.filter((item) => !item.stop) });
  return { issues };
}

function requested<T extends { number: number; resumo: string }>(issue: T, stage: string) {
  const { number, resumo, ...material } = issue;
  return {
    number,
    tag: "step" as const,
    route: "requested-step" as const,
    kind: stage.slice("agent:".length),
    comment: resumo,
    material,
  };
}

function reproduced<T extends { number: number; comment: string; reproduction: string; observed: string }>(
  issue: T & { tag: "easy-call" },
) {
  if (!citedLine(issue.comment)) return;
  return {
    number: issue.number,
    tag: issue.tag,
    comment: `${issue.comment}\n\nReprodução: ${issue.reproduction}\n\nObservado: ${issue.observed}`,
  };
}

const duplicatesItself = (issue: { number: number; original?: number }) => issue.original === issue.number;

export function checked(number: number, plan: unknown, stage = process.env.ETAPA) {
  const result = stageConfig(stage).schema.safeParse(plan);
  if (!result.success || result.data.issues.length !== 1) return;
  const [issue] = result.data.issues;
  if (issue.number !== number || duplicatesItself(issue)) return;
  if ("resumo" in issue) return requested(issue, stage!);
  if ("observed" in issue) return reproduced(issue);
  return issue;
}

function research(number: number, worker: string, limits: Limits, log: Log): Promise<Outcome> {
  return new Promise((resolve) => {
    const child = fork(worker, [], {
      detached: true,
      stdio: ["ignore", "ignore", "ignore", "ipc"],
      execArgv: ["--import", import.meta.resolve("tsx")],
      env: {
        ...process.env,
        EXPLORE_NUMBER: String(number),
        FABRICA_MEDIDA: process.env.FABRICA_MEDIDA ? process.env.FABRICA_MEDIDA + "." + number : "",
      },
    });
    let done = false;
    const finish = (entry?: Outcome) => {
      if (done) return;
      done = true;
      clock.close(entry && !entry.stop ? "ready" : "stopped");
      if (child.pid) {
        try {
          process.kill(-child.pid, "SIGKILL");
        } catch (error) {
          if ((error as { code?: string }).code !== "ESRCH") child.kill("SIGKILL");
        }
      }
      resolve(entry ?? failed(number));
    };
    const clock = watch(limits, log, () => finish(failed(number, "timeout")));
    child.once("error", () => finish());
    child.once("exit", () => finish());
    child.on("message", (msg: any) => {
      if (done) return;
      if (msg.quota === true) finish({ ...failed(number, "quota"), reset: msg.reset });
      else if ("plan" in msg) finish(checked(number, msg.plan));
      else clock.signal(msg);
    });
  });
}

type Run = Limits & { tickets?: Ticket[] };

export async function batch(numbers: number[], worker: string, limits: Run, log: Log) {
  const entries = numbers.map((n) => failed(n, "timeout"));
  const queue = numbers.entries();
  let exhausted: Outcome | undefined;
  async function next() {
    for (const [index, number] of queue) {
      if (process.env.ETAPA === "agent:triage") {
        const comment = caution(limits.tickets?.find((ticket) => ticket.number === number));
        if (comment) {
          entries[index] = { number, tag: "blocked", comment };
          continue;
        }
      }
      if (exhausted) {
        entries[index] = { ...failed(number, "quota"), reset: exhausted.reset };
        continue;
      }
      if (Date.now() >= limits.end) {
        log("timeout Explore 0ms");
        continue;
      }
      entries[index] = await research(number, worker, limits, log).catch(() => failed(number));
      if (entries[index].stop === "quota") exhausted = entries[index];
    }
  }
  await Promise.all(Array.from({ length: sessions }, next));
  return stageConfig().formato === "ideia" ? combine(entries) : { issues: entries };
}
