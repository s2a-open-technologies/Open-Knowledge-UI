import {
  AlertCircle,
  BarChart3,
  ChevronRight,
  Check,
  Copy,
  Database,
  FileSearch,
  FileText,
  Globe,
  List,
  Loader2,
  RotateCcw,
  Search,
  Sparkles,
  Table,
  Terminal,
  Plug,
  Wrench,
} from "lucide-react";
import { useCallback, useEffect, useId, useState, type ReactNode } from "react";
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible";
import { DocumentPreviewDialog } from "@/components/DocumentPreviewDialog";
import { Markdown } from "@/components/Markdown";
import { PlotlyFigure, type FigureSpec } from "@/components/chat/PlotlyFigure";
import { toast } from "sonner";
import { cn, copyText } from "@/lib/utils";
import type { TimelineItem } from "@/lib/chatStream";

export interface ToolCall {
  name: string;
  status: "running" | "done";
}

const TOOL_META: Record<string, { label: string; icon: ReactNode }> = {
  web_search_tool: { label: "Internet-Suche", icon: <Globe className="size-4" /> },
  document_search_tool: {
    label: "Dokumentensuche",
    icon: <Search className="size-4" />,
  },
  list_files: { label: "Dateiauflistung", icon: <FileText className="size-4" /> },
  preview_data: { label: "Datenvorschau", icon: <FileSearch className="size-4" /> },
  run_pandas: { label: "Datenanalyse", icon: <BarChart3 className="size-4" /> },
  sql_schema: { label: "Datenbank-Schema", icon: <Database className="size-4" /> },
  sql_query: { label: "Datenbankabfrage", icon: <Database className="size-4" /> },
  sql_find_values: { label: "Wertesuche", icon: <Search className="size-4" /> },
  sql_chart: { label: "Datenbank-Diagramm", icon: <BarChart3 className="size-4" /> },
  research_create: { label: "Recherche anlegen", icon: <Database className="size-4" /> },
  research_add: { label: "Seite übernehmen", icon: <Globe className="size-4" /> },
  skill_read_file: { label: "Skill-Datei lesen", icon: <FileText className="size-4" /> },
  skill_run: { label: "Skill-Skript", icon: <Terminal className="size-4" /> },
  skill_create: { label: "Skill anlegen", icon: <Sparkles className="size-4" /> },
  skill_add_file: { label: "Skill-Datei anlegen", icon: <FileText className="size-4" /> },
  list_summaries: { label: "Ablagen auflisten", icon: <List className="size-4" /> },
  read_summary: { label: "Ablage lesen", icon: <Table className="size-4" /> },
  write_summary: { label: "Ablage speichern", icon: <FileText className="size-4" /> },
  edit_summary: { label: "Ablage bearbeiten", icon: <FileText className="size-4" /> },
};

function toolMeta(name: string) {
  // MCP-Werkzeuge heißen "<server>__<werkzeug>"
  const [server, tool] = name.split("__", 2);
  if (!TOOL_META[name] && tool) return { label: `MCP ${server}: ${tool}`, icon: <Plug className="size-4" /> };
  return TOOL_META[name] ?? { label: name, icon: <Wrench className="size-4" /> };
}

export interface ToolResult {
  name: string;
  output: string;
  input?: string;
}

interface MessageProps {
  role: "user" | "assistant";
  content: string;
  // Live: chronologische Denk-/Tool-Reihenfolge. Historie: aus ``content`` geparst.
  timeline?: TimelineItem[];
  toolResults?: ToolResult[];
  figures?: FigureSpec[];
  sources?: SourceInfo[];
  streaming?: boolean;
  dimmed?: boolean;
  attachments?: string[];
  waiting?: string;
  failed?: string;
  onRetry?: () => void;
  // „Als Diagramm darstellen“: nur an der letzten Antwort gesetzt
  onChart?: () => void;
}

export interface SourceInfo {
  n?: number;
  filename: string;
  knowledge?: string;
  score: number | null;
  section: string | number | null;
  page?: string | null;
  // fuer die Seitenvorschau (nur bei Dokumenten mit Seitenbildern)
  file_group_id?: string | null;
  page_start?: number | null;
  headers?: Record<string, string> | null;
  snippet?: string;
  // Webseite aus DeepResearch: Herkunft
  url?: string;
  web_title?: string | null;
  domain?: string | null;
  fetched_at?: string | null;
}

