/** Gruppen als Baum: Tiefensuche in Namensreihenfolge, mit Tiefe und Pfad ("Vertrieb › Süd"). */
export interface GroupNode<T extends { id: number; name: string; parent_id?: number | null }> {
  group: T;
  depth: number;
  path: string;
}

export function groupTree<T extends { id: number; name: string; parent_id?: number | null }>(
  groups: T[],
): GroupNode<T>[] {
  const ids = new Set(groups.map((g) => g.id));
  const children = new Map<number | null, T[]>();
  for (const g of groups) {
    // Unbekannte Obergruppe: als Wurzel zeigen
    const parent = g.parent_id != null && ids.has(g.parent_id) ? g.parent_id : null;
    children.set(parent, [...(children.get(parent) ?? []), g]);
  }
  const out: GroupNode<T>[] = [];
  const seen = new Set<number>();
  const walk = (parent: number | null, depth: number, prefix: string) => {
    const list = [...(children.get(parent) ?? [])].sort((a, b) =>
      a.name.localeCompare(b.name, "de", { sensitivity: "base" }),
    );
    for (const g of list) {
      if (seen.has(g.id)) continue; // Zyklenschutz
      seen.add(g.id);
      const path = prefix ? `${prefix} › ${g.name}` : g.name;
      out.push({ group: g, depth, path });
      walk(g.id, depth + 1, path);
    }
  };
  walk(null, 0, "");
  return out;
}

/** IDs der Gruppe und aller Untergruppen (als Obergruppe nicht waehlbar). */
export function descendantIds(groups: { id: number; parent_id?: number | null }[], id: number): Set<number> {
  const result = new Set<number>([id]);
  let grew = true;
  while (grew) {
    grew = false;
    for (const g of groups) {
      if (g.parent_id != null && result.has(g.parent_id) && !result.has(g.id)) {
        result.add(g.id);
        grew = true;
      }
    }
  }
  return result;
}
