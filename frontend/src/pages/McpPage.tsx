import { useState } from "react";
import { KeyRound, Pencil, Plug, Plus, Share2, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { AccessDialog } from "@/components/AccessDialog";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { McpDialog } from "@/components/McpDialog";
import { McpTokenDialog } from "@/components/McpTokenDialog";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { api, errorMessage } from "@/lib/api";
import { MCP_AUTH_LABELS, type McpItem } from "@/lib/mcp";
import type { AccessInfo } from "@/lib/types";
import { useMcp } from "@/lib/useMcp";

export function McpPage() {
  const { enabled, can_create, can_share, servers, loading, refetch } = useMcp();
  const [editing, setEditing] = useState<McpItem | "new" | null>(null);
  const [deleting, setDeleting] = useState<McpItem | null>(null);
  const [sharing, setSharing] = useState<McpItem | null>(null);
  const [tokenFor, setTokenFor] = useState<McpItem | null>(null);

  const remove = async (s: McpItem) => {
    try {
      await api.del(`/api/mcp/${s.id}`);
      await refetch();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  if (!loading && !enabled) {
    return <div className="p-6 text-sm text-muted-foreground">MCP ist von der Administration abgeschaltet.</div>;
  }

  return (
    <div className="h-full overflow-y-auto">
      <div className="w-full space-y-6 p-6">
        <div className="flex flex-col items-start justify-between gap-4 border-b border-border-base pb-4 sm:flex-row sm:items-center">
          <div>
            <h1 className="text-2xl font-semibold">MCP-Server</h1>
            <p className="text-sm text-muted-foreground">
              Externe Werkzeuge für das Modell. Wähle im Chat die Server, die für eine Frage gelten sollen. Eigene Server kannst du an Nutzer und
              Gruppen freigeben.
            </p>
          </div>
          {can_create ? (
            <Button onClick={() => setEditing("new")}>
              <Plus className="size-4" />
              Neuer Server
            </Button>
          ) : null}
        </div>

        {loading ? (
          <p className="text-muted-foreground">Lade…</p>
        ) : servers.length === 0 ? (
          <p className="text-sm text-muted-foreground">Noch keine MCP-Server.</p>
        ) : (
          <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,14rem),1fr))] gap-3">
            {servers.map((s) => (
              <Card key={s.id} className="h-full p-3">
                <CardContent className="flex h-full flex-col gap-2 p-0">
                  <div className="flex items-center gap-2">
                    <div className="flex size-8 shrink-0 items-center justify-center rounded-md bg-primary">
                      <Plug className="size-4 text-primary-foreground" />
                    </div>
                    <div className="min-w-0 flex-1">
                      <h2 className="truncate text-sm font-semibold leading-tight">{s.name}</h2>
                      <span className="block truncate text-xs text-muted-foreground">
                        {s.mine ? (s.is_public ? "öffentlich" : "privat") : `von ${s.owner ?? "?"}`} · {MCP_AUTH_LABELS[s.auth_mode]}
                      </span>
                    </div>
                  </div>
                  <p className="line-clamp-2 flex-1 text-xs text-muted-foreground">{s.description || "Keine Beschreibung"}</p>
                  {s.auth_mode === "per_user" && !s.has_my_token ? (
                    <button type="button" onClick={() => setTokenFor(s)} className="text-left text-xs text-amber-600 underline dark:text-amber-400">
                      {s.auth_scheme === "basic" ? "Anmeldung" : "Token"} fehlt: jetzt eintragen
                    </button>
                  ) : null}
                  {s.mine && s.last_error ? <p className="text-xs text-destructive">Letzter Test: {s.last_error}</p> : null}
                  <div className="-mb-1 flex items-center gap-0.5">
                    {s.auth_mode === "per_user" ? (
                      <Button
                        variant="ghost"
                        size="icon-sm"
                        title={s.auth_scheme === "basic" ? "Meine Anmeldung" : "Mein Token"}
                        aria-label={s.auth_scheme === "basic" ? "Meine Anmeldung" : "Mein Token"}
                        onClick={() => setTokenFor(s)}
                      >
                        <KeyRound className="size-4" />
                      </Button>
                    ) : null}
                    {s.mine ? (
                      <>
                        <Button variant="ghost" size="icon-sm" title="Bearbeiten" aria-label="Bearbeiten" onClick={() => setEditing(s)}>
                          <Pencil className="size-4" />
                        </Button>
                        {can_share ? (
                          <Button variant="ghost" size="icon-sm" title="Freigeben" aria-label="Freigeben" onClick={() => setSharing(s)}>
                            <Share2 className="size-4" />
                          </Button>
                        ) : null}
                        <Button variant="ghost" size="icon-sm" title="Löschen" aria-label="Löschen" className="ml-auto text-destructive" onClick={() => setDeleting(s)}>
                          <Trash2 className="size-4" />
                        </Button>
                      </>
                    ) : null}
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        )}
      </div>

      <McpDialog
        open={editing !== null}
        onOpenChange={(o) => !o && setEditing(null)}
        server={editing && editing !== "new" ? editing : null}
        onChanged={() => void refetch()}
      />
      <McpTokenDialog
        open={tokenFor !== null}
        onOpenChange={(o) => !o && setTokenFor(null)}
        server={tokenFor}
        onChanged={() => void refetch()}
      />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(o) => !o && setDeleting(null)}
        title="MCP-Server löschen?"
        description={deleting ? `„${deleting.name}“ wird samt aller Tokens gelöscht, auch für alle, denen er freigegeben ist.` : undefined}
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
        description={sharing ? `Wer darf „${sharing.name}“ nutzen?` : undefined}
        publicLabel="Für alle angemeldeten Nutzer sichtbar"
        readLabel="Nutzen"
        allowWrite={false}
        load={() => api.get<AccessInfo>(`/api/mcp/${sharing?.id}/access`)}
        save={async (info) => {
          const saved = await api.put<AccessInfo>(`/api/mcp/${sharing?.id}/access`, info);
          await refetch();
          return saved;
        }}
      />
    </div>
  );
}
