import { describe, expect, it } from "vitest";
import {
  canChart,
  safeHttpUrl,
  splitFigures,
  splitSources,
  splitThink,
  splitTools,
  type SourceInfo,
  type ToolResult,
} from "@/components/chat/Message";

// Historie speichert Werkzeuge/Quellen als JSON-Block am Ende der Nachricht.
// Parser muessen bei kaputtem JSON die Blöcke trotzdem vom Text abtrennen.
describe("splitTools", () => {
  it("laesst Text ohne Block unveraendert", () => {
    const r = splitTools("Einfache Antwort");
    expect(r.body).toBe("Einfache Antwort");
    expect(r.tools).toEqual([]);
  });

  it("extrahiert den Tools-Block und trennt ihn vom Text", () => {
    const tools: ToolResult[] = [{ name: "run_pandas", output: "…", input: "df.head()" }];
    const text = `Analyse fertig\n<tools>${JSON.stringify(tools)}</tools>`;
    const r = splitTools(text);
    expect(r.body).toBe("Analyse fertig");
    expect(r.tools).toEqual(tools);
  });

  it("entfernt Block mit kaputtem JSON trotzdem (leere Tools)", () => {
    const r = splitTools("Hier die Antwort\n<tools>{kein json}</tools>");
    expect(r.body).toBe("Hier die Antwort");
    expect(r.tools).toEqual([]);
  });

  it("trennt mehrfache Zeilenumbrueche vor dem Block ab", () => {
    const r = splitTools("Text\n\n\n<tools>[]</tools>");
    expect(r.body).toBe("Text");
    expect(r.tools).toEqual([]);
  });

  it("matcht nur den Block am Ende (Text mit tools-Begriff im Fliesstext bleibt unverändert)", () => {
    const text = "Ich nutze <tools> nie fuer andere Zwecke.\n<tools>[{\"name\":\"list_files\"}]</tools>";
    const r = splitTools(text);
    expect(r.body).toBe("Ich nutze <tools> nie fuer andere Zwecke.");
    expect(r.tools).toEqual([{ name: "list_files" }]);
  });
});

describe("splitThink", () => {
  it("liest mehrere fuehrende Denkbloecke als getrennte Teile", () => {
    const r = splitThink("<think>Erster Block</think>\n<think>Zweiter Block</think>Antwort");
    expect(r.reasoning).toEqual(["Erster Block", "Zweiter Block"]);
    expect(r.body).toBe("Antwort");
  });

  it("behaelt einen ungeschlossenen Denkblock getrennt vom Text", () => {
    const r = splitThink("<think>Noch am Denken");
    expect(r.reasoning).toEqual(["Noch am Denken"]);
    expect(r.body).toBe("");
  });

  it("laesst Text ohne Denkblock unveraendert", () => {
    const r = splitThink("Einfache Antwort");
    expect(r.reasoning).toEqual([]);
    expect(r.body).toBe("Einfache Antwort");
  });
});

describe("splitSources", () => {
  it("laesst Text ohne Block unveraendert", () => {
    const r = splitSources("Antwort ohne Quellen");
    expect(r.body).toBe("Antwort ohne Quellen");
    expect(r.sources).toEqual([]);
  });

  it("extrahiert Quellen mit Titel und ID", () => {
    const sources: SourceInfo[] = [{ n: 1, filename: "Handbuch", score: 0.9, section: null, snippet: "…" }];
    const text = `Nennen wir es so\n<sources>${JSON.stringify(sources)}</sources>`;
    const r = splitSources(text);
    expect(r.body).toBe("Nennen wir es so");
    expect(r.sources).toEqual(sources);
  });

  it("entfernt Block mit kaputtem JSON trotzdem (leere Quellen)", () => {
    const r = splitSources("Antwort\n<sources>[broken]</sources>");
    expect(r.body).toBe("Antwort");
    expect(r.sources).toEqual([]);
  });
});
describe("splitFigures", () => {
  it("trennt den Diagramm-Block ab, auch hinter den Quellen", () => {
    const fig = [{ data: [{ type: "bar", y: [1] }], layout: { title: "A" } }];
    const text = `Antwort\n\n<sources>[]</sources>\n\n<figures>${JSON.stringify(fig)}</figures>`;
    const out = splitFigures(text);
    expect(out.figures).toEqual(fig);
    expect(splitSources(out.body).body).toBe("Antwort");
  });
  it("behält den Text bei kaputtem JSON", () => {
    const out = splitFigures("Hallo\n\n<figures>{kaputt</figures>");
    expect(out).toEqual({ body: "Hallo", figures: [] });
  });
  it("ohne Block unverändert", () => {
    expect(splitFigures("Hallo")).toEqual({ body: "Hallo", figures: [] });
  });
});

describe("canChart", () => {
  it("nur bei Auswertung ohne vorhandenes Diagramm", () => {
    expect(canChart([{ name: "run_pandas" }], 0)).toBe(true);
    expect(canChart([{ name: "sql_query" }], 0)).toBe(true);
    expect(canChart([{ name: "run_pandas" }], 1)).toBe(false);
    expect(canChart([{ name: "document_search_tool" }], 0)).toBe(false);
    expect(canChart([], 0)).toBe(false);
  });
});

describe("safeHttpUrl", () => {
  it("lässt nur http(s) zu", () => {
    expect(safeHttpUrl("https://example.org/a?b=1")).toBe("https://example.org/a?b=1");
    expect(safeHttpUrl("http://example.org")).toBe("http://example.org/");
    expect(safeHttpUrl("javascript:alert(1)")).toBeNull();
    expect(safeHttpUrl("data:text/html,<script>")).toBeNull();
    expect(safeHttpUrl("file:///etc/passwd")).toBeNull();
    expect(safeHttpUrl("kein link")).toBeNull();
    expect(safeHttpUrl(undefined)).toBeNull();
    expect(safeHttpUrl("")).toBeNull();
  });
});
