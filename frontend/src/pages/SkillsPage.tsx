import { useRef, useState } from "react";
import { Download, FileText, Pencil, Plus, Share2, Sparkles, Terminal, Trash2, Upload } from "lucide-react";
import { toast } from "sonner";
import { AccessDialog } from "@/components/AccessDialog";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { SkillDialog } from "@/components/SkillDialog";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { api, csrfHeaders, errorMessage } from "@/lib/api";
import type { SkillItem } from "@/lib/skills";
import type { AccessInfo } from "@/lib/types";
import { useSkills } from "@/lib/useSkills";

export function SkillsPage() {
  const { enabled, can_create, can_share, can_scripts, scripts_enabled, skills, loading, refetch } = useSkills();
  const [editing, setEditing] = useState<SkillItem | "new" | null>(null);
  const [deleting, setDeleting] = useState<SkillItem | null>(null);
  const [sharing, setSharing] = useState<SkillItem | null>(null);
  const importRef = useRef<HTMLInputElement>(null);

  const remove = async (s: SkillItem) => {
    try {
      await api.del(`/api/skills/${s.id}`);
      await refetch();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  const importZip = async (file: File) => {
    const form = new FormData();
    form.append("file", file);
    try {
      const created = await api.post<SkillItem>("/api/skills/import", form);
      toast.success(`Skill „${created.name}“ importiert`);
      await refetch();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  const exportZip = async (s: SkillItem) => {
    try {
      const res = await fetch(`/api/skills/${s.id}/export`, { credentials: "same-origin", headers: csrfHeaders() });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement("a");
      a.href = url;
      a.download = `${s.name}.zip`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  if (!loading && !enabled) {
    return <div className="p-6 text-sm text-muted-foreground">Skills sind von der Administration abgeschaltet.</div>;
  }

  return (
    <div className="h-full overflow-y-auto">
      <div className="w-full space-y-6 p-6">
        <div className="flex flex-col items-start justify-between gap-4 border-b border-border-base pb-4 sm:flex-row sm:items-center">
          <div>
            <h1 className="text-2xl font-semibold">Skills</h1>
            <p className="text-sm text-muted-foreground">
              Arbeitsanleitungen für das Modell. Wähle im Chat mit <code>/</code> einen Skill, oder bitte das Modell, einen für dich anzulegen.
            </p>
          </div>
          {can_create ? (
            <div className="flex gap-2">
              <Button variant="secondary" onClick={() => importRef.current?.click()}>
                <Upload className="size-4" />
                Importieren
              </Button>
              <input
                ref={importRef}
                type="file"
                accept=".zip,application/zip"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) void importZip(f);
                  e.target.value = "";
                }}
              />
              <Button onClick={() => setEditing("new")}>
                <Plus className="size-4" />
                Neuer Skill
              </Button>
            </div>
          ) : null}
        </div>

        {loading ? (
          <p className="text-muted-foreground">Lade…</p>
        ) : skills.length === 0 ? (
          <p className="text-sm text-muted-foreground">Noch keine Skills.</p>
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
            {skills.map((s) => (
              <Card key={s.id} className="h-full p-4">
                <CardContent className="flex h-full flex-col gap-3 p-0">
                  <div className="flex items-start gap-3">
                    <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-primary">
                      <Sparkles className="size-5 text-primary-foreground" />
                    </div>
                    <div className="min-w-0 flex-1">
                      <h2 className="truncate font-semibold">/{s.name}</h2>
                      <span className="text-xs text-muted-foreground">
                        {s.mine ? (s.is_public ? "öffentlich" : "privat") : `von ${s.owner ?? "?"}`} · Version {s.version}
                      </span>
                    </div>
                  </div>
                  <p className="line-clamp-3 flex-1 text-sm text-muted-foreground">{s.description || "Keine Beschreibung"}</p>
                  <div className="flex gap-4 text-xs text-muted-foreground">
                    <span className="flex items-center gap-1">
                      <FileText className="size-3.5" />
                      {s.files.length} Dateien
                    </span>
                    {s.has_scripts ? (
                      <span className="flex items-center gap-1" title={scripts_enabled ? "Enthält Skripte" : "Enthält Skripte, die gerade abgeschaltet sind"}>
                        <Terminal className="size-3.5" />
                        Skripte{scripts_enabled ? "" : " (aus)"}
                      </span>
                    ) : null}
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {s.mine ? (
                      <>
                        <Button variant="ghost" size="sm" onClick={() => setEditing(s)}>
                          <Pencil className="size-4" />
                          Bearbeiten
                        </Button>
                        {can_share ? (
                          <Button variant="ghost" size="sm" onClick={() => setSharing(s)}>
                            <Share2 className="size-4" />
                            Freigeben
                          </Button>
                        ) : null}
                      </>
                    ) : null}
                    <Button variant="ghost" size="sm" onClick={() => void exportZip(s)}>
                      <Download className="size-4" />
                      Export
                    </Button>
                    {s.mine ? (
                      <Button variant="ghost" size="sm" className="ml-auto text-destructive" onClick={() => setDeleting(s)}>
                        <Trash2 className="size-4" />
                        Löschen
                      </Button>
                    ) : null}
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        )}
      </div>

      <SkillDialog
        open={editing !== null}
        onOpenChange={(o) => !o && setEditing(null)}
        skill={editing && editing !== "new" ? editing : null}
        scriptsAllowed={can_scripts && scripts_enabled}
        onChanged={() => void refetch()}
      />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(o) => !o && setDeleting(null)}
        title="Skill löschen?"
        description={deleting ? `„/${deleting.name}“ wird mit allen Dateien gelöscht, auch für alle, denen er freigegeben ist.` : undefined}
        confirmLabel="Löschen"
        destructive
        onConfirm={() => {
          if (deleting) void remove(deleting);
          setDeleting(null);
        }}
      />
      <AccessDialog
        open={sharing !== null}
        onOpenChange={(o) => !o && setSharing(null)}
        title="Freigaben"
        description={sharing ? `Wer darf „/${sharing.name}“ nutzen?` : undefined}
        publicLabel="Für alle angemeldeten Nutzer sichtbar"
        readLabel="Nutzen"
        allowWrite={false}
        load={() => api.get<AccessInfo>(`/api/skills/${sharing?.id}/access`)}
        save={async (info) => {
          const saved = await api.put<AccessInfo>(`/api/skills/${sharing?.id}/access`, info);
          await refetch();
          return saved;
        }}
      />
    </div>
  );
}
