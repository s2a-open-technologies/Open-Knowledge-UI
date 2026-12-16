import { describe, expect, it } from "vitest";
import { defaultThinkingText, nextThinking, thinkingLabel } from "@/lib/thinking";

describe("thinking", () => {
  it("benennt die Stufen deutsch", () => {
    expect(thinkingLabel("high")).toBe("Hoch");
    expect(thinkingLabel("xhigh")).toBe("Sehr hoch");
  });

  it("ohne Angabe gilt Aus (so läuft ein Modell ohne Einstellung)", () => {
    expect(thinkingLabel(undefined)).toBe("Aus");
    expect(defaultThinkingText("medium")).toBe("Modellstandard (Mittel)");
    expect(defaultThinkingText(undefined)).toBe("Modellstandard (Aus)");
  });

  it("schaltet im Chat Modellstandard -> Niedrig -> Hoch -> Sehr hoch -> Aus -> Modellstandard", () => {
    expect(nextThinking("")).toBe("low");
    expect(nextThinking("low")).toBe("high");
    expect(nextThinking("high")).toBe("xhigh");
    expect(nextThinking("xhigh")).toBe("none");
    expect(nextThinking("none")).toBe("");
    expect(nextThinking("medium")).toBe("low");
  });
});
