import { useEffect, useState } from "react";
import { Lock, Pencil, Plus, ShieldCheck, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { api, errorMessage } from "@/lib/api";
import { groupPermissions, permissionSummary, roleLabel } from "@/lib/roles";
import type { PermissionInfo, RoleInfo } from "@/lib/types";

function RoleDialog({
  open,
  role,
  catalog,
  onOpenChange,
  onSaved,
}: {
  open: boolean;
  role: RoleInfo | null;
  catalog: PermissionInfo[];
  onOpenChange: (open: boolean) => void;
  onSaved: () => void;
}) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [perms, setPerms] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const readOnly = role?.builtin ?? false;

  useEffect(() => {
    if (!open) return;
    setName(role ? roleLabel(role.name) : "");
    setDescription(role?.description ?? "");
    setPerms(role?.permissions ?? []);
  }, [open, role]);

  const submit = async () => {
    setBusy(true);
    try {
      const body = { name, description, permissions: perms };
      if (role) await api.patch(`/api/roles/${role.id}`, body);
      else await api.post("/api/roles", body);
      toast.success(role ? "Rolle gespeichert" : "Rolle angelegt");
      onSaved();
      onOpenChange(false);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const all = perms.includes("*");
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{role ? (readOnly ? "Rolle ansehen" : "Rolle bearbeiten") : "Neue Rolle"}</DialogTitle>
        </DialogHeader>
        <div className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="r-name">Name</Label>
            <Input id="r-name" value={name} disabled={readOnly} onChange={(e) => setName(e.target.value)} autoFocus />
          </div>
          <div className="space-y-2">
            <Label htmlFor="r-desc">Beschreibung</Label>
            <Textarea
              id="r-desc"
              rows={2}
              value={description}
              disabled={readOnly}
              onChange={(e) => setDescription(e.target.value)}
            />
          </div>
          <div className="space-y-3">
            <Label>Rechte</Label>
            {readOnly ? (
              <p className="text-xs text-muted-foreground">
                Eingebaute Rollen sind fest. Für andere Rechte lege eine eigene Rolle an.
              </p>
            ) : null}
            {groupPermissions(catalog).map(({ group, items }) => (
              <div key={group} className="space-y-1">
                <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">{group}</p>
                <div className="rounded-lg border border-border-base p-1">
                  {items.map((p) => (
                    <label
                      key={p.key}
                      className="flex cursor-pointer items-center gap-2 rounded px-2 py-1.5 text-sm hover:bg-hover"
                    >
                      <input
                        type="checkbox"
                        className="size-4"
                        disabled={readOnly}
                        checked={all || perms.includes(p.key)}
                        onChange={(e) =>
                          setPerms((prev) =>
                            e.target.checked ? [...prev, p.key] : prev.filter((x) => x !== p.key),
                          )
                        }
                      />
                      <span>{p.label}</span>
                    </label>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
        <DialogFooter>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>
            {readOnly ? "Schließen" : "Abbrechen"}
          </Button>
          {readOnly ? null : (
            <Button onClick={submit} disabled={busy || !name.trim()}>
              {role ? "Speichern" : "Anlegen"}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** Rollen anlegen, ansehen, bearbeiten und löschen (Recht "roles.manage"). */
export function RolesPanel({
  roles,
  catalog,
  groupNames,
  onChanged,
}: {
  roles: RoleInfo[];
  catalog: PermissionInfo[];
  groupNames: Map<number, string>;
  onChanged: () => void;
}) {
  const [dialog, setDialog] = useState<{ open: boolean; role: RoleInfo | null }>({ open: false, role: null });
  const [remove, setRemove] = useState<RoleInfo | null>(null);

  const doRemove = async () => {
    if (!remove) return;
    try {
      await api.del(`/api/roles/${remove.id}`);
      toast.success("Rolle gelöscht");
      onChanged();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setRemove(null);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">
          Eine Rolle ist eine Menge von Rechten. Sie gilt für ein Konto direkt oder über seine Gruppen (samt Obergruppen).
        </p>
        <Button onClick={() => setDialog({ open: true, role: null })}>
          <Plus className="size-4" />
          Neue Rolle
        </Button>
      </div>
      <Card>
        <CardContent className="p-0">
          {roles.map((r) => (
            <div
              key={r.id}
              className="flex flex-wrap items-center gap-3 border-b border-border-base px-3 py-1.5 transition-colors last:border-0 hover:bg-hover/40"
            >
              <ShieldCheck className="size-4 shrink-0 text-muted-foreground" />
              <div className="min-w-0 flex-1">
                <p className="flex items-center gap-2 truncate text-sm font-medium">
                  {roleLabel(r.name)}
                  {r.builtin ? (
                    <Badge variant="secondary" className="px-1.5 py-0 text-[10px]">
                      <Lock className="size-3" />
                      eingebaut
                    </Badge>
                  ) : null}
                </p>
                <p className="truncate text-xs text-muted-foreground" title={permissionSummary(r, catalog)}>
                  {permissionSummary(r, catalog)}
                </p>
                <p className="truncate text-xs text-muted-foreground">
                  {r.user_count} Benutzer
                  {r.group_ids.length ? ` · Gruppen: ${r.group_ids.map((id) => groupNames.get(id) ?? "?").join(", ")}` : ""}
                </p>
              </div>
              <Button
                variant="ghost"
                size="icon-sm"
                title={r.builtin ? "Ansehen" : "Bearbeiten"}
                onClick={() => setDialog({ open: true, role: r })}
              >
                <Pencil className="size-4" />
              </Button>
              {r.builtin ? null : (
                <Button variant="ghost" size="icon-sm" title="Löschen" onClick={() => setRemove(r)}>
                  <Trash2 className="size-4" />
                </Button>
              )}
            </div>
          ))}
        </CardContent>
      </Card>
      <RoleDialog
        open={dialog.open}
        role={dialog.role}
        catalog={catalog}
        onOpenChange={(o) => setDialog((d) => ({ ...d, open: o }))}
        onSaved={onChanged}
      />
      <ConfirmDialog
        open={remove !== null}
        onOpenChange={(o) => !o && setRemove(null)}
        title="Rolle löschen?"
        description={`„${remove?.name ?? ""}“ wird gelöscht. Das geht nur, wenn niemand sie mehr nutzt.`}
        confirmLabel="Löschen"
        onConfirm={doRemove}
      />
    </div>
  );
}
