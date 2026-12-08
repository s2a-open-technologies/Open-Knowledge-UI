/** Denkstufen eines Chat-Modells. Leer = so, wie das Modell eingestellt ist. */
export const THINKING_LEVELS = [
  { value: "none", label: "Aus" },
  { value: "low", label: "Niedrig" },
  { value: "medium", label: "Mittel" },
  { value: "high", label: "Hoch" },
  { value: "max", label: "Maximal" },
] as const;

export function thinkingLabel(value: string | undefined | null): string {
  return THINKING_LEVELS.find((l) => l.value === value)?.label ?? "Aus";
}

/** Text der Standard-Auswahl: nennt die Stufe, mit der das Modell sonst läuft. */
export function defaultThinkingText(modelDefault: string | undefined | null): string {
  return `Modellstandard (${thinkingLabel(modelDefault)})`;
}
