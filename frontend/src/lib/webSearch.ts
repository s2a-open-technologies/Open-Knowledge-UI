import type { Knowledge } from "./types";

/**
 * Websuche entfällt, sobald eine Datenbank-Quelle (SQL oder externe Vektordatenbank) im Chat ist.
 * Spiegelt die Auswahl im Backend (`_select_knowledge`): Modell-Knowledge ist die Basis, eigene
 * Auswahl kommt nur dazu, wenn erlaubt; ohne Basis zählt die Auswahl (null = alles Lesbare).
 */
export function webSearchBlocked(
  knowledge: Pick<Knowledge, "id" | "kind">[],
  selected: string[] | null,
  base: string[],
  locked: boolean,
): boolean {
  const ids = new Set<string>(base);
  if (base.length === 0) {
    (selected ?? knowledge.map((k) => k.id)).forEach((id) => ids.add(id));
  } else if (!locked) {
    (selected ?? []).forEach((id) => ids.add(id));
  }
  return knowledge.some((k) => ids.has(k.id) && (k.kind === "sql" || k.kind === "external"));
}
