import type { PermissionInfo, RoleInfo } from "@/lib/types";

const BUILTIN_LABEL: Record<string, string> = { admin: "Admin", editor: "Editor", user: "Nutzer" };

/** Anzeigename einer Rolle: die eingebauten heissen "Nutzer", "Editor", "Admin", eigene wie angelegt. */
export function roleLabel(name: string): string {
  return BUILTIN_LABEL[name] ?? name;
}

/** Rechte nach Bereich gruppiert, in der Reihenfolge des Katalogs. */
export function groupPermissions(catalog: PermissionInfo[]): { group: string; items: PermissionInfo[] }[] {
  const out: { group: string; items: PermissionInfo[] }[] = [];
  for (const p of catalog) {
    const last = out.find((g) => g.group === p.group);
    if (last) last.items.push(p);
    else out.push({ group: p.group, items: [p] });
  }
  return out;
}

/** Rechte einer Rolle als Text; "*" (Admin) steht fuer alle. */
export function permissionSummary(role: Pick<RoleInfo, "permissions">, catalog: PermissionInfo[]): string {
  if (role.permissions.includes("*")) return "Alle Rechte";
  const labels = catalog.filter((p) => role.permissions.includes(p.key)).map((p) => p.label);
  return labels.length ? labels.join(", ") : "Keine Rechte";
}
