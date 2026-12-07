import { describe, expect, it } from "vitest";
import { clampOpacity, isAllowedType, parseStored, scaleSize } from "./chatBackground";

describe("chatBackground", () => {
  it("erlaubt nur SVG, PNG und JPG", () => {
    expect(isAllowedType({ type: "image/png", name: "a.png" })).toBe(true);
    expect(isAllowedType({ type: "image/jpeg", name: "a.jpg" })).toBe(true);
    expect(isAllowedType({ type: "image/svg+xml", name: "a.svg" })).toBe(true);
    expect(isAllowedType({ type: "", name: "a.JPEG" })).toBe(true);
    expect(isAllowedType({ type: "image/gif", name: "a.gif" })).toBe(false);
    expect(isAllowedType({ type: "text/html", name: "a.svg.html" })).toBe(false);
  });

  it("begrenzt die Deckkraft auf 5 bis 100", () => {
    expect(clampOpacity(0)).toBe(5);
    expect(clampOpacity(250)).toBe(100);
    expect(clampOpacity(33.4)).toBe(33);
    expect(clampOpacity(NaN)).toBe(20);
  });

  it("verkleinert nur große Bilder und behält das Seitenverhältnis", () => {
    expect(scaleSize(800, 600)).toEqual([800, 600]);
    expect(scaleSize(3840, 2160)).toEqual([1920, 1080]);
    expect(scaleSize(1000, 4000)).toEqual([480, 1920]);
  });

  it("liest gespeicherte Werte defensiv", () => {
    expect(parseStored(null)).toBeNull();
    expect(parseStored("kaputt")).toBeNull();
    expect(parseStored(JSON.stringify({ src: "https://evil/x.png", opacity: 50 }))).toBeNull();
    expect(parseStored(JSON.stringify({ src: "data:image/png;base64,AA", opacity: 500 }))).toEqual({
      src: "data:image/png;base64,AA",
      opacity: 100,
    });
  });
});
