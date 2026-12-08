import { useEffect, useState } from "react";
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

export interface PromptValues {
  name: string;
  description: string;
  body: string;
}

interface PromptDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  initial?: PromptValues;
  onSubmit: (values: PromptValues) => Promise<void>;
}

// Anlegen und Bearbeiten eines gespeicherten Prompts.
export function PromptDialog({ open, onOpenChange, title, initial, onSubmit }: PromptDialogProps) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (open) {
      setName(initial?.name ?? "");
      setDescription(initial?.description ?? "");
      setBody(initial?.body ?? "");
    }
  }, [open, initial?.name, initial?.description, initial?.body]);

  const valid = name.trim().length > 0 && body.trim().length > 0;

  const submit = async () => {
    if (!valid) return;
    setBusy(true);
    try {
      await onSubmit({ name: name.trim(), description: description.trim(), body });
      onOpenChange(false);
    } catch {
      // die Seite zeigt den Fehler; der Dialog bleibt offen
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>
            Im Chat tippst du <code>/</code> und den Namen, dann wird der Text ins Eingabefeld eingefügt.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="prompt-name">Name</Label>
            <Input
              id="prompt-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="z. B. Zusammenfassung"
              maxLength={60}
              autoFocus
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="prompt-desc">Beschreibung (optional)</Label>
            <Input
              id="prompt-desc"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Wofür ist der Prompt?"
              maxLength={300}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="prompt-body">Text</Label>
            <Textarea
              id="prompt-body"
              value={body}
              onChange={(e) => setBody(e.target.value)}
              rows={9}
              placeholder={"Fasse {{thema}} in fünf Sätzen für {{zielgruppe}} zusammen."}
            />
            <p className="text-xs text-muted-foreground">
              Mit <code>{"{{name}}"}</code> legst du Platzhalter an. Im Chat springst du mit Tab von einem zum nächsten.
            </p>
          </div>
        </div>
        <DialogFooter>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>
            Abbrechen
          </Button>
          <Button onClick={submit} disabled={!valid || busy}>
            Speichern
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
