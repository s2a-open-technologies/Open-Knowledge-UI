import { useState, type ReactNode } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import {
  Archive,
  ArchiveRestore,
  ChevronDown,
  ChevronRight,
  ChevronUp,
  FolderOpen,
  Image as ImageIcon,
  KeyRound,
  Library,
  LogOut,
  Menu,
  Monitor,
  Moon,
  MessageSquare,
  Plug,
  BookText,
  Sparkles,
  NotebookText,
  Plus,
  ShieldCheck,
  Sun,
  Trash2,
} from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { AccountDialog } from "@/components/AccountDialog";
import { ChatBackgroundDialog } from "@/components/ChatBackgroundDialog";
import { AdminDialog, type AdminTab } from "@/components/AdminDialog";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useTheme } from "@/context/ThemeContext";
import { cn } from "@/lib/utils";
import { errorMessage } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { useIngestion } from "@/context/IngestionContext";
import { useSessions } from "@/context/SessionsContext";
import { roleLabel } from "@/lib/roles";
import { useVersion } from "@/lib/useVersion";
import { usePrompts } from "@/lib/usePrompts";
import { useMcp } from "@/lib/useMcp";
import { useSkills } from "@/lib/useSkills";
import type { ChatSession } from "@/lib/types";

function IngestionBadge() {
  const { isIngesting } = useIngestion();
  if (!isIngesting) return null;
  return (
    <div className="flex items-center gap-1.5 rounded-lg bg-amber-500/80 px-3 py-1.5 text-xs font-medium text-white">
      <span className="size-3.5 animate-spin rounded-full border-2 border-white/40 border-t-white" />
      Dokumentenverarbeitung läuft
    </div>
  );
}

const itemClass = (active: boolean) =>
  cn(
    "flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm transition-colors",
    active
      ? "bg-neutral font-medium text-foreground"
      : "text-foreground hover:bg-hover",
  );

