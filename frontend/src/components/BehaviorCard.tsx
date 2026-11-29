import { useCallback, useEffect, useState } from "react";
import { Eye, FileText, Loader2, Pencil, RotateCcw } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Markdown } from "@/components/Markdown";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { api, errorMessage } from "@/lib/api";

interface BehaviorSettings {
  prompt: string;
  default_prompt: string;
}

// Standard-Anweisungen für alle Modelle (Rolle, Sprache, Stil). Die Werkzeug- und Quellenregeln sind fest im Code.
export function BehaviorCard() {
  const [cfg, setCfg] = useState<BehaviorSettings | null>(null);
  const [saved, setSaved] = useState("");
  const [saving, setSaving] = useState(false);
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(false);

  // Beim Schliessen ungespeicherte Aenderungen verwerfen und zur Vorschau zurueck
  const onOpenChange = (next: boolean) => {
    setOpen(next);
    if (!next) {
      setEditing(false);
      setCfg((c) => (c ? { ...c, prompt: saved } : c));
    }
  };

  const load = useCallback(async () => {
    try {
      const data = await api.get<BehaviorSettings>("/api/admin/agent-behavior");
      setCfg(data);
      setSaved(data.prompt);
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  if (!cfg) return null;

  const save = async () => {
    setSaving(true);
    try {
      const data = await api.put<BehaviorSettings>("/api/admin/agent-behavior", { prompt: cfg.prompt });
      setCfg(data);
      setSaved(data.prompt);
      toast.success("Gespeichert");
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  const dirty = cfg.prompt !== saved;

  return (
    <>
      <Card>
        <CardContent className="flex flex-wrap items-center gap-3 p-4">
          <div className="min-w-60 flex-1">
            <h2 className="font-semibold">Standard-Anweisungen für alle Modelle</h2>
            <p className="text-sm text-muted-foreground">
              Rolle, Sprache und Stil der Antworten. Gilt für alle Modelle; die Regeln für Werkzeuge und
              Quellenangaben sind fest eingebaut.
            </p>
          </div>
          <Button size="sm" onClick={() => setOpen(true)}>
            <FileText className="size-4" />
            Anweisungen ansehen
          </Button>
        </CardContent>
      </Card>

      <Dialog open={open} onOpenChange={onOpenChange}>
        <DialogContent className="flex max-h-[88vh] flex-col gap-0 p-0 sm:max-w-3xl">
          <DialogHeader className="border-b border-border-base p-5">
            <DialogTitle>Standard-Anweisungen für alle Modelle</DialogTitle>
            <DialogDescription>
              Rolle, Sprache, Stil und wie Übersichts- oder Zusammenfassungsfragen beantwortet werden. Pro
              Modell kommt der Prompt aus der Modell-Konfiguration dazu (z. B. die Brand Voice). Die Regeln für
              Werkzeuge und Quellenangaben sind fest eingebaut und nicht änderbar, damit Aufrufe zuverlässig
              bleiben.
            </DialogDescription>
          </DialogHeader>

          <div className="min-h-0 flex-1 overflow-y-auto p-5">
            {editing ? (
              <div className="space-y-1">
                <div className="flex items-center justify-between">
                  <Label htmlFor="behavior-prompt" className="text-xs">Anweisungen (Markdown)</Label>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => setCfg({ ...cfg, prompt: cfg.default_prompt })}
                    disabled={cfg.prompt === cfg.default_prompt}
                  >
                    <RotateCcw className="size-3.5" />
                    Auf Standard zurücksetzen
                  </Button>
                </div>
                <Textarea
                  id="behavior-prompt"
                  rows={16}
                  className="bg-background font-mono text-sm"
                  value={cfg.prompt}
                  onChange={(e) => setCfg({ ...cfg, prompt: e.target.value })}
                />
              </div>
            ) : (
              <div className="rounded-2xl border border-border-base bg-background px-4 py-3">
                {cfg.prompt.trim() ? (
                  <Markdown content={cfg.prompt} />
                ) : (
                  <p className="text-sm text-muted-foreground">Keine Anweisungen hinterlegt.</p>
                )}
              </div>
            )}
          </div>

          <DialogFooter className="border-t border-border-base p-4 sm:justify-between">
            <Button variant="outline" size="sm" onClick={() => setEditing((e) => !e)}>
              {editing ? <Eye className="size-4" /> : <Pencil className="size-4" />}
              {editing ? "Vorschau" : "Bearbeiten"}
            </Button>
            <div className="flex gap-2">
              <Button variant="ghost" size="sm" onClick={() => onOpenChange(false)}>
                Schließen
              </Button>
              <Button size="sm" onClick={save} disabled={saving || !dirty}>
                {saving ? <Loader2 className="size-4 animate-spin" /> : null}
                Speichern
              </Button>
            </div>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
