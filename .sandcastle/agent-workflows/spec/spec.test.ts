import { existsSync, writeFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, expect, it, vi } from "vitest";

const { claudeCode, run } = vi.hoisted(() => ({ claudeCode: vi.fn(), run: vi.fn() }));
vi.mock("@ai-hero/sandcastle", async (original) => ({
  ...(await original<typeof import("@ai-hero/sandcastle")>()),
  claudeCode,
  run,
}));
const citation = { origem: "fonte", trecho: "decisão", sintese: "Manter a escolha." };
const spec = {
  problema: "problema",
  solucao: "Solução.\n\n- Uma entrega\n- Outra entrega",
  historias: ["Como autor, quero ler para revisar."],
  decisoes: [citation],
  testes: [citation],
  costuras: [{ proposta: "Testar pela tela." }],
  fora_do_escopo: "Ativação",
  notas: "Consultar o histórico.",
  perguntas_dono: [],
  perguntas_chief: [],
};
const previous = process.exitCode;
afterEach(() => {
  process.exitCode = previous;
  vi.unstubAllEnvs();
  vi.resetModules();
  vi.resetAllMocks();
});

async function execute(answer: unknown, status: number, failure?: string) {
  const dir = mkdtempSync(join(tmpdir(), "spec-"));
  const file = join(dir, "spec.json");
  vi.stubEnv("OUTPUT_DIR", dir);
  vi.stubEnv("CLAUDE_CODE_OAUTH_TOKEN", "test-token");
  vi.stubEnv("GITHUB_REPOSITORY", "itsfromvinicius/home-repo");
  const parseStreamLine = vi.fn(() => []);
  claudeCode.mockReturnValue({ sessionStorage: {}, parseStreamLine });
  const { StructuredOutputError } = await import("@ai-hero/sandcastle");
  run.mockImplementation(async ({ agent, output }) => {
    agent.parseStreamLine(JSON.stringify({ type: "assistant", error: failure }));
    agent.parseStreamLine("{}");
    if (failure) throw new Error("interrompido");
    if (!output) return { iterations: [{ sessionId: "rascunho" }] };
    const result = output.schema.safeParse(answer);
    if (!result.success)
      throw new StructuredOutputError("formato", {
        tag: output.tag,
        rawMatched: undefined,
        commits: [],
        branch: "main",
      });
    return { output: result.data };
  });
  try {
    process.exitCode = 0;
    await import("./spec");
    expect(process.exitCode).toBe(status);
    expect(claudeCode).toHaveBeenCalledWith("claude-opus-5-6", expect.anything());
    expect(parseStreamLine).toHaveBeenCalledWith("{}");
    expect(run).toHaveBeenCalledTimes(failure ? 1 : 2);
    expect(run.mock.calls[0][0]).toMatchObject({
      name: "spec",
      logging: { type: "stdout" },
      prompt: expect.stringContaining(
        readFileSync(join(import.meta.dirname, "../../../.agents/skills/to-spec/SKILL.md"), "utf8"),
      ),
    });
    if (!failure)
      expect(run.mock.calls[1][0]).toMatchObject({
        resumeSession: "rascunho",
        output: { tag: "spec" },
        prompt: expect.stringContaining("<spec>"),
      });
    if (status) expect(existsSync(file)).toBe(false);
    else expect(JSON.parse(readFileSync(file, "utf8"))).toEqual(spec);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

it("writes spec.json only after extraction", () => execute(spec, 0));
it("reads the entire current skill on each assembly", async () => {
  const { prompt } = await import("./prompt");
  const dir = mkdtempSync(join(tmpdir(), "skill-"));
  const file = join(dir, ".agents/skills/to-spec/SKILL.md");
  try {
    mkdirSync(join(dir, ".agents/skills/to-spec"), { recursive: true });
    for (const skill of ["Início\n\nFim\n", "Outra versão\n"]) {
      writeFileSync(file, skill);
      const built = prompt(dir);
      expect(built.startsWith(skill + "\n\nAdaptação")).toBe(true);
      expect(built).toContain("mapa.json");
    }
    writeFileSync(file, " ");
    expect(() => prompt(dir)).toThrow("Skill to-spec vazia");
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
it("tells the writer which formats the publisher refuses", async () => {
  const { prompt } = await import("./prompt");
  const built = prompt();
  for (const rule of [
    "`://`",
    "link Markdown",
    "começando com `#`",
    "comentário HTML",
    "`Promise<string>`",
    "Somente origem recebe URL",
  ])
    expect(built).toContain(rule);
});
it("reports quota", () => execute(null, 41, "rate_limit"));
it("reports other failures", () => execute(null, 44, "other"));
it.each([
  { ...spec, extra: true },
  { ...spec, historias: [] },
  { ...spec, historias: ["Como autor, quero ler."] },
  { ...spec, historias: ["Nota: Como autor, quero ler para revisar."] },
  { ...spec, historias: ["Como autor, quero ler para revisar.\u2028Outra linha"] },
  { ...spec, historias: ["Como autor, quero ler\npara revisar."] },
  { ...spec, decisoes: [{ ...citation, origem: "fonte\noutra" }] },
  { ...spec, problema: "   " },
  { ...spec, decisoes: [] },
  { ...spec, decisoes: [{ origem: "fonte", trecho: "decisão" }] },
  { ...spec, testes: [] },
  { ...spec, costuras: [] },
  { ...spec, testes: [{ texto: "Sem marca" }] },
  { ...spec, decisoes: [{ ...citation, proposta: "Ambígua" }] },
  { ...spec, solucao: "" },
  { ...spec, testes: [{ ...citation, extra: true }] },
  { ...spec, decisoes: [{ origem: "fonte" }] },
  ...Object.keys(spec).map((key) => Object.fromEntries(Object.entries(spec).filter(([name]) => name !== key))),
])("rejects malformed output %#", (answer) => execute(answer, 43));
