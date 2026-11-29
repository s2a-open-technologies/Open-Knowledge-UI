import { useState, type ReactNode } from "react";
import { Eye, Pencil } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Markdown } from "@/components/Markdown";

interface PromptFieldProps {
  id: string;
  label: ReactNode;
  value: string;
  onChange: (value: string) => void;
  /** Rechts neben der Beschriftung, z. B. "Standard-Prompt". */
  action?: ReactNode;
  rows?: number;
}

// Prompt als gesetzte Vorschau (Markdown, wie die Chat-Antworten) mit Umschalter zum Bearbeiten.
export function PromptField({ id, label, value, onChange, action, rows = 8 }: PromptFieldProps) {
  const [editing, setEditing] = useState(false);

  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Label htmlFor={id} className="text-xs">
          {label}
        </Label>
        <div className="flex items-center gap-1">
          {action}
          <Button
            type="button"
            variant="outline"
            size="xs"
            onClick={() => setEditing((e) => !e)}
          >
            {editing ? <Eye className="size-3" /> : <Pencil className="size-3" />}
            {editing ? "Vorschau" : "Bearbeiten"}
          </Button>
        </div>
      </div>
      {editing ? (
        <Textarea
          id={id}
          rows={rows}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className="bg-background font-mono text-xs"
        />
      ) : (
        <div
          id={id}
          className="max-h-72 overflow-y-auto rounded-2xl border border-border-base bg-background px-4 py-3 text-sm"
        >
          {value.trim() ? (
            <Markdown content={value} />
          ) : (
            <p className="text-muted-foreground">Kein Prompt hinterlegt.</p>
          )}
        </div>
      )}
    </div>
  );
}
