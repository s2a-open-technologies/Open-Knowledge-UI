import { useState } from "react";
import { BookText, Pencil, Plus, Share2, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { AccessDialog } from "@/components/AccessDialog";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { PromptDialog, type PromptValues } from "@/components/PromptDialog";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { api, errorMessage } from "@/lib/api";
import type { PromptItem } from "@/lib/prompts";
import { usePrompts } from "@/lib/usePrompts";
import type { AccessInfo } from "@/lib/types";

export function PromptsPage() {
  const { enabled, can_create, can_share, prompts, loading, refetch } = usePrompts();
  const [editing, setEditing] = useState<PromptItem | "new" | null>(null);
  const [deleting, setDeleting] = useState<PromptItem | null>(null);
  const [sharing, setSharing] = useState<PromptItem | null>(null);

  const save = async (values: PromptValues) => {
    try {
      if (editing && editing !== "new") await api.put(`/api/prompts/${editing.id}`, values);
      else await api.post("/api/prompts", values);
      await refetch();
    } catch (e) {
      toast.error(errorMessage(e));
      throw e;
    }
  };

  const remove = async (p: PromptItem) => {
    try {
      await api.del(`/api/prompts/${p.id}`);
      await refetch();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  if (!loading && !enabled) {
    return (
      <div className="p-6 text-sm text-muted-foreground">
        Prompts sind von der Administration abgeschaltet.
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto">
      <div className="w-full space-y-6 p-6">
        <div className="flex flex-col items-start justify-between gap-4 border-b border-border-base pb-4 sm:flex-row sm:items-center">
          <div>
            <h1 className="text-2xl font-semibold">Prompts</h1>
            <p className="text-sm text-muted-foreground">
              Gespeicherte Texte für den Chat. Tippe im Eingabefeld <code>/</code> und den Namen, um einen einzufügen.
            </p>
          </div>
          {can_create ? (
            <Button onClick={() => setEditing("new")}>
              <Plus className="size-4" />
              Neuer Prompt
            </Button>
          ) : null}
        </div>

        {loading ? (
          <p className="text-muted-foreground">Lade…</p>
        ) : prompts.length === 0 ? (
          <p className="text-sm text-muted-foreground">Noch keine Prompts.</p>
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
            {prompts.map((p) => (
              <Card key={p.id} className="h-full p-4">
                <CardContent className="flex h-full flex-col gap-3 p-0">
                  <div className="flex items-start gap-3">
                    <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-primary">
                      <BookText className="size-5 text-primary-foreground" />
                    </div>
                    <div className="min-w-0 flex-1">
                      <h2 className="truncate font-semibold">/{p.name}</h2>
                      <span className="text-xs text-muted-foreground">
                        {p.mine ? (p.is_public ? "öffentlich" : "privat") : `von ${p.owner ?? "?"}`}
                      </span>
                    </div>
                  </div>
                  <p className="line-clamp-2 text-sm text-muted-foreground">{p.description || "Keine Beschreibung"}</p>
                  <p className="line-clamp-4 flex-1 whitespace-pre-wrap rounded-lg bg-surface-subtle p-2 text-xs">{p.body}</p>
                  {p.mine ? (
                    <div className="flex gap-1">
                      <Button variant="ghost" size="sm" onClick={() => setEditing(p)}>
                        <Pencil className="size-4" />
                        Bearbeiten
                      </Button>
                      {can_share ? (
                        <Button variant="ghost" size="sm" onClick={() => setSharing(p)}>
                          <Share2 className="size-4" />
                          Freigeben
                        </Button>
                      ) : null}
                      <Button variant="ghost" size="sm" className="ml-auto text-destructive" onClick={() => setDeleting(p)}>
                        <Trash2 className="size-4" />
                        Löschen
                      </Button>
                    </div>
                  ) : null}
                </CardContent>
              </Card>
            ))}
          </div>
        )}
      </div>

      <PromptDialog
        open={editing !== null}
        onOpenChange={(o) => !o && setEditing(null)}
        title={editing === "new" ? "Neuer Prompt" : "Prompt bearbeiten"}
        initial={editing && editing !== "new" ? editing : undefined}
        onSubmit={save}
      />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(o) => !o && setDeleting(null)}
        title="Prompt löschen?"
        description={deleting ? `„/${deleting.name}“ wird gelöscht, auch für alle, denen er freigegeben ist.` : undefined}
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
        load={() => api.get<AccessInfo>(`/api/prompts/${sharing?.id}/access`)}
        save={async (info) => {
          const saved = await api.put<AccessInfo>(`/api/prompts/${sharing?.id}/access`, info);
          await refetch();
          return saved;
        }}
      />
    </div>
  );
}
