const names = new Set([
  "Agent",
  "Task",
  "Bash",
  "Read",
  "Write",
  "Edit",
  "Glob",
  "Grep",
  "Skill",
  "TodoWrite",
  "WebSearch",
  "WebFetch",
  "TaskOutput",
  "ToolSearch",
]);

export const toolName = (name: string) => (names.has(name) ? name : "Other");

type Signal = { start: string; name: string } | { finish: string };

function parse(line: string) {
  try {
    return JSON.parse(line);
  } catch {
    return {};
  }
}

const hasBlocks = (event: any) => Array.isArray(event?.message?.content) && event.message.content.every(Boolean);

const isCall = (type: string, block: any) =>
  type === "assistant" && block.type === "tool_use" && typeof block.id === "string";

function quota(event: any) {
  return (
    (event?.type === "assistant" && event.error === "rate_limit") ||
    (event?.type === "rate_limit_event" && event.rate_limit_info?.status === "rejected")
  );
}

type Quota = { quota: true; reset?: number };

function quotaSignal(event: any): Quota {
  const reset = event.rate_limit_info?.resetsAt;
  return Number.isSafeInteger(reset) && reset > 0 ? { quota: true, reset } : { quota: true };
}

export function signals(line: string): (Signal | Quota)[] {
  const event = parse(line);
  if (quota(event)) return [quotaSignal(event)];
  if (!hasBlocks(event)) return [];
  const result: Signal[] = [];
  for (const block of event.message.content) {
    if (isCall(event.type, block)) result.push({ start: block.id, name: toolName(block.name) });
    if (event.type === "user" && block.type === "tool_result" && typeof block.tool_use_id === "string")
      result.push({ finish: block.tool_use_id });
  }
  return result;
}

export type Limits = { tool: number; agent: number; end: number };
export type Log = (line: string) => void;

export function watch(limits: Limits, log: Log, stop: () => void) {
  const running = new Map<string, { timer: ReturnType<typeof setTimeout>; report: (stage: string) => void }>();
  const begin = (id: string, name: string, ms: number) => {
    if (running.has(id)) return;
    const start = performance.now();
    const report = (stage: string) => log(`${stage} ${name} ${Math.round(performance.now() - start)}ms`);
    const timer = setTimeout(() => {
      report("timeout");
      stop();
    }, ms);
    running.set(id, { timer, report });
  };
  const finish = (id: string, stage: string) => {
    const task = running.get(id);
    if (!task) return;
    clearTimeout(task.timer);
    running.delete(id);
    task.report(stage);
  };
  begin("issue", "Explore", Math.min(limits.agent * 2, limits.end - Date.now()));
  return {
    signal(event: Signal) {
      if ("finish" in event) return finish("tool:" + event.finish, "done");
      const name = toolName(event.name);
      begin("tool:" + event.start, name, ["Agent", "Task"].includes(name) ? limits.agent : limits.tool);
    },
    close(stage: string) {
      finish("issue", stage);
      for (const task of running.values()) clearTimeout(task.timer);
      running.clear();
    },
  };
}