/** Nur http(s)-Adressen werden zu Links (nie javascript: o. Ä., auch wenn ein Wert so gespeichert wäre). */
export function safeHttpUrl(url: string | undefined | null): string | null {
  if (!url) return null;
  try {
    const u = new URL(url);
    return u.protocol === "http:" || u.protocol === "https:" ? u.href : null;
  } catch {
    return null;
  }
}

// Historie speichert die Werkzeug-Aufrufe (maskiert) als <tools>[json]</tools> vor den Quellen.
// Exportiert für die Unit-Tests (pinnen des Verhaltsens bei kaputtem JSON).
export function splitTools(content: string): { body: string; tools: ToolResult[] } {
  // Ab dem LETZTEN <tools> matchen: ein "<tools>" im Fliesstext beschneidet den Text nicht mehr.
  const start = content.lastIndexOf("<tools>");
  if (start === -1) return { body: content, tools: [] };
  const match = content.slice(start).match(/^<tools>([\s\S]*?)<\/tools>\s*$/);
  if (!match) return { body: content, tools: [] };
  try {
    return { body: content.slice(0, start).replace(/\n*$/, ""), tools: JSON.parse(match[1]) };
  } catch {
    return { body: content.slice(0, start).replace(/\n*$/, ""), tools: [] };
  }
}

// Auswertungswerkzeuge, deren Ergebnis sich als Diagramm zeigen lässt
const CHART_TOOLS = ["run_pandas", "sql_query"];

/** „Als Diagramm darstellen“ nur, wenn ausgewertet wurde und noch kein Diagramm da ist. */
export function canChart(tools: { name: string }[], figureCount: number): boolean {
  return figureCount === 0 && tools.some((t) => CHART_TOOLS.includes(t.name));
}

// Historie speichert Diagramme (Plotly-JSON) als <figures>[json]</figures> ganz am Ende.
export function splitFigures(content: string): { body: string; figures: FigureSpec[] } {
  const start = content.lastIndexOf("<figures>");
  if (start === -1) return { body: content, figures: [] };
  const match = content.slice(start).match(/^<figures>([\s\S]*?)<\/figures>\s*$/);
  if (!match) return { body: content, figures: [] };
  const body = content.slice(0, start).replace(/\n*$/, "");
  try {
    return { body, figures: JSON.parse(match[1]) };
  } catch {
    return { body, figures: [] };
  }
}

// Historie speichert die Quellen als <sources>[json]</sources> am Ende der Antwort.
// Exportiert für die Unit-Tests.
export function splitSources(content: string): { body: string; sources: SourceInfo[] } {
  const start = content.lastIndexOf("<sources>");
  if (start === -1) return { body: content, sources: [] };
  const match = content.slice(start).match(/^<sources>([\s\S]*?)<\/sources>\s*$/);
  if (!match) return { body: content, sources: [] };
  try {
    return { body: content.slice(0, start).replace(/\n*$/, ""), sources: JSON.parse(match[1]) };
  } catch {
    return { body: content.slice(0, start).replace(/\n*$/, ""), sources: [] };
  }
}

