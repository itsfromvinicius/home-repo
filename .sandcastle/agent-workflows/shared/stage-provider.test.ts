import { expect, it, vi } from "vitest";
import { z } from "zod/v4";
import { runStage } from "./stage-provider";

const done = { status: "done", output: { commit: "abc" } };
const quota = { status: "quota", checkpoint: { patch: "abc", pending: "test" } };
const review = { stage: "review", writers: ["author"] } as const;

function setup() {
  return {
    claude: { id: "author", run: vi.fn().mockResolvedValue(done) },
    gpt: { id: "other", run: vi.fn().mockResolvedValue(done) },
    checkpoint: z.strictObject({ patch: z.string().min(1), pending: z.enum(["test", "publish"]) }),
    output: z.strictObject({ commit: z.string().min(1) }),
    routes: { implement: ["claude", "gpt"], review: ["gpt", "claude"] } as const,
  };
}

it("defaults unconfigured stages to Claude alone even with GPT installed", async () => {
  const options = setup();
  options.claude.run.mockResolvedValue(quota);
  expect(await runStage({ stage: "implement-pr" }, options)).toEqual(quota);
  expect(options.gpt.run).not.toHaveBeenCalled();
});

it("resumes the pending work once without repeating the patch", async () => {
  const options = setup();
  const work: string[] = [];
  options.claude.run.mockImplementation(async () => {
    work.push("patch");
    return quota;
  });
  options.gpt.run.mockImplementation(async (saved) => {
    work.push(saved.pending);
    return { status: "done", output: { commit: saved.patch } };
  });
  expect(await runStage({ stage: "implement" }, options)).toEqual(done);
  expect(options.claude.run).toHaveBeenCalledExactlyOnceWith(undefined);
  expect(options.gpt.run).toHaveBeenCalledExactlyOnceWith(quota.checkpoint);
  expect(work).toEqual(["patch", "test"]);
});

it("stops with the latest checkpoint when both exhaust quota", async () => {
  const options = setup();
  const last = { status: "quota", checkpoint: { patch: "abc", pending: "publish" } };
  options.claude.run.mockResolvedValue(quota);
  options.gpt.run.mockResolvedValue(last);
  expect(await runStage({ stage: "implement" }, options)).toEqual(last);
  expect(options.claude.run).toHaveBeenCalledTimes(1);
  expect(options.gpt.run).toHaveBeenCalledTimes(1);
});

it.each([null, "quota", { status: "quota" }, { status: "done", output: {} }])(
  "rejects malformed responses without retrying: %j",
  async (bad) => {
    const options = setup();
    options.claude.run.mockResolvedValue(bad);
    await expect(runStage({ stage: "implement" }, options)).rejects.toThrow(z.ZodError);
    expect(options.gpt.run).not.toHaveBeenCalled();
  },
);

it("does not replay success or ambiguous process errors", async () => {
  const options = setup();
  expect(await runStage({ stage: "implement" }, options)).toEqual(done);
  options.claude.run.mockRejectedValue(new Error("quota?"));
  await expect(runStage({ stage: "implement" }, options)).rejects.toThrow("quota?");
  expect(options.gpt.run).not.toHaveBeenCalled();
});

it("selects the independent agent for review, never the author on fallback", async () => {
  const options = setup();
  expect(await runStage(review, options)).toEqual(done);
  options.gpt.run.mockResolvedValue(quota);
  expect(await runStage(review, options)).toEqual(quota);
  expect(options.claude.run).not.toHaveBeenCalled();
});

it("blocks missing authorship, shared agent identities and disabled providers", async () => {
  const options = setup();
  await expect(runStage({ stage: "review", writers: [] }, options)).rejects.toThrow("Independent");
  options.gpt.id = "author";
  await expect(runStage(review, options)).rejects.toThrow("Independent");
  await expect(runStage(review, { ...options, gpt: undefined })).rejects.toThrow("disabled");
  expect(options.gpt.run).not.toHaveBeenCalled();
});

it("validates the fallback response too", async () => {
  const options = setup();
  options.claude.run.mockResolvedValue(quota);
  options.gpt.run.mockResolvedValue({ status: "done", output: { commit: "" } });
  await expect(runStage({ stage: "implement" }, options)).rejects.toThrow(z.ZodError);
});

it("never retries the same provider", async () => {
  const options = setup();
  options.claude.run.mockResolvedValue(quota);
  const routes = { implement: ["claude", "claude"] } as const;
  expect(await runStage({ stage: "implement" }, { ...options, routes })).toEqual(quota);
  expect(options.claude.run).toHaveBeenCalledTimes(1);
});
