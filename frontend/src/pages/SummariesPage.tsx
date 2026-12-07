import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Eye, FileText, Pencil, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { SummaryDownloadMenu } from "@/components/SummaryDownloadMenu";
import { SummaryViewDialog } from "@/components/SummaryViewDialog";
import { api, errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/format";
import type { SummaryFile } from "@/lib/types";

export function SummariesPage() {
  const [summaries, setSummaries] = useState<SummaryFile[]>([]);
  const [loading, setLoading] = useState(true);
  const [deleteTarget, setDeleteTarget] = useState<SummaryFile | null>(null);
  const [viewing, setViewing] = useState<string | null>(null);

  const load = () =>
    api
      .get<SummaryFile[]>("/api/summaries")
      .then(setSummaries)
      .catch((e) => toast.error(errorMessage(e)))
      .finally(() => setLoading(false));

  useEffect(() => {
    void load();
  }, []);

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    try {
      await api.del(`/api/summaries/${encodeURIComponent(deleteTarget.filename)}`);
      toast.success("Ablage gelöscht");
      setSummaries((s) => s.filter((x) => x.filename !== deleteTarget.filename));
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setDeleteTarget(null);
    }
  };

  return (
    <div className="space-y-6 p-6">
      <div className="border-b border-border-base pb-4">
        <h1 className="mb-1 text-2xl font-semibold">Meine Ablagen</h1>
        <p className="text-muted-foreground">
          Gespeicherte Markdown-Dateien aus deinen Chats
        </p>
      </div>

      {loading ? (
        <p className="text-muted-foreground">Lade…</p>
      ) : summaries.length === 0 ? (
        <Card>
          <CardContent className="py-12 text-center">
            <FileText className="mx-auto mb-4 size-16 text-muted-foreground" />
            <h2 className="mb-2 text-lg font-semibold">Noch keine Ablagen</h2>
            <p className="text-muted-foreground">
              Eine Ablage entsteht, wenn du im Chat darum bittest, etwas abzulegen,
              z. B. eine Zusammenfassung des Gesprächs.
            </p>
          </CardContent>
        </Card>
      ) : (
        <Card>
          <CardContent className="p-0">
            {summaries.map((s) => (
              <div
                key={s.filename}
                className="flex items-center gap-3 border-b border-border-base px-4 py-2.5 transition-colors last:border-0 hover:bg-hover/40"
              >
                <FileText className="size-4 shrink-0 text-muted-foreground" />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">{s.filename}</p>
                  <p className="text-xs text-muted-foreground">
                    {s.size_human} • {formatDate(s.created_at)}
                  </p>
                </div>
                <Button
                  variant="ghost"
                  size="icon-sm"
                  title="Ansehen"
                  aria-label="Ansehen"
                  onClick={() => setViewing(s.filename)}
                >
                  <Eye className="size-4" />
                </Button>
                <Button variant="ghost" size="icon-sm" title="Bearbeiten" aria-label="Bearbeiten" asChild>
                  <Link to={`/summaries/${encodeURIComponent(s.filename)}`}>
                    <Pencil className="size-4" />
                  </Link>
                </Button>
                <SummaryDownloadMenu filename={s.filename} iconOnly />
                <Button
                  variant="ghost"
                  size="icon-sm"
                  title="Löschen"
                  aria-label="Löschen"
                  className="text-destructive hover:text-destructive"
                  onClick={() => setDeleteTarget(s)}
                >
                  <Trash2 className="size-4" />
                </Button>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      <SummaryViewDialog filename={viewing} onOpenChange={(o) => !o && setViewing(null)} />
      <ConfirmDialog
        open={deleteTarget !== null}
        onOpenChange={(o) => !o && setDeleteTarget(null)}
        title="Ablage löschen?"
        description={deleteTarget?.filename}
        confirmLabel="Löschen"
        destructive
        onConfirm={confirmDelete}
      />
    </div>
  );
}
