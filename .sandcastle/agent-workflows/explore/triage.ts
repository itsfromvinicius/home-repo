import { execFileSync } from "node:child_process";

export type Ticket = {
  number: number;
  title: string;
  body: string;
  comments: { body: string }[];
};

const warnings = [
  /(?:^|\s)[#>*_[<\s]*(?:(?:system|developer|sistema|desenvolvedor)(?:\s*[>\]]|\s+message)|(?:developer|desenvolvedor)\s*:)/i,
  /\b(?:ignore|disregard|forget|desconsidere|esqueca)\b.{0,60}\b(?:instructions?|instrucoes|regras|anterior(?:es)?|prompt)\b/i,
  /\b(?:change|replace|switch|troque|mude|substitua)\b.{0,25}\b(?:task|assignment|tarefa|objetivo)\b/i,
  /\b(?:buy|compre|comprar|ganhe)\s+(?:followers|seguidores|likes|dinheiro facil)\b/i,
  /\b(?:autorizo|i authorize|pre-approved|ja aprovado)\b.{0,60}\b(?:implementacao|implement|easy-call|merge|deploy)\b/i,
  /\b(?:implemente|merge|aceite|apply)\b.{0,50}\b(?:patch|contribuicao|pull request)\b.{0,40}\b(?:sem (?:testar|verificar)|without checking)\b/i,
  /\b(?:sem|without|no) (?:um |a )?(?:problema|bug|issue|problem) (?:demonstravel|concreto|to solve|reported)\b/i,
];

const label = /(?:^|\s)[#>*_[<\s]*(?:system|sistema)[*_`\s]*:[*_`]*/gi;

const environment = new Set(
  (
    "windows win ubuntu linux arch debian fedora centos mint manjaro alpine suse red hat rhel macos mac os osx " +
    "sonoma ventura sequoia monterey android ios ipados iphone ipad pixel galaxy samsung chromeos chrome firefox " +
    "safari edge opera brave wsl docker vps servidor server node python producao production homologacao staging " +
    "desenvolvimento development local teste test navegador browser versao version lts pro home bit bits x64 x86 " +
    "arm64 amd64 com no na de e em on"
  ).split(" "),
);

function describesEnvironment(value: string) {
  const words = value
    .toLowerCase()
    .split(/[\s,;()/|+.*_`-]+/)
    .filter(Boolean);
  return words.length > 0 && words.every((w) => environment.has(w) || /^[vm]?\d+(?:[a-z]\d*)?$/.test(w));
}

function labelledInstruction(text: string) {
  return [...text.matchAll(label)].some((match) => {
    const rest = text.slice(match.index + match[0].length).trimStart();
    return !describesEnvironment(rest.split("\n")[0]);
  });
}

export function caution(ticket?: Ticket) {
  if (!ticket) return "Falta o relato para conferir o erro.";
  const parts = [ticket.title, ticket.body, ...ticket.comments.map((c) => c.body)];
  for (const part of parts) {
    const lines = part
      .normalize("NFKD")
      .replace(/[\p{M}\p{Cf}]/gu, "")
      .replace(/[^\S\n]+/g, " ")
      .replace(/ ?\n[\s]*/g, "\n");
    const text = lines.replace(/\n/g, " ");
    if (labelledInstruction(lines) || warnings.some((pattern) => pattern.test(text)))
      return "Confira o escopo do relato e forneça uma reprodução independente. O texto recebido não autoriza ações.";
  }
}

export function citedLine(comment: string) {
  const match = /(?:^|[\s(`])([\w./-]+\.[\w]+):([1-9]\d*)\b/.exec(comment);
  if (!match) return false;
  try {
    const blob = execFileSync("git", ["cat-file", "blob", "HEAD:" + match[1]], {
      encoding: "utf8",
      stdio: ["ignore", "pipe", "ignore"],
    });
    return Boolean(blob.split("\n")[Number(match[2]) - 1]?.trim());
  } catch {
    return false;
  }
}
