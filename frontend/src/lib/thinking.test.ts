import { describe, expect, it } from "vitest";
import { defaultThinkingText, thinkingLabel } from "@/lib/thinking";

describe("thinking", () => {
  it("benennt die Stufen deutsch", () => {
    expect(thinkingLabel("high")).toBe("Hoch");
    expect(thinkingLabel("max")).toBe("Maximal");
  });

  it("ohne Angabe gilt Aus (so läuft ein Modell ohne Einstellung)", () => {
    expect(thinkingLabel(undefined)).toBe("Aus");
    expect(defaultThinkingText("medium")).toBe("Modellstandard (Mittel)");
    expect(defaultThinkingText(undefined)).toBe("Modellstandard (Aus)");
  });
});
