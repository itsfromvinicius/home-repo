import { z } from "zod/v4";

type Stage = "implement" | "review" | "implement-pr" | "explore" | "update-branch";
type Provider = "claude" | "gpt";
type Task = { stage: Exclude<Stage, "review"> } | { stage: "review"; writers: readonly string[] };

type Agent<C> = {
  id: string;
  run: (checkpoint: C | undefined) => Promise<unknown>;
};

type Options<C, T> = {
  claude: Agent<C>;
  gpt?: Agent<C>;
  routes?: Partial<Record<Stage, readonly [Provider, Provider?]>>;
  checkpoint: z.ZodType<C>;
  output: z.ZodType<T>;
};

function agentsFor<C, T>(stage: Stage, options: Options<C, T>) {
  const [first, next] = options.routes?.[stage] ?? ["claude"];
  const primary = options[first];
  if (!primary) throw new Error("Stage provider is disabled");
  const fallback = next && next !== first ? options[next] : undefined;
  return { primary, fallback };
}

export async function runStage<C, T>(task: Task, options: Options<C, T>) {
  const { primary, fallback } = agentsFor(task.stage, options);
  const response = z.discriminatedUnion("status", [
    z.strictObject({ status: z.literal("done"), output: options.output }),
    z.strictObject({ status: z.literal("quota"), checkpoint: options.checkpoint }),
  ]);

  function eligible(agent: Agent<C>) {
    return task.stage !== "review" || (task.writers.length > 0 && !task.writers.includes(agent.id));
  }

  if (!eligible(primary)) throw new Error("Independent reviewer required");
  const result = response.parse(await primary.run(undefined));
  if (result.status === "quota" && fallback && eligible(fallback)) {
    return response.parse(await fallback.run(result.checkpoint));
  }
  return result;
}
