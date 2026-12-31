import { readFileSync } from "node:fs";
import { join } from "node:path";

export function prompt(root = join(import.meta.dirname, "../../..")) {
  const skill = readFileSync(join(root, ".agents/skills/to-spec/SKILL.md"), "utf8");
  if (!skill.trim()) throw new Error("Skill to-spec vazia");
  return skill + "\n\n" + readFileSync(join(import.meta.dirname, "prompt.md"), "utf8");
}
