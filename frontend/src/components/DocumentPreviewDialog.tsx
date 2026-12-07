import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { api, errorMessage } from "@/lib/api";

interface Pages {
  filename: string;
  count: number;
  pages: { page_no: number; width: number; height: number }[];
}

// Vorschau eines eingelesenen Dokuments als Seitenbilder. Das Original gibt es nicht mehr; die Bilder liegen
// verschlüsselt in der Datenbank und kommen nur über die API (mit Zugriffsprüfung).
export function DocumentPreviewDialog({
  groupId,
  title,
  startPage,
  onOpenChange,
}: {
  groupId: string | null;
  title?: string;
  startPage?: number | null;
  onOpenChange: (open: boolean) => void;
}) {
  const [info, setInfo] = useState<Pages | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [page, setPage] = useState(1);

  useEffect(() => {
    if (!groupId) return;
    setInfo(null);
    setError(null);
    let active = true;
    api
      .get<Pages>(`/api/documents/group/${encodeURIComponent(groupId)}/pages`)
      .then((r) => {
        if (!active) return;
        setInfo(r);
        const wanted = startPage && startPage >= 1 ? startPage : 1;
        setPage(Math.min(wanted, Math.max(1, r.count)));
      })
      .catch((e) => active && setError(errorMessage(e)));
    return () => {
      active = false;
    };
  }, [groupId, startPage]);

  const count = info?.count ?? 0;
  return (
    <Dialog open={groupId !== null} onOpenChange={onOpenChange}>
      <DialogContent className="flex max-h-[92vh] flex-col sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>Vorschau: {title ?? info?.filename}</DialogTitle>
          <DialogDescription>
            Die Seiten stammen aus dem Einlesen. Das Original wird nicht aufbewahrt.
          </DialogDescription>
        </DialogHeader>

        <div className="min-h-0 flex-1 overflow-auto rounded-lg border border-border-base bg-surface-subtle p-2">
          {error ? (
            <p className="p-2 text-sm text-muted-foreground">{error}</p>
          ) : info === null ? (
            <p className="flex items-center gap-2 p-2 text-sm text-muted-foreground">
              <Loader2 className="size-4 animate-spin" />
              Lade…
            </p>
          ) : count === 0 ? (
            <p className="p-2 text-sm text-muted-foreground">
              Für dieses Dokument gibt es keine Vorschau. Seitenbilder entstehen beim Einlesen von PDF-, Word- und ODT-Dateien und Bildern;
              früher eingelesene Dokumente brauchen ein erneutes Hochladen.
            </p>
          ) : groupId === null ? null : (
            <img
              key={page}
              src={`/api/documents/group/${encodeURIComponent(groupId)}/pages/${page}`}
              alt={`Seite ${page} von ${count}`}
              className="mx-auto h-auto max-w-full bg-white"
            />
          )}
        </div>

        {count > 1 ? (
          <div className="flex items-center justify-center gap-3 text-sm">
            <Button size="sm" variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label="Vorherige Seite">
              <ChevronLeft className="size-4" />
            </Button>
            <span className="tabular-nums">
              Seite {page} von {count}
            </span>
            <Button size="sm" variant="ghost" disabled={page >= count} onClick={() => setPage(page + 1)} aria-label="Nächste Seite">
              <ChevronRight className="size-4" />
            </Button>
          </div>
        ) : null}
      </DialogContent>
    </Dialog>
  );
}
