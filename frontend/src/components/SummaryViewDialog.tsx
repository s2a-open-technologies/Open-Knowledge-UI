import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Markdown } from "@/components/Markdown";
import { api, errorMessage } from "@/lib/api";
import type { SummaryContent } from "@/lib/types";

/** Zeigt eine Ablage formatiert an (nur lesen; Bearbeiten ist eine eigene Seite). */
export function SummaryViewDialog({
  filename,
  onOpenChange,
}: {
  filename: string | null;
  onOpenChange: (open: boolean) => void;
}) {
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!filename) return;
    setText(null);
    setError(null);
    let active = true;
    api
      .get<SummaryContent>(`/api/summaries/${encodeURIComponent(filename)}`)
      .then((r) => active && setText(r.content))
      .catch((e) => active && setError(errorMessage(e)));
    return () => {
      active = false;
    };
  }, [filename]);

  return (
    <Dialog open={filename !== null} onOpenChange={onOpenChange}>
      <DialogContent className="flex max-h-[90vh] flex-col sm:max-w-4xl">
        <DialogHeader>
          <DialogTitle>{filename}</DialogTitle>
          <DialogDescription>Ansicht der Ablage. Zum Ändern „Bearbeiten“ wählen.</DialogDescription>
        </DialogHeader>
        <div className="min-h-0 flex-1 overflow-auto rounded-lg border border-border-base bg-surface-subtle p-4">
          {error ? (
            <p className="text-sm text-muted-foreground">{error}</p>
          ) : text === null ? (
            <p className="flex items-center gap-2 text-sm text-muted-foreground">
              <Loader2 className="size-4 animate-spin" />
              Lade…
            </p>
          ) : (
            <Markdown content={text} />
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
