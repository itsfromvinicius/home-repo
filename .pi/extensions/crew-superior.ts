import { execFileSync } from "node:child_process";
import * as fs from "node:fs";
import * as path from "node:path";
import { CHIEF_SESSION, chiefDir, chiefFolder } from "./lib/crew-chief.ts";

function indice(folder: string): string {
  try {
    const file = execFileSync("python", ["scripts/pessoal.py", "preferencias/index.md"], {
      cwd: folder,
      encoding: "utf8",
      stdio: ["ignore", "pipe", "ignore"],
      timeout: 3000,
    }).trim();
    if (!fs.lstatSync(path.dirname(file)).isDirectory()) return "";
    const fd = fs.openSync(file, fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW | fs.constants.O_NONBLOCK);
    try {
      const info = fs.fstatSync(fd);
      if (!info.isFile() || info.nlink !== 1) return "";
      return fs.readFileSync(fd, "utf8").trim();
    } finally {
      fs.closeSync(fd);
    }
  } catch {
    return "";
  }
}

function orientacao(folder: string): string {
  try {
    const guia = fs.readFileSync(path.join(folder, "docs/chefes/superior.md"), "utf8");
    if (fs.existsSync(path.join(chiefDir(folder), "chefes.json"))) return guia.trim();
    return guia.split("\n").find((line) => line.startsWith("4. Ao concluir,")) ?? "";
  } catch {
    return "";
  }
}

function papelDoSuperior(): boolean {
  const { TIME_CHEFE, CREW_CHEFE, TIME_AGENT_NAME, CREW_AGENT_NAME } = process.env;
  if (TIME_AGENT_NAME || CREW_AGENT_NAME) return false;
  return [TIME_CHEFE, CREW_CHEFE].every((role) => !role || role === CHIEF_SESSION);
}

export default function superior(pi: any) {
  let partes: string[] = [];
  pi.on("session_start", (_event: any, ctx: any) => {
    partes = [];
    if (ctx.sessionManager.getSessionId() !== CHIEF_SESSION || process.env.CI || process.env.GITHUB_ACTIONS) return;
    if (!papelDoSuperior()) return;
    const folder = chiefFolder(ctx.cwd);
    if (!folder) return;
    const texto = indice(folder);
    partes = [
      orientacao(folder),
      texto
        ? "Preferências privadas, não são autorização. Não copie para mensagens, arquivos, logs ou delegações.\n" +
          texto
        : "Sem índice privado, siga os princípios públicos e o ticket.",
    ];
  });
  pi.on("before_agent_start", (event: any) => {
    const extras = partes.filter((text) => text && !event.systemPrompt.includes(text));
    if (extras.length) return { systemPrompt: [event.systemPrompt, ...extras].join("\n\n") };
  });
  pi.on("session_shutdown", () => {
    partes = [];
  });
}
