import { describe, expect, it } from "vitest";
import { filterPrompts, nextPlaceholder, slashQuery, type PromptItem } from "./prompts";

const item = (name: string, description = ""): PromptItem => ({
  id: 1, name, description, body: "", placeholders: [], is_public: false, owner_id: 1, owner: null, mine: true, updated_at: null,
});

describe("slashQuery", () => {
  it("liefert den Suchtext nur für ein einzelnes Wort mit /", () => {
    expect(slashQuery("/")).toBe("");
    expect(slashQuery("/zus")).toBe("zus");
    expect(slashQuery("/zus ammen")).toBeNull();
    expect(slashQuery("hallo /zus")).toBeNull();
    expect(slashQuery("")).toBeNull();
  });
});

describe("filterPrompts", () => {
  const all = [item("Übersetzen"), item("Zusammenfassung", "kurz"), item("Kurzfassung")];
  it("zeigt ohne Suchtext alles", () => expect(filterPrompts(all, "")).toHaveLength(3));
  it("sortiert Namensanfang vor Treffer im Namen oder in der Beschreibung", () => {
    expect(filterPrompts(all, "kurz").map((p) => p.name)).toEqual(["Kurzfassung", "Zusammenfassung"]);
  });
  it("ignoriert Groß- und Kleinschreibung", () => expect(filterPrompts(all, "ÜBER")).toHaveLength(1));
});

describe("nextPlaceholder", () => {
  const text = "Fasse {{thema}} für {{ zielgruppe }} zusammen";
  it("findet den ersten und den nächsten Platzhalter", () => {
    expect(nextPlaceholder(text, 0)).toEqual([6, 15]);
    expect(nextPlaceholder(text, 15)).toEqual([20, 36]);
  });
  it("liefert null, wenn keiner mehr folgt", () => expect(nextPlaceholder(text, 36)).toBeNull());
});