// Der Server liefert UTC ohne Zeitzone; fuer "Heute"/"Gestern" in Ortszeit lesen.
function sessionDay(iso: string | null): number {
  if (!iso) return 0;
  const d = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`);
  return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
}

function groupSessions(list: ChatSession[]): { label: string; items: ChatSession[] }[] {
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const day = 24 * 3600 * 1000;
  const groups: { label: string; items: ChatSession[] }[] = [
    { label: "Heute", items: [] },
    { label: "Gestern", items: [] },
    { label: "Älter", items: [] },
  ];
  for (const s of list) {
    const t = sessionDay(s.updated_at);
    groups[t >= today ? 0 : t >= today - day ? 1 : 2].items.push(s);
  }
  return groups.filter((g) => g.items.length > 0);
}

function SidebarContent({ onNavigate }: { onNavigate?: () => void }) {
  const { logout, user, can } = useAuth();
  const prompts = usePrompts();
  const skills = useSkills();
  const mcp = useMcp();
  const { pref, setPref } = useTheme();
  const { sessions, archived, remove, setArchived } = useSessions();
  const [archiveOpen, setArchiveOpen] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();
  const [deleteTarget, setDeleteTarget] = useState<ChatSession | null>(null);
  const [accountOpen, setAccountOpen] = useState(false);
  const [backgroundOpen, setBackgroundOpen] = useState(false);
  const [adminOpen, setAdminOpen] = useState(false);
  const [adminTab, setAdminTab] = useState<AdminTab>("models");
  const version = useVersion();

  const groups = groupSessions(sessions);

  const toggleArchive = async (s: ChatSession, value: boolean) => {
    try {
      await setArchived(s.id, value);
      if (value && location.pathname === `/c/${s.id}`) navigate("/");
      toast.success(value ? "Chat archiviert" : "Chat wiederhergestellt");
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    try {
      await remove(deleteTarget.id);
      if (location.pathname === `/c/${deleteTarget.id}`) navigate("/");
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setDeleteTarget(null);
    }
  };

  const chatRow = (s: ChatSession, inArchive: boolean) => (
    <NavLink
      key={s.id}
      to={`/c/${s.id}`}
      onClick={onNavigate}
      className={({ isActive }) =>
        cn(
          "group flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm transition-colors",
          isActive
            ? "bg-side-tint font-semibold text-foreground"
            : "text-foreground hover:bg-side-field",
          inArchive && !location.pathname.endsWith(s.id) && "text-muted-foreground",
        )
      }
    >
      <MessageSquare className="size-4 shrink-0" />
      <span className="min-w-0 flex-1 truncate">{s.title || "Neuer Chat"}</span>
      <span className="flex shrink-0 items-center gap-1.5 opacity-0 transition-opacity group-hover:opacity-100">
        <button
          type="button"
          className="hover:text-foreground"
          onClick={(e) => {
            e.preventDefault();
            e.stopPropagation();
            void toggleArchive(s, !inArchive);
          }}
          aria-label={inArchive ? "Chat wiederherstellen" : "Chat archivieren"}
          title={inArchive ? "Wiederherstellen" : "Archivieren"}
        >
          {inArchive ? <ArchiveRestore className="size-3.5" /> : <Archive className="size-3.5" />}
        </button>
        <button
          type="button"
          className="hover:text-destructive"
          onClick={(e) => {
            e.preventDefault();
            e.stopPropagation();
            setDeleteTarget(s);
          }}
          aria-label="Chat löschen"
        >
          <Trash2 className="size-3.5" />
        </button>
      </span>
    </NavLink>
  );

  return (
    <div className="flex h-full flex-col">
      <div className="border-b border-border-base px-5 pb-4 pt-5 leading-tight">
        <p className="text-sm text-muted-foreground">Open</p>
        <p className="text-xl font-semibold">
          <span className="text-brand">Knowledge</span> UI
        </p>
      </div>

      <div className="px-3 py-3">
        <NavLink
          to="/"
          end
          onClick={onNavigate}
          className="flex w-full items-center gap-2 rounded-xl bg-brand px-3.5 py-2.5 text-sm font-semibold text-brand-text shadow-sm transition-opacity hover:opacity-90"
        >
          <Plus className="size-4" />
          Neuer Chat
        </NavLink>
      </div>

      <div className="space-y-0.5 border-y border-border-base px-3 py-3">
        <NavLink
          to="/uploads"
          onClick={onNavigate}
          className={({ isActive }) =>
            cn(itemClass(isActive), isActive && "bg-side-tint")
          }
        >
          <FolderOpen className="size-4" />
          Meine Uploads
        </NavLink>
        <NavLink
          to="/knowledge"
          onClick={onNavigate}
          className={({ isActive }) =>
            cn(itemClass(isActive), isActive && "bg-side-tint")
          }
        >
          <NotebookText className="size-4" />
          Knowledge
        </NavLink>
        {prompts.enabled ? (
          <NavLink
            to="/prompts"
            onClick={onNavigate}
            className={({ isActive }) =>
              cn(itemClass(isActive), isActive && "bg-side-tint")
            }
          >
            <BookText className="size-4" />
            Prompts
          </NavLink>
        ) : null}
        {skills.enabled ? (
          <NavLink
            to="/skills"
            onClick={onNavigate}
            className={({ isActive }) =>
              cn(itemClass(isActive), isActive && "bg-side-tint")
            }
          >
            <Sparkles className="size-4" />
            Skills
          </NavLink>
        ) : null}
        {mcp.enabled ? (
          <NavLink
            to="/mcp"
            onClick={onNavigate}
            className={({ isActive }) =>
              cn(itemClass(isActive), isActive && "bg-side-tint")
            }
          >
            <Plug className="size-4" />
            MCP-Server
          </NavLink>
        ) : null}
      </div>

      <p className="px-5 pb-1.5 pt-4 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
        Deine Chats
      </p>
      <nav className="min-h-0 flex-1 overflow-y-auto px-3 pb-3">
        {sessions.length === 0 && archived.length === 0 ? (
          <p className="px-3 py-4 text-sm text-muted-foreground">Noch keine Chats</p>
        ) : null}
        {groups.map((g) => (
          <div key={g.label} className="space-y-0.5 pb-2">
            <p className="px-3 pb-0.5 pt-1 text-xs text-muted-foreground">{g.label}</p>
            {g.items.map((s) => chatRow(s, false))}
          </div>
        ))}
        {archived.length > 0 ? (
          <div className="pt-1">
            <button
              type="button"
              onClick={() => setArchiveOpen((o) => !o)}
              className="flex w-full items-center gap-1.5 px-3 py-1 text-xs text-muted-foreground hover:text-foreground"
              aria-expanded={archiveOpen}
            >
              {archiveOpen ? (
                <ChevronDown className="size-3.5" />
              ) : (
                <ChevronRight className="size-3.5" />
              )}
              Archiv ({archived.length})
            </button>
            {archiveOpen ? (
              <div className="space-y-0.5">{archived.map((s) => chatRow(s, true))}</div>
            ) : null}
          </div>
        ) : null}
      </nav>

      <div className="space-y-1 border-t border-border-base p-2">
        <IngestionBadge />
        {user ? (
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button
                type="button"
                className="flex w-full items-center gap-2.5 rounded-xl px-2 py-2 text-left hover:bg-side-field"
                aria-label="Menü für Konto und Einstellungen"
              >
                <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-brand text-sm font-semibold text-brand-text">
                  {(user.display_name || "?").slice(0, 1).toUpperCase()}
                </span>
                <span className="min-w-0 flex-1 leading-tight">
                  <span className="block truncate text-sm font-semibold">{user.display_name}</span>
                  <span className="block truncate text-xs text-muted-foreground">
                    {roleLabel(user.role)}
                    {version ? ` · v${version}` : ""}
                  </span>
                </span>
                <ChevronUp className="size-4 shrink-0 text-muted-foreground" />
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent side="top" align="start" className="w-60">
              <DropdownMenuItem
                onSelect={() => {
                  navigate("/summaries");
                  onNavigate?.();
                }}
              >
                <Library className="size-4" />
                Meine Ablagen
              </DropdownMenuItem>
              {can("admin.panel") ? (
                <DropdownMenuItem onSelect={() => setAdminOpen(true)}>
                  <ShieldCheck className="size-4" />
                  Administration
                </DropdownMenuItem>
              ) : null}
              <DropdownMenuItem onSelect={() => setAccountOpen(true)}>
                <KeyRound className="size-4" />
                Passwort ändern
              </DropdownMenuItem>
              <DropdownMenuItem onSelect={() => setBackgroundOpen(true)}>
                <ImageIcon className="size-4" />
                Chat-Hintergrund
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuLabel className="text-xs font-normal text-muted-foreground">
                Darstellung
              </DropdownMenuLabel>
              <div role="radiogroup" aria-label="Darstellung" className="grid grid-cols-3 gap-1 px-1 pb-1">
                {(
                  [
                    ["light", "Hell", Sun],
                    ["dark", "Dunkel", Moon],
                    ["system", "System", Monitor],
                  ] as const
                ).map(([value, label, Icon]) => (
                  <button
                    key={value}
                    type="button"
                    role="radio"
                    aria-checked={pref === value}
                    onClick={() => setPref(value)}
                    className={cn(
                      "flex items-center justify-center gap-1 rounded-md px-1.5 py-1 text-[11px] transition-colors",
                      pref === value
                        ? "bg-brand font-medium text-brand-text"
                        : "text-foreground hover:bg-side-field",
                    )}
                  >
                    <Icon className="size-3.5" />
                    {label}
                  </button>
                ))}
              </div>
              <DropdownMenuSeparator />
              <DropdownMenuItem onSelect={logout}>
                <LogOut className="size-4" />
                Abmelden
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        ) : null}
      </div>

      <AccountDialog open={accountOpen} onOpenChange={setAccountOpen} />
      <ChatBackgroundDialog open={backgroundOpen} onOpenChange={setBackgroundOpen} />
      {can("admin.panel") ? (
        <AdminDialog
          open={adminOpen}
          onOpenChange={setAdminOpen}
          tab={adminTab}
          onTabChange={setAdminTab}
        />
      ) : null}
      <ConfirmDialog
        open={deleteTarget !== null}
        onOpenChange={(o) => !o && setDeleteTarget(null)}
        title="Chat löschen?"
        description={deleteTarget?.title ?? undefined}
        confirmLabel="Löschen"
        destructive
        onConfirm={confirmDelete}
      />
    </div>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false);

  return (
    <>
      <div className="flex h-screen">
        <aside className="hidden w-64 shrink-0 border-r border-border-base bg-surface lg:block">
          <SidebarContent />
        </aside>

        {mobileOpen ? (
          <div className="fixed inset-0 z-50 lg:hidden">
            <div
              className="absolute inset-0 bg-black/50"
              onClick={() => setMobileOpen(false)}
            />
            <aside className="absolute inset-y-0 left-0 w-64 bg-surface shadow-material-3">
              <SidebarContent onNavigate={() => setMobileOpen(false)} />
            </aside>
          </div>
        ) : null}

        <div className="flex min-w-0 flex-1 flex-col">
          <header className="flex items-center gap-3 border-b border-border-base bg-surface px-4 py-3 lg:hidden">
            <Button
              variant="ghost"
              size="icon"
              onClick={() => setMobileOpen(true)}
              aria-label="Menü öffnen"
            >
              <Menu className="size-5" />
            </Button>
            <span className="font-semibold">Open Knowledge UI</span>
            <div className="ml-auto flex items-center gap-2">
              <IngestionBadge />
            </div>
          </header>
          <main className="min-h-0 flex-1 overflow-hidden">{children}</main>
        </div>
      </div>
    </>
  );
}

export { IngestionBadge };
