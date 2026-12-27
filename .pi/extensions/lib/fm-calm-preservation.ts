export const CALM_PRESERVE_MIN_CHARS = 240;

export function calmTextIsSubstantive(text: string): boolean {
  return /[?\n]|^\s*(erro|error|falha)\b/i.test(text) || text.trim().length >= CALM_PRESERVE_MIN_CHARS;
}
