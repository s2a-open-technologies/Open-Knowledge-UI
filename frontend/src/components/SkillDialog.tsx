import { useEffect, useState } from "react";
import { FilePlus, FileText, Loader2, Pencil, Terminal, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { api, errorMessage } from "@/lib/api";
import type { SkillItem } from "@/lib/skills";

interface SkillDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** null = neuer Skill */
  skill: SkillItem | null;
  scriptsAllowed: boolean;
  onChanged: () => void;
}

interface FileEdit {
  path: string;
  content: string;
  isNew: boolean;
}

// Anlegen und Bearbeiten eines Skills samt Dateien.
export function SkillDialog({ open, onOpenChange, skill, scriptsAllowed, onChanged }: SkillDialogProps) {
  const [current, setCurrent] = useState<SkillItem | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [instructions, setInstructions] = useState("");
  const [busy, setBusy] = useState(false);
  const [file, setFile] = useState<FileEdit | null>(null);

  useEffect(() => {
    if (!open) return;
    setFile(null);
    setCurrent(null);
    setName(skill?.name ?? "");
    setDescription(skill?.description ?? "");
    setInstructions("");
    if (!skill) return;
    api
      .get<SkillItem>(`/api/skills/${skill.id}`)
      .then((full) => {
        setCurrent(full);
        setInstructions(full.instructions ?? "");
      })
      .catch((e) => toast.error(errorMessage(e)));
  }, [open, skill]);

  const valid = name.trim().length > 0 && instructions.trim().length > 0;

  const save = async () => {
    if (!valid) return;
    setBusy(true);
    try {
      const body = { name: name.trim(), description: description.trim(), instructions };
      const saved = current
        ? await api.put<SkillItem>(`/api/skills/${current.id}`, body)
        : await api.post<SkillItem>("/api/skills", body);
      setCurrent(saved);
      onChanged();
      if (!current) toast.success("Skill gespeichert. Du kannst jetzt Dateien hinzufügen.");
      else onOpenChange(false);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const openFile = async (path: string) => {
    if (!current) return;
    try {
      const r = await api.get<{ content: string }>(
        `/api/skills/${current.id}/file?path=${encodeURIComponent(path)}`,
      );
      setFile({ path, content: r.content, isNew: false });
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  const saveFile = async () => {
    if (!current || !file) return;
    setBusy(true);
    try {
      setCurrent(await api.put<SkillItem>(`/api/skills/${current.id}/files`, { path: file.path, content: file.content }));
      onChanged();
      setFile(null);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const removeFile = async (path: string) => {
    if (!current) return;
    try {
      setCurrent(await api.del<SkillItem>(`/api/skills/${current.id}/file?path=${encodeURIComponent(path)}`));
      onChanged();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>{skill ? "Skill bearbeiten" : "Neuer Skill"}</DialogTitle>
          <DialogDescription>
            Ein Skill ist eine Arbeitsanleitung, die du im Chat mit <code>/</code> wählst. Das Modell arbeitet dann nach deinen
            Anweisungen und kann die Dateien des Skills nachlesen.
          </DialogDescription>
        </DialogHeader>

        {file ? (
          <div className="space-y-3">
            <div className="space-y-2">
              <Label htmlFor="skill-file-path">Dateiname</Label>
              <Input
                id="skill-file-path"
                value={file.path}
                disabled={!file.isNew}
                onChange={(e) => setFile({ ...file, path: e.target.value })}
                placeholder="z. B. vorlage.md oder beispiele/fall1.md"
              />
              <p className="text-xs text-muted-foreground">
                Erlaubt: .md, .txt, .csv, .json, .yaml
                {scriptsAllowed ? ", .py (Skript, läuft im Worker ohne Netz)" : ". Skripte (.py) sind abgeschaltet oder dir nicht erlaubt"}.
              </p>
            </div>
            <Textarea
              value={file.content}
              onChange={(e) => setFile({ ...file, content: e.target.value })}
              rows={14}
              className="font-mono text-xs"
              aria-label="Dateiinhalt"
            />
            <DialogFooter>
              <Button variant="secondary" onClick={() => setFile(null)}>
                Zurück
              </Button>
              <Button onClick={saveFile} disabled={busy || !file.path.trim()}>
                {busy ? <Loader2 className="size-4 animate-spin" /> : null}
                Datei speichern
              </Button>
            </DialogFooter>
          </div>
        ) : (
          <>
            <div className="space-y-4">
              <div className="space-y-2">
                <Label htmlFor="skill-name">Name</Label>
                <Input
                  id="skill-name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="z. B. Vertrag prüfen"
                  maxLength={60}
                  autoFocus
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="skill-desc">Beschreibung (optional)</Label>
                <Input
                  id="skill-desc"
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Wofür ist der Skill da?"
                  maxLength={300}
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="skill-instr">Anweisungen (Markdown)</Label>
                <Textarea
                  id="skill-instr"
                  value={instructions}
                  onChange={(e) => setInstructions(e.target.value)}
                  rows={10}
                  placeholder={"1. Lies den Vertrag.\n2. Prüfe Laufzeit, Kündigung und Haftung.\n3. Fasse Risiken in einer Tabelle zusammen."}
                />
              </div>

              {current ? (
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <Label>Dateien ({current.files.length})</Label>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setFile({ path: "", content: "", isNew: true })}
                    >
                      <FilePlus className="size-4" />
                      Datei hinzufügen
                    </Button>
                  </div>
                  {current.files.length === 0 ? (
                    <p className="text-sm text-muted-foreground">Noch keine Dateien.</p>
                  ) : (
                    <ul className="divide-y divide-border-base rounded-lg border border-border-base">
                      {current.files.map((f) => (
                        <li key={f.path} className="flex items-center gap-2 px-3 py-2 text-sm">
                          {f.kind === "script" ? (
                            <Terminal className="size-4 shrink-0 text-muted-foreground" />
                          ) : (
                            <FileText className="size-4 shrink-0 text-muted-foreground" />
                          )}
                          <span className="min-w-0 flex-1 truncate">{f.path}</span>
                          <span className="text-xs text-muted-foreground">{(f.size / 1000).toFixed(1)} KB</span>
                          <Button variant="ghost" size="icon" className="size-7" onClick={() => void openFile(f.path)} aria-label="Datei bearbeiten">
                            <Pencil className="size-4" />
                          </Button>
                          <Button variant="ghost" size="icon" className="size-7 text-destructive" onClick={() => void removeFile(f.path)} aria-label="Datei löschen">
                            <Trash2 className="size-4" />
                          </Button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              ) : (
                <p className="text-xs text-muted-foreground">Dateien kannst du hinzufügen, sobald der Skill gespeichert ist.</p>
              )}
            </div>
            <DialogFooter>
              <Button variant="secondary" onClick={() => onOpenChange(false)}>
                Schließen
              </Button>
              <Button onClick={save} disabled={!valid || busy}>
                {busy ? <Loader2 className="size-4 animate-spin" /> : null}
                Speichern
              </Button>
            </DialogFooter>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
