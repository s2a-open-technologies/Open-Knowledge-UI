import { useEffect, useState, type ReactNode } from "react";
import { Cpu, KeyRound, Layers, Plug, SlidersHorizontal, Users, Wrench, ScrollText,
} from "lucide-react";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { AdminAuthPage } from "@/pages/AdminAuthPage";
import { AdminAuditPage } from "@/pages/AdminAuditPage";

import { AdminConnectionsPage } from "@/pages/AdminConnectionsPage";
import { AdminEmbeddingPage } from "@/pages/AdminEmbeddingPage";
import { AdminModelsPage } from "@/pages/AdminModelsPage";
import { AdminRetrievalPage } from "@/pages/AdminRetrievalPage";
import { AdminToolsPage } from "@/pages/AdminToolsPage";
import { AdminUsersPage } from "@/pages/AdminUsersPage";
import { AdminNav, type AdminTab } from "@/components/AdminNav";
import { useAuth } from "@/context/AuthContext";
import { cn } from "@/lib/utils";

export type { AdminTab };

const TABS: { id: AdminTab; label: string; icon: ReactNode; page: ReactNode }[] = [
  { id: "models", label: "Modelle", icon: <Cpu className="size-4" />, page: <AdminModelsPage /> },
  { id: "embedding", label: "Einlesen & Modelle", icon: <Layers className="size-4" />, page: <AdminEmbeddingPage /> },
  { id: "retrieval", label: "Retrieval", icon: <SlidersHorizontal className="size-4" />, page: <AdminRetrievalPage /> },
  { id: "tools", label: "Tools", icon: <Wrench className="size-4" />, page: <AdminToolsPage /> },
  { id: "users", label: "Benutzer & Gruppen", icon: <Users className="size-4" />, page: <AdminUsersPage /> },
  { id: "auth", label: "Authentifizierung", icon: <KeyRound className="size-4" />, page: <AdminAuthPage /> },
  { id: "audit", label: "Protokoll", icon: <ScrollText className="size-4" />, page: <AdminAuditPage /> },
  { id: "connections", label: "Verbindungen", icon: <Plug className="size-4" />, page: <AdminConnectionsPage /> },
];

// Recht, das den Bereich oeffnet (eines davon genuegt)
const TAB_PERMISSIONS: Record<AdminTab, string[]> = {
  models: ["models.manage"],
  connections: ["models.manage"],
  embedding: ["settings.manage"],
  retrieval: ["retrieval.profiles", "settings.manage"],
  tools: ["settings.manage"],
  users: ["users.manage", "groups.manage", "roles.manage"],
  auth: ["settings.manage"],
  audit: ["audit.view"],
};

// Gruppen der Navigation; zwischen ihnen stehen Trenner.
const GROUPS: { label: string; ids: AdminTab[] }[] = [
  { label: "Modelle & Wissen", ids: ["models", "connections", "embedding", "retrieval"] },
  { label: "Werkzeuge", ids: ["tools"] },
  { label: "Zugang", ids: ["users", "auth"] },
  { label: "Betrieb", ids: ["audit"] },
];

interface AdminDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  tab: AdminTab;
  onTabChange: (tab: AdminTab) => void;
}

/** Alle Admin-Bereiche in einem Dialog statt in der Seitenleiste. */
export function AdminDialog({ open, onOpenChange, tab: wantedTab, onTabChange }: AdminDialogProps) {
  const { can } = useAuth();
  const allowed = (id: AdminTab) => TAB_PERMISSIONS[id].some(can);
  // Ist der gewünschte Bereich nicht erlaubt, öffnet der erste erlaubte
  const tab = allowed(wantedTab) ? wantedTab : (GROUPS.flatMap((g) => g.ids).find(allowed) ?? wantedTab);
  // Besuchte Reiter bleiben gemountet (nur ausgeblendet), damit Eingaben beim Wechseln nicht verloren gehen.
  const [visited, setVisited] = useState<AdminTab[]>([tab]);
  useEffect(() => {
    setVisited((v) => (v.includes(tab) ? v : [...v, tab]));
  }, [tab]);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="flex h-[88vh] max-w-[calc(100%-2rem)] flex-col gap-0 overflow-hidden p-0 sm:max-w-6xl">
        <DialogTitle className="sr-only">Administration</DialogTitle>
        <DialogDescription className="sr-only">
          Modelle, Einlesen, Retrieval, Tools, Benutzer und Verbindungen verwalten
        </DialogDescription>
        <div className="flex min-h-0 flex-1 flex-col md:flex-row">
          <nav className="flex shrink-0 gap-2 overflow-x-auto border-b border-border-base bg-surface p-2 md:w-60 md:flex-col md:gap-0 md:overflow-y-auto md:border-r md:border-b-0 md:p-0">
            <div className="hidden border-b border-border-base px-5 pb-4 pt-5 leading-tight md:block">
              <p className="text-sm text-muted-foreground">Open Knowledge UI</p>
              <p className="text-xl font-semibold">Administration</p>
            </div>
            {GROUPS.map((g) => ({ ...g, ids: g.ids.filter(allowed) }))
              .filter((g) => g.ids.length > 0)
              .map((g) => (
              <div
                key={g.label}
                className="flex shrink-0 gap-1 md:flex-col md:gap-0.5 md:border-b md:border-border-base md:px-3 md:py-3 md:last:border-b-0"
              >
                <p className="hidden px-3 pb-1 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground md:block">
                  {g.label}
                </p>
                {g.ids.map((id) => {
                  const t = TABS.find((x) => x.id === id)!;
                  return (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => onTabChange(t.id)}
                      className={cn(
                        "flex shrink-0 items-center gap-2.5 rounded-lg px-3 py-2 text-left text-sm transition-colors",
                        tab === t.id
                          ? "bg-surface-muted font-medium text-white"
                          : "text-foreground hover:bg-hover",
                      )}
                    >
                      {t.icon}
                      {t.label}
                    </button>
                  );
                })}
              </div>
            ))}
          </nav>
          <AdminNav.Provider value={onTabChange}>
            <div className="min-h-0 min-w-0 flex-1">
              {TABS.filter((t) => allowed(t.id) && (visited.includes(t.id) || t.id === tab)).map((t) => (
                <div key={t.id} className={cn("h-full", t.id !== tab && "hidden")}>
                  {t.page}
                </div>
              ))}
            </div>
          </AdminNav.Provider>
        </div>
      </DialogContent>
    </Dialog>
  );
}
