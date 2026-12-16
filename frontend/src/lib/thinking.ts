/** Denkstufen eines Chat-Modells. Leer = so, wie das Modell eingestellt ist. */
export const THINKING_LEVELS = [
  { value: "none", label: "Aus" },
  { value: "low", label: "Niedrig" },
  { value: "medium", label: "Mittel" },
  { value: "high", label: "Hoch" },
  { value: "xhigh", label: "Sehr hoch" },
] as const;

export function thinkingLabel(value: string | undefined | null): string {
  return THINKING_LEVELS.find((l) => l.value === value)?.label ?? "Aus";
}

/** Text der Standard-Auswahl: nennt die Stufe, mit der das Modell sonst läuft. */
export function defaultThinkingText(modelDefault: string | undefined | null): string {
  return `Modellstandard (${thinkingLabel(modelDefault)})`;
}

/** Reihenfolge beim Durchklicken im Chat: Modellstandard ("") -> Niedrig -> Hoch -> Sehr hoch -> Aus. */
export const THINKING_CYCLE = ["", "low", "high", "xhigh", "none"] as const;

export function nextThinking(value: string): string {
  const i = THINKING_CYCLE.indexOf(value as (typeof THINKING_CYCLE)[number]);
  if (i < 0) return "low"; // unbekannte Stufe (z. B. Mittel): wieder von vorn
  return THINKING_CYCLE[(i + 1) % THINKING_CYCLE.length];
}
