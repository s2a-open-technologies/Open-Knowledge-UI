import { describe, expect, it } from "vitest";
import { descendantIds, groupTree } from "./groups";

const groups = [
  { id: 1, name: "Vertrieb", parent_id: null },
  { id: 2, name: "Süd", parent_id: 1 },
  { id: 3, name: "Einkauf" },
  { id: 4, name: "Nord", parent_id: 1 },
];

describe("groupTree", () => {
  it("ordnet Untergruppen unter ihre Obergruppe, mit Tiefe und Pfad", () => {
    expect(groupTree(groups).map((n) => [n.group.name, n.depth, n.path])).toEqual([
      ["Einkauf", 0, "Einkauf"],
      ["Vertrieb", 0, "Vertrieb"],
      ["Nord", 1, "Vertrieb › Nord"],
      ["Süd", 1, "Vertrieb › Süd"],
    ]);
  });
  it("zeigt Gruppen mit unbekannter Obergruppe als Wurzel", () => {
    expect(groupTree([{ id: 1, name: "A", parent_id: 99 }]).map((n) => n.depth)).toEqual([0]);
  });
  it("bricht Zyklen ab", () => {
    const cyc = [
      { id: 1, name: "A", parent_id: 2 },
      { id: 2, name: "B", parent_id: 1 },
    ];
    expect(groupTree(cyc).length).toBeLessThanOrEqual(2);
  });
});

describe("descendantIds", () => {
  it("liefert die Gruppe und alle Untergruppen", () => {
    expect([...descendantIds(groups, 1)].sort()).toEqual([1, 2, 4]);
    expect([...descendantIds(groups, 3)]).toEqual([3]);
  });
});
