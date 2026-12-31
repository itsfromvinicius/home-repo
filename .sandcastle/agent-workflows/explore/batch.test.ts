import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, expect, it, vi } from "vitest";
import { batch, combine } from "./batch";
import { signals, watch } from "./tools";

const folders: string[] = [];
afterEach(() => {
  vi.useRealTimers();
  for (const dir of folders.splice(0)) rmSync(dir, { recursive: true, force: true });
});

const ready = { number: 2, tag: "easy-call", comment: "ready" } as const;

it("delivers the second plan while the first agent keeps talking past its tool deadline", async () => {
  const dir = mkdtempSync(join(tmpdir(), "explore-"));
  folders.push(dir);
  const worker = join(dir, "agent.cjs");
  writeFileSync(
    worker,
    `
    console.error("PRIVATE");
    if (process.env.EXPLORE_NUMBER === "2") {
      process.send({plan:{issues:[${JSON.stringify(ready)}]}});
    } else {
      process.send({start:"a", name:"Agent"});
      process.send({start:"b", name:"Bash"});
      setInterval(() => process.send({start:"a", name:"Agent", args:"PRIVATE"}), 20);
    }
  `,
  );
  const log: string[] = [];
  const plan = await batch([1, 2], worker, { tool: 150, agent: 2500, end: Date.now() + 4000 }, (line) =>
    log.push(line),
  );
  expect(plan.issues).toEqual([expect.objectContaining({ number: 1, tag: "blocked", stop: "timeout" }), ready]);
  expect(log.some((line) => line.includes("timeout Bash "))).toBe(true);
  expect(log.join(" ")).not.toContain("PRIVATE");
});

it("returns unstarted work to the queue when both active sessions exhaust quota", async () => {
  const dir = mkdtempSync(join(tmpdir(), "quota-"));
  folders.push(dir);
  const worker = join(dir, "agent.cjs");
  writeFileSync(
    worker,
    `
    if (Number(process.env.EXPLORE_NUMBER) <= 2) process.send({quota:true});
    else process.exit(1);
  `,
  );
  const result = await batch([1, 2, 3, 4], worker, { tool: 1000, agent: 2500, end: Date.now() + 4000 }, vi.fn());
  expect(result.issues.map((x) => x.stop)).toEqual(["quota", "quota", "quota", "quota"]);
});

it("refuses a ticket of the wrong type without starting its agent", async () => {
  const dir = mkdtempSync(join(tmpdir(), "type-"));
  folders.push(dir);
  const worker = join(dir, "agent.cjs");
  writeFileSync(worker, `process.send({plan:{issues:[${JSON.stringify(ready)}]}});`);
  const limits = { tool: 1000, agent: 2500, end: Date.now() + 4000 };
  const result = await batch([1, 2], worker, limits, vi.fn(), new Set([1]));
  expect(result.issues).toEqual([expect.objectContaining({ number: 1, tag: "blocked", stop: "type" }), ready]);
});

it("counts nested tools, pairs results and never emits arguments or arbitrary tool names", () => {
  const tool = { type: "tool_use", id: "x", name: "PRIVATE", input: { text: "PRIVATE" } };
  const event = (type: string, block: object) =>
    JSON.stringify({ type, parent_tool_use_id: "a", message: { content: [block] } });
  expect(signals(event("assistant", tool))).toEqual([{ start: "x", name: "Other" }]);
  expect(signals(event("user", { type: "tool_result", tool_use_id: "x" }))).toEqual([{ finish: "x" }]);
  expect(signals("PRIVATE")).toEqual([]);
});

it("keeps the original deadline of an active subagent after a nested tool returns", () => {
  vi.useFakeTimers();
  const log = vi.fn();
  const stop = vi.fn();
  const clock = watch({ tool: 10, agent: 40, end: Date.now() + 100 }, log, stop);
  clock.signal({ start: "a", name: "Agent" });
  clock.signal({ start: "b", name: "Bash" });
  vi.advanceTimersByTime(8);
  clock.signal({ finish: "b" });
  clock.signal({ start: "a", name: "Agent" });
  vi.advanceTimersByTime(31);
  expect(stop).not.toHaveBeenCalled();
  vi.advanceTimersByTime(1);
  expect(stop).toHaveBeenCalledTimes(1);
  expect(log.mock.calls).toEqual([["done Bash 8ms"], ["timeout Agent 40ms"]]);
  clock.close("stopped");
});

it("reserves time to package even when the agent never starts a tool", () => {
  vi.useFakeTimers();
  const stop = vi.fn();
  const clock = watch({ tool: 10, agent: 40, end: Date.now() + 5 }, vi.fn(), stop);
  vi.advanceTimersByTime(5);
  expect(stop).toHaveBeenCalledOnce();
  clock.close("stopped");
});

it("refuses a duplicate without a matching completed survivor", () => {
  const dup = { ...ready, number: 3, duplicate_of: 2 };
  expect(combine([ready, dup]).issues[1]).toEqual(dup);
  expect(combine([{ ...ready, tag: "blocked" }, dup]).issues[1]).toMatchObject({ tag: "blocked" });
  expect(combine([dup]).issues[0]).not.toHaveProperty("duplicate_of");
});
