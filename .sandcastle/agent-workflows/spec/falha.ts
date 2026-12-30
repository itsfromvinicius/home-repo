import { StructuredOutputError } from "@ai-hero/sandcastle";

export function cota(linha: string): boolean {
  try {
    const evento = JSON.parse(linha);
    return (
      (evento?.type === "assistant" && evento.error === "rate_limit") ||
      (evento?.type === "rate_limit_event" && evento.rate_limit_info?.status === "rejected")
    );
  } catch {
    return false;
  }
}

export function codigo(esgotou: boolean, erro: unknown): number {
  if (esgotou) return 41;
  return erro instanceof StructuredOutputError ? 43 : 44;
}
