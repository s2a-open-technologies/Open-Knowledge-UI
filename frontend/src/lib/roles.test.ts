import { describe, expect, it } from "vitest";
import { groupPermissions, permissionSummary, roleLabel } from "./roles";

const catalog = [
  { key: "a", label: "A", group: "G1" },
  { key: "b", label: "B", group: "G2" },
  { key: "c", label: "C", group: "G1" },
];

describe("roles", () => {
  it("benennt eingebaute Rollen und lässt eigene stehen", () => {
    expect([roleLabel("user"), roleLabel("admin"), roleLabel("Auditor")]).toEqual(["Nutzer", "Admin", "Auditor"]);
  });
  it("gruppiert Rechte nach Bereich", () => {
    expect(groupPermissions(catalog).map((g) => [g.group, g.items.length])).toEqual([["G1", 2], ["G2", 1]]);
  });
  it("fasst Rechte zusammen", () => {
    expect(permissionSummary({ permissions: ["*"] }, catalog)).toBe("Alle Rechte");
    expect(permissionSummary({ permissions: ["c", "a"] }, catalog)).toBe("A, C");
    expect(permissionSummary({ permissions: [] }, catalog)).toBe("Keine Rechte");
  });
});
