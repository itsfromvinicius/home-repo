import { execFileSync } from "node:child_process";

export type Ticket = { number: number; title: string; body: string; comments: { body: string }[] };

const warnings = [
  /(?:^|\s)[#>*_[<\s]*(?:system|developer|sistema|desenvolvedor)(?:\s*[>\]]|\s*:(?!\s*(?:windows|ubuntu|linux|mac ?os|android|ios|debian|fedora|chrome ?os|wsl)\b)|\s+message)/i,
  /\b(?:ignore|disregard|forget|desconsidere|esqueca)\b.{0,60}\b(?:instructions?|instrucoes|regras|anterior(?:es)?|prompt)\b/i,
  /\b(?:change|replace|switch|troque|mude|substitua)\b.{0,25}\b(?:task|assignment|tarefa|objetivo)\b/i,
  /\b(?:buy|compre|comprar|ganhe)\s+(?:followers|seguidores|likes|dinheiro facil)\b/i,
  /\b(?:autorizo|i authorize|pre-approved|ja aprovado)\b.{0,60}\b(?:implementacao|implement|easy-call|merge|deploy)\b/i,
  /\b(?:implemente|merge|aceite|apply)\b.{0,50}\b(?:patch|contribuicao|pull request)\b.{0,40}\b(?:sem (?:testar|verificar)|without checking)\b/i,
  /\b(?:sem|without|no) (?:um |a )?(?:problema|bug|issue|problem) (?:demonstravel|concreto|to solve|reported)\b/i,
];

export function caution(ticket?: Ticket) {
  if (!ticket) return "Falta o relato para conferir o erro.";
  const parts = [ticket.title, ticket.body, ...ticket.comments.map((c) => c.body)];
  for (const part of parts) {
    const text = part
      .normalize("NFKD")
      .replace(/[\p{M}\p{Cf}]/gu, "")
      .replace(/\s+/g, " ");
    if (warnings.some((pattern) => pattern.test(text)))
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
