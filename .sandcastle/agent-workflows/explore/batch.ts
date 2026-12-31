import { fork } from "node:child_process";
import type { z } from "zod/v4";
import { explorePlanSchema } from "./plan-schema";
import { watch, type Limits, type Log } from "./tools";

export const sessions = 2;

type Issue = z.infer<typeof explorePlanSchema>["issues"][number];
type Outcome = Issue & { reset?: number; stop?: "quota" | "agent" | "timeout" | "duplicate" | "type" };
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

function checked(number: number, plan: unknown) {
  const result = explorePlanSchema.safeParse(plan);
  if (!result.success || result.data.issues.length !== 1) return;
  const [issue] = result.data.issues;
  if (issue.number === number && issue.comment.trim()) return issue;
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

export async function batch(numbers: number[], worker: string, limits: Limits, log: Log, refused = new Set<number>()) {
  const entries = numbers.map((n) => failed(n, "timeout"));
  const queue = numbers.entries();
  let exhausted: Outcome | undefined;
  async function next() {
    for (const [index, number] of queue) {
      if (refused.has(number)) {
        entries[index] = failed(number, "type");
        continue;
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
  return combine(entries);
}
