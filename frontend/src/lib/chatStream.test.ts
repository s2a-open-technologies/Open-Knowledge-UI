import { describe, expect, it } from "vitest";
import { applyStreamEvent, isBusy, visibleImageIds, waitForAttachments, waitingText, type LiveMessage } from "@/lib/chatStream";
import type { ChatAttachment } from "@/lib/types";

const base: LiveMessage = { role: "assistant", content: "" };
const att = (filename: string, status: string) => ({ id: filename, filename, status }) as ChatAttachment;

describe("applyStreamEvent", () => {
  it("haengt Tokens an und veraendert das Original nicht", () => {
    const a = applyStreamEvent(base, { token: "Hal" });
    const b = applyStreamEvent(a, { token: "lo" });
    expect(b.content).toBe("Hallo");
    expect(base.content).toBe("");
  });

  it("zweimal angewendet auf dieselbe Nachricht doppelt nichts (StrictMode)", () => {
    const event = { tool_start: "search", token: "x" };
    expect(applyStreamEvent(base, event)).toEqual(applyStreamEvent(base, event));
    expect(applyStreamEvent(base, event).timeline).toEqual([
      { kind: "tool", name: "search", status: "running" },
    ]);
  });

  it("schliesst das laufende Werkzeug und beendet das Streaming", () => {
    let m = applyStreamEvent({ ...base, streaming: true }, { tool_start: "search" });
    m = applyStreamEvent(m, { tool_end: "search" });
    expect(m.timeline).toEqual([
      { kind: "tool", name: "search", status: "done" },
    ]);
    expect(applyStreamEvent(m, { done: true }).streaming).toBe(false);
  });

  it("haengt Denktext an den laufenden Block und beginnt nach reasoning_new neu", () => {
    let m = applyStreamEvent(base, { reasoning: "Erst" });
    m = applyStreamEvent(m, { reasoning: " nachdenken." });
    expect(m.timeline).toEqual([
      { kind: "reasoning", text: "Erst nachdenken." },
    ]);

    m = applyStreamEvent(m, { reasoning_new: true, reasoning: "Neuer Block." });
    m = applyStreamEvent(m, { tool_start: "search" });
    m = applyStreamEvent(m, { reasoning: "Nach dem Tool." });

    expect(
      (m.timeline ?? []).map((item) =>
        item.kind === "reasoning" ? item.text : item.name,
      ),
    ).toEqual(["Erst nachdenken.", "Neuer Block.", "search", "Nach dem Tool."]);
  });

  it("fuegt Quellen ohne Duplikate hinzu", () => {
    const s = { filename: "a.pdf", section: "1", score: 1 };
    const m = applyStreamEvent(applyStreamEvent(base, { source_list: [s] }), {
      source_list: [s, { filename: "b.pdf", section: "2", score: 1 }],
    });
    expect(m.sources).toHaveLength(2);
  });
});

describe("Anhaenge", () => {
  it("Bilder warten nur auf den Upload, wenn das Modell sie sieht", () => {
    expect(isBusy(att("a.png", "processing"), true)).toBe(false);
    expect(isBusy(att("a.png", "processing"), false)).toBe(true);
    expect(isBusy(att("a.pdf", "processing"), true)).toBe(true);
    expect(isBusy(att("a.png", "uploading"), true)).toBe(true);
  });

  it("waitingText nennt die Dateien und passt die Einzahl an", () => {
    expect(waitingText([att("a.pdf", "ready")], false)).toBeUndefined();
    expect(waitingText([att("a.pdf", "processing")], false)).toBe("Warte, bis „a.pdf“ gelesen ist …");
    expect(waitingText([att("a.pdf", "processing"), att("b.pdf", "uploading")], false)).toBe(
      "Warte, bis „a.pdf“, „b.pdf“ gelesen sind …",
    );
  });
});

describe("waitForAttachments", () => {
  it("kehrt sofort zurueck, wenn nichts wartet", async () => {
    await expect(waitForAttachments(() => [att("a.pdf", "ready")], false, new AbortController().signal)).resolves.toBeUndefined();
  });

  it("bricht bei Abbruch mit AbortError ab", async () => {
    const c = new AbortController();
    c.abort();
    await expect(waitForAttachments(() => [att("a.pdf", "processing")], false, c.signal)).rejects.toMatchObject({ name: "AbortError" });
  });

  it("meldet eine Zeitueberschreitung", async () => {
    await expect(
      waitForAttachments(() => [att("a.pdf", "processing")], false, new AbortController().signal, -1, 1),
    ).rejects.toThrow("zu lange");
  });

  it("endet, sobald der Anhang fertig ist", async () => {
    const list = [att("a.pdf", "processing")];
    setTimeout(() => (list[0] = att("a.pdf", "ready")), 5);
    await waitForAttachments(() => list, false, new AbortController().signal, 1000, 2);
  });
});

describe("visibleImageIds", () => {
  it("liefert nur fertige Bilder und nur bei Bild-Modellen", () => {
    const list = [att("a.png", "ready"), att("b.pdf", "ready"), att("c.png", "error"), att("d.png", "uploading")];
    expect(visibleImageIds(list, true)).toEqual(["a.png"]);
    expect(visibleImageIds(list, false)).toEqual([]);
  });
});

describe("tool_figure", () => {
  it("sammelt Diagramme an der Antwort", () => {
    const base = { role: "assistant" as const, content: "", streaming: true };
    const fig = { data: [{ type: "bar", x: ["a"], y: [1] }] };
    const m = applyStreamEvent(applyStreamEvent(base, { tool_figure: fig }), { tool_figure: fig });
    expect(m.figures).toHaveLength(2);
    expect(base).not.toHaveProperty("figures");
  });
});