function SourcesBlock({
  sources,
  idPrefix,
  open,
  onOpenChange,
  active,
}: {
  sources: SourceInfo[];
  // macht die Anker eindeutig: jede Antwort hat eigene Quellen, die Nummern beginnen überall bei 1
  idPrefix: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  active: number | null;
}) {
  const [preview, setPreview] = useState<SourceInfo | null>(null);
  return (
    <Collapsible open={open} onOpenChange={onOpenChange} className="mt-3 rounded-lg border border-border-base bg-surface">
      <CollapsibleTrigger className="flex w-full items-center gap-2 px-3 py-2 text-xs font-medium text-muted-foreground">
        <ChevronRight className="size-3.5 transition-transform data-[state=open]:rotate-90" />
        Quellen ({sources.length})
      </CollapsibleTrigger>
      <CollapsibleContent>
        <ol className="space-y-1.5 px-3 pb-3 text-xs">
          {sources.map((src, i) => {
            const manyKnowledge = new Set(sources.map((x) => x.knowledge).filter(Boolean)).size > 1;
            const path = src.headers ? Object.values(src.headers).join(" › ") : "";
            return (
              <li
                key={i}
                id={`${idPrefix}-source-${src.n ?? i + 1}`}
                className={cn(
                  "flex items-start gap-2 rounded px-1 py-0.5 transition-colors",
                  active === (src.n ?? i + 1) && "bg-primary/10 ring-1 ring-primary/40",
                )}
              >
                <span className="text-muted-foreground">[{src.n ?? i + 1}]</span>
                <div className="min-w-0 flex-1">
                  {safeHttpUrl(src.url) ? (
                    <a
                      href={safeHttpUrl(src.url)!}
                      target="_blank"
                      rel="noopener noreferrer nofollow"
                      className="font-medium text-primary underline-offset-2 hover:underline"
                      title={src.url}
                    >
                      {src.web_title || src.filename}
                    </a>
                  ) : (
                    <span className="font-medium">{src.filename}</span>
                  )}
                  {safeHttpUrl(src.url) ? (
                    <span className="text-muted-foreground">
                      {" · "}
                      {src.domain}
                      {src.fetched_at ? ` · abgerufen ${src.fetched_at.slice(0, 10)}` : ""}
                    </span>
                  ) : null}
                  {manyKnowledge && src.knowledge ? (
                    <span className="text-muted-foreground"> · Knowledge „{src.knowledge}“</span>
                  ) : null}
                  {src.page ? (
                    <span className="text-muted-foreground"> · {src.page}</span>
                  ) : null}
                  {src.section != null ? (
                    <span className="text-muted-foreground"> · Abschnitt {src.section}</span>
                  ) : null}
                  {path ? <span className="text-muted-foreground"> · {path}</span> : null}
                  {src.snippet ? (
                    <p className="truncate text-muted-foreground" title={src.snippet}>
                      {src.snippet}
                    </p>
                  ) : null}
                </div>
                {src.file_group_id && !/\.(csv|xlsx?|md)$/i.test(src.filename) ? (
                  <button
                    type="button"
                    className="shrink-0 rounded px-1.5 py-0.5 text-muted-foreground hover:bg-hover"
                    title="Seite des Dokuments ansehen"
                    onClick={() => setPreview(src)}
                  >
                    Seite ansehen
                  </button>
                ) : null}
                <span
                  className="shrink-0 rounded bg-background px-1.5 py-0.5 font-mono"
                  title="Score aus Suche und Neusortierung (höher = relevanter)"
                >
                  {src.score != null ? src.score.toFixed(3) : "–"}
                </span>
              </li>
            );
          })}
        </ol>
        <DocumentPreviewDialog
          groupId={preview?.file_group_id ?? null}
          title={preview?.filename}
          startPage={preview?.page_start}
          onOpenChange={(o) => !o && setPreview(null)}
        />
      </CollapsibleContent>
    </Collapsible>
  );
}

// Splits assistant content on  thinking...</think> blocks (history persists
// reasoning that way), returning reasoning text + remaining markdown.
export function splitThink(content: string): { reasoning: string[]; body: string } {
  const parts: string[] = [];
  let rest = content;
  for (;;) {
    const match = rest.match(/^\s*<think>([\s\S]*?)<\/think>\s*/);
    if (!match) break;
    const text = match[1].trim();
    if (text) parts.push(text);
    rest = rest.slice(match[0].length);
  }
  const unclosed = rest.match(/^\s*<think>([\s\S]*)$/);
  if (unclosed) {
    const text = unclosed[1].trim();
    if (text) parts.push(text);
    rest = "";
  }
  return { reasoning: parts, body: rest };
}

