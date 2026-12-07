import { describe, expect, it } from "vitest";
import { webSearchBlocked } from "./webSearch";

const kb = [
  { id: "l", kind: "local" as const },
  { id: "s", kind: "sql" as const },
  { id: "e", kind: "external" as const },
];

describe("webSearchBlocked", () => {
  it("sperrt bei manuell gewähltem SQL- oder externem Knowledge", () => {
    expect(webSearchBlocked(kb, ["s"], [], false)).toBe(true);
    expect(webSearchBlocked(kb, ["e"], [], false)).toBe(true);
  });
  it("sperrt nicht bei lokalem Knowledge", () => {
    expect(webSearchBlocked(kb, ["l"], [], false)).toBe(false);
  });
  it("null = alles Lesbare, also gesperrt, sobald eine Datenbank dabei ist", () => {
    expect(webSearchBlocked(kb, null, [], false)).toBe(true);
    expect(webSearchBlocked([kb[0]], null, [], false)).toBe(false);
  });
  it("sperrt bei Datenbank am Modell", () => {
    expect(webSearchBlocked(kb, [], ["s"], true)).toBe(true);
  });
  it("Auswahl zählt bei gesperrtem Modell nicht", () => {
    expect(webSearchBlocked(kb, ["s"], ["l"], true)).toBe(false);
    expect(webSearchBlocked(kb, ["s"], ["l"], false)).toBe(true);
  });
});
