import type { SourceInfo, ToolResult } from "@/components/chat/Message";
import type { FigureSpec } from "@/components/chat/PlotlyFigure";
import type { ChatStreamEvent } from "@/lib/chatSocket";
import type { ChatAttachment } from "@/lib/types";

export type TimelineItem =
  | { kind: "reasoning"; text: string }
  | { kind: "tool"; name: string; status: "running" | "done" };

export interface LiveMessage {
  role: "user" | "assistant";
  content: string;
  // Chronologische Denk-/Tool-Reihenfolge der Live-Antwort (Historie wird aus ``content`` geparst).
  timeline?: TimelineItem[];
  toolResults?: ToolResult[];
  figures?: FigureSpec[];
  sources?: SourceInfo[];
  streaming?: boolean;
  // Dateinamen der mit dieser Nachricht angehängten Dateien (nur live bekannt).
  attachments?: string[];
  // Hinweis, solange die Antwort auf einen Anhang wartet
  waiting?: string;
  // Fehlertext, wenn die Antwort fehlgeschlagen ist oder abgebrochen wurde (dann gibt es "Erneut versuchen")
  failed?: string;
}

/** Wendet ein Stream-Ereignis auf die Assistenten-Nachricht an, ohne sie zu mutieren. */
export function applyStreamEvent(last: LiveMessage, event: ChatStreamEvent): LiveMessage {
  const m = { ...last };
  const timeline = m.timeline ? [...m.timeline] : [];
  if (event.reasoning) {
    const previous = timeline[timeline.length - 1];
    if (event.reasoning_new || !previous || previous.kind !== "reasoning") {
      timeline.push({ kind: "reasoning", text: event.reasoning });
    } else {
      timeline[timeline.length - 1] = {
        ...previous,
        text: previous.text + event.reasoning,
      };
    }
  }
  if (event.token) m.content += event.token;
  if (event.sources) m.content += event.sources;
  if (event.tool_start) {
    timeline.push({ kind: "tool", name: event.tool_start, status: "running" });
  }
  if (event.tool_end) {
    for (let i = timeline.length - 1; i >= 0; i -= 1) {
      const item = timeline[i];
      if (
        item.kind === "tool" &&
        item.name === event.tool_end &&
        item.status === "running"
      ) {
        timeline[i] = { ...item, status: "done" };
        break;
      }
    }
  }
  if (timeline.length > 0 || m.timeline) m.timeline = timeline;
  if (event.tool_result) {
    m.toolResults = [...(m.toolResults ?? []), event.tool_result];
  }
  if (event.tool_figure) m.figures = [...(m.figures ?? []), event.tool_figure];
  if (event.source_list) {
    const seen = new Set((m.sources ?? []).map((x) => `${x.filename}|${x.section}`));
    m.sources = [
      ...(m.sources ?? []),
      ...event.source_list.filter((x) => !seen.has(`${x.filename}|${x.section}`)),
    ];
  }
  if (event.done) m.streaming = false;
  return m;
}

export const isImage = (a: ChatAttachment) => /\.(png|jpe?g|webp|gif|bmp)$/i.test(a.filename);

/**
 * Muss die Antwort noch auf diesen Anhang warten? Bilder warten nicht auf das Lesen, wenn das
 * Modell sie selbst sieht (`sees`), nur auf den Upload.
 */
export const isBusy = (a: ChatAttachment, sees: boolean) =>
  a.status === "uploading" || (a.status === "processing" && !(sees && isImage(a)));

/** Hinweistext, solange Anhänge noch gelesen werden; ``undefined`` wenn nichts wartet. */
export function waitingText(attachments: ChatAttachment[], sees: boolean): string | undefined {
  const busy = attachments.filter((a) => isBusy(a, sees));
  if (busy.length === 0) return undefined;
  const names = busy.map((a) => `„${a.filename}“`).join(", ");
  return `Warte, bis ${names} gelesen ${busy.length > 1 ? "sind" : "ist"} …`;
}

/** Wartet, bis kein Anhang mehr gelesen wird; bricht bei ``signal`` oder nach ``timeoutMs`` ab. */
export async function waitForAttachments(
  current: () => ChatAttachment[],
  sees: boolean,
  signal: AbortSignal,
  timeoutMs = 10 * 60 * 1000,
  pollMs = 300,
): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  while (current().some((a) => isBusy(a, sees))) {
    if (signal.aborted) throw new DOMException("abgebrochen", "AbortError");
    if (Date.now() > deadline) throw new Error("Der Anhang wird zu lange verarbeitet.");
    await new Promise((r) => setTimeout(r, pollMs));
  }
}

/** IDs der Bilder, die das Modell selbst sieht (nur wenn es Bilder versteht). */
export function visibleImageIds(attachments: ChatAttachment[], sees: boolean): string[] {
  if (!sees) return [];
  return attachments
    .filter((a) => isImage(a) && a.status !== "error" && a.status !== "uploading")
    .map((a) => a.id);
}