function ReasoningBlock({ text }: { text: string }) {
  // Absaetze des Modells bleiben erhalten; darin steht jeder Satz in einer eigenen Zeile
  // (Satzende vor Grossbuchstaben; "3.5" und "z. B." bleiben heil)
  const paragraphs = text
    .replace(/\r\n/g, "\n")
    .split(/\n{2,}/)
    .map((p) =>
      p
        .replace(/([a-zäöüß)"”][.!?])[ \t]*(?=[A-ZÄÖÜ])/g, "$1\n")
        .replace(/^\n+|\n+$/g, ""),
    )
    .filter(Boolean);
  return (
    <Collapsible className="mb-2">
      <CollapsibleTrigger className="flex w-full items-center gap-2 rounded-lg py-2 text-xs font-medium text-muted-foreground outline-none focus-visible:outline-none focus-visible:ring-0">
        <ChevronRight className="size-3.5 transition-transform data-[state=open]:rotate-90" />
        Denken
      </CollapsibleTrigger>
      <CollapsibleContent className="pb-3 pl-5">
        <div className="space-y-2 font-sans text-xs leading-relaxed text-foreground">
          {paragraphs.map((p, i) => (
            <p key={i} className="whitespace-pre-wrap">
              {p}
            </p>
          ))}
        </div>
      </CollapsibleContent>
    </Collapsible>
  );
}

function ToolIndicator({ tool }: { tool: ToolCall }) {
  const meta = toolMeta(tool.name);
  const running = tool.status === "running";
  return (
    <div
      className={cn(
        "my-1 inline-flex w-fit items-center gap-2 rounded-full border px-3 py-1.5 text-xs",
        running
          ? "animate-pulse border-primary/50 text-foreground"
          : "border-green-500/50 text-green-600 dark:text-green-400",
      )}
    >
      {running ? meta.icon : <Check className="size-4" />}
      {meta.label} {running ? "läuft…" : "abgeschlossen"}
    </div>
  );
}

function RetryBar({ error, onRetry }: { error: string; onRetry?: () => void }) {
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
      <AlertCircle className="size-4 shrink-0 text-destructive" />
      <span>{error === "abgebrochen" ? "Antwort abgebrochen." : `Die Antwort ist fehlgeschlagen: ${error}`}</span>
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex items-center gap-1 rounded-md bg-primary px-2 py-1 text-xs font-medium text-white hover:bg-primary/90"
        >
          <RotateCcw className="size-3.5" />
          Erneut versuchen
        </button>
      ) : null}
    </div>
  );
}

function CopyAnswer({ text }: { text: string }) {
  const [done, setDone] = useState(false);
  const copy = async () => {
    try {
      await copyText(text);
      setDone(true);
      setTimeout(() => setDone(false), 1500);
    } catch {
      toast.error("Kopieren nicht möglich");
    }
  };
  return (
    <button
      type="button"
      onClick={copy}
      className="mt-2 inline-flex items-center gap-1 rounded-md px-1.5 py-1 text-xs text-muted-foreground hover:bg-hover"
    >
      {done ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
      {done ? "Kopiert" : "Antwort kopieren"}
    </button>
  );
}

export function Message({
  role,
  content,
  timeline,
  toolResults,
  figures,
  sources,
  streaming,
  dimmed,
  attachments,
  waiting,
  failed,
  onRetry,
  onChart,
}: MessageProps) {
  const [resultsOpen, setResultsOpen] = useState(false);
  const uid = useId();
  const [sourcesOpen, setSourcesOpen] = useState(false);
  const [activeSource, setActiveSource] = useState<number | null>(null);
  // Klick auf eine Quellennummer im Text: Quellenliste öffnen, zur Quelle springen, kurz hervorheben
  const citeSource = useCallback(
    (n: number) => {
      setSourcesOpen(true);
      setActiveSource(n);
      requestAnimationFrame(() =>
        requestAnimationFrame(() =>
          document.getElementById(`${uid}-source-${n}`)?.scrollIntoView({ behavior: "smooth", block: "center" }),
        ),
      );
    },
    [uid],
  );
  useEffect(() => {
    if (activeSource === null) return;
    const t = window.setTimeout(() => setActiveSource(null), 3000);
    return () => window.clearTimeout(t);
  }, [activeSource]);
  const withFigures = role === "assistant" ? splitFigures(content) : { body: content, figures: [] as FigureSpec[] };
  const split = role === "assistant" ? splitSources(withFigures.body) : { body: content, sources: [] };
  const shownFigures = figures && figures.length > 0 ? figures : withFigures.figures;
  const withTools = role === "assistant" ? splitTools(split.body) : { body: split.body, tools: [] as ToolResult[] };
  const parsed = role === "assistant" ? splitThink(withTools.body) : { reasoning: [], body: content };
  const shownTools = toolResults && toolResults.length > 0 ? toolResults : withTools.tools;
  const storedMasked = !(toolResults && toolResults.length > 0) && withTools.tools.length > 0;
  const shownSources = sources && sources.length > 0 ? sources : split.sources;
  const reasoningParts = parsed.reasoning;

  return (
    <div
      className={cn(
        // OpenAI-Stil: Nutzer als dezente Bubble rechts, Antworten als
        // Fließtext in voller Breite ohne Rahmen.
        role === "user"
          ? "max-w-[85%] self-end rounded-b-md bg-surface-muted px-4 py-2.5 text-white shadow"
          : "w-full min-w-0 self-start rounded-2xl px-4 py-3 text-foreground",
        dimmed && "opacity-70",
      )}
    >
      {attachments && attachments.length > 0 ? (
        <div className="mb-2 flex flex-wrap gap-1.5">
          {attachments.map((name) => (
            <span
              key={name}
              className="inline-flex max-w-60 items-center gap-1.5 rounded-lg border border-border-base bg-surface px-2 py-1 text-xs"
            >
              <FileText className="size-3.5 shrink-0 text-muted-foreground" />
              <span className="truncate">{name}</span>
            </span>
          ))}
        </div>
      ) : null}

      {timeline
        ? timeline.map((item, i) =>
            item.kind === "reasoning" ? (
              <ReasoningBlock key={`reasoning-${i}`} text={item.text} />
            ) : (
              <ToolIndicator key={`tool-${i}`} tool={item} />
            ),
          )
        : reasoningParts.map((text, i) => <ReasoningBlock key={`history-${i}`} text={text} />)}

      {shownTools.length > 0 ? (
        <div className="my-2 text-sm">
          <button
            className="text-xs font-medium text-muted-foreground underline-offset-2 hover:underline"
            onClick={() => setResultsOpen((o) => !o)}
          >
            {resultsOpen ? "Tool-Ergebnisse ausblenden" : "Tool-Ergebnisse anzeigen"}
          </button>
          {resultsOpen
            ? shownTools.map((r, i) => (
                <pre
                  key={i}
                  className="mt-1 overflow-x-auto whitespace-pre-wrap rounded bg-background p-2 text-xs"
                >
                  {`[${r.name}]\n${r.input ? `Eingabe:\n${r.input}\n\nErgebnis:\n` : ""}${r.output}`}
                </pre>
              ))
            : null}
          {resultsOpen && storedMasked ? (
            <p className="mt-1 text-xs text-muted-foreground">
              Gespeicherte Werkzeug-Aufrufe zeigen Platzhalter statt Klartext (aus Datenschutzgründen wird nur die maskierte Fassung abgelegt).
            </p>
          ) : null}
        </div>
      ) : null}

      {role === "assistant" ? (
        parsed.body ? (
          <Markdown content={parsed.body} sources={shownSources} streaming={streaming} onCite={citeSource} />
        ) : waiting ? (
          <p className="flex items-center gap-2 text-sm text-muted-foreground">
            <Loader2 className="size-4 animate-spin" />
            {waiting}
          </p>
        ) : streaming ? (
          <div className="loading-dots">
            <span />
            <span />
            <span />
          </div>
        ) : null
      ) : (
        <p className="whitespace-pre-wrap">{content}</p>
      )}

      {role === "assistant" && shownFigures.length > 0 ? (
        <div className="mt-3 flex flex-col gap-3">
          {shownFigures.map((f, i) => (
            <PlotlyFigure key={i} figure={f} />
          ))}
        </div>
      ) : null}

      {role === "assistant" && shownSources.length > 0 ? (
        <SourcesBlock sources={shownSources} idPrefix={uid} open={sourcesOpen} onOpenChange={setSourcesOpen} active={activeSource} />
      ) : null}

      {role === "assistant" && parsed.body && !streaming ? (
        <div className="flex flex-wrap items-center gap-1">
          <CopyAnswer text={parsed.body} />
          {onChart && canChart(shownTools, shownFigures.length) ? (
            <button
              type="button"
              onClick={onChart}
              className="mt-2 inline-flex items-center gap-1 rounded-md px-1.5 py-1 text-xs text-muted-foreground hover:bg-hover"
            >
              <BarChart3 className="size-3.5" />
              Als Diagramm darstellen
            </button>
          ) : null}
          {onRetry && !failed ? (
            <button
              type="button"
              onClick={onRetry}
              className="mt-2 inline-flex items-center gap-1 rounded-md px-1.5 py-1 text-xs text-muted-foreground hover:bg-hover"
            >
              <RotateCcw className="size-3.5" />
              Neu erzeugen
            </button>
          ) : null}
        </div>
      ) : null}

      {role === "assistant" && failed && !streaming ? <RetryBar error={failed} onRetry={onRetry} /> : null}
    </div>
  );
}
