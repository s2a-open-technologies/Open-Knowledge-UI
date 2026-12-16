import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { ArrowUp, FileText, Globe, ShieldCheck, Loader2, Mic, Paperclip, Sparkles, Square, Telescope, TriangleAlert, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { KnowledgePicker } from "@/components/chat/KnowledgePicker";
import { ModelPicker } from "@/components/chat/ModelPicker";
import { PromptMenu } from "@/components/chat/PromptMenu";
import { ThinkingPicker } from "@/components/chat/ThinkingPicker";
import { filterPrompts, nextPlaceholder, slashItems, slashQuery, type PromptItem, type SlashItem } from "@/lib/prompts";
import { McpPicker } from "@/components/chat/McpPicker";
import type { McpItem } from "@/lib/mcp";
import type { SkillItem } from "@/lib/skills";
import { cn } from "@/lib/utils";
import type { ChatAttachment, Knowledge, ModelEntry } from "@/lib/types";

export const ATTACH_ACCEPT = ".pdf,.docx,.doc,.odt,.md,.png,.jpg,.jpeg,.webp,.gif,.bmp";

interface ComposerProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  onStop: () => void;
  streaming: boolean;
  attachments: ChatAttachment[];
  onAttach: (files: File[]) => void;
  onRemoveAttachment: (id: string) => void;
  knowledge: Knowledge[];
  selectedKnowledge: string[] | null;
  onSelectKnowledge: (ids: string[] | null) => void;
  // Das gewählte Modell bringt eigenes Knowledge mit: Auswahl hier wirkungslos.
  knowledgeLocked: boolean;
  baseKnowledge?: { id: string; name: string }[];
  models: ModelEntry[];
  selectedModel: string;
  onSelectModel: (ref: string) => void;
  /** Denkstufe für diesen Chat; leer = Einstellung des Modells */
  thinking?: string;
  onSelectThinking?: (level: string) => void;
  recording: boolean;
  transcribing?: boolean;
  onToggleMic: () => void;
  /** Admin-Schalter "Spracheingabe": aus = kein Mikrofon-Knopf. */
  micEnabled?: boolean;
  /** Websuche für das gewählte Modell aktiv: grüner Globus. */
  webSearch?: boolean;
  // Datenbank-Knowledge (SQL/extern) im Chat: Websuche ist aus
  webSearchBlocked?: boolean;
  /** DeepResearch-Modus (Websuche, Seiten abrufen, eigenes Knowledge anlegen) */
  research?: boolean;
  onToggleResearch?: () => void;
  /** Voraussetzungen erfüllt (Websuche am Modell, Recht, Abruf-Worker erreichbar) */
  researchAvailable?: boolean;
  /** Gespeicherte Prompts: "/" am Anfang öffnet die Auswahl */
  prompts?: PromptItem[];
  /** Skills: stehen im selben "/"-Menü; ein gewählter Skill gilt, bis man ihn entfernt */
  skills?: SkillItem[];
  skill?: SkillItem | null;
  onSelectSkill?: (skill: SkillItem | null) => void;
  /** Externe MCP-Server (leer = Auswahl wird nicht angezeigt) und die für die nächsten Fragen gewählten */
  mcpServers?: McpItem[];
  mcpSelected?: number[];
  onSelectMcp?: (ids: number[]) => void;
  /** PII-Filter aktiv: kleines grünes "PII". */
  piiActive?: boolean;
  textareaRef: React.RefObject<HTMLTextAreaElement | null>;
  placeholder?: string;
  // Eigene Nachrichten dieser Unterhaltung, älteste zuerst (Pfeil hoch holt sie zurück).
  history?: string[];
  // Das gewählte Modell versteht Bilder: Bild-Anhänge gehen direkt an das Modell
  seesImages?: boolean;
}

const IMAGE_NAME = /\.(png|jpe?g|webp|gif|bmp)$/i;

function AttachmentChip({
  attachment,
  onRemove,
  seesImages,
}: {
  attachment: ChatAttachment;
  onRemove: () => void;
  seesImages: boolean;
}) {
  const busy =
    attachment.status === "uploading" || attachment.status === "processing";
  return (
    <div
      className={cn(
        "flex max-w-60 items-center gap-2 rounded-xl border bg-surface-subtle py-1.5 pl-2.5 pr-1.5 text-xs",
        attachment.status === "error"
          ? "border-destructive/50 text-destructive"
          : "border-border-base",
      )}
      title={
        attachment.error ??
        (IMAGE_NAME.test(attachment.filename)
          ? `${attachment.filename} – ${seesImages ? "das Modell sieht das Bild selbst, der gelesene Text macht es zusätzlich durchsuchbar" : "das Bild wird zu Text gelesen und durchsucht"}`
          : attachment.filename)
      }
    >
      {busy ? (
        <Loader2 className="size-4 shrink-0 animate-spin text-muted-foreground" />
      ) : attachment.status === "error" ? (
        <TriangleAlert className="size-4 shrink-0" />
      ) : (
        <FileText className="size-4 shrink-0 text-muted-foreground" />
      )}
      <span className="truncate">{attachment.filename}</span>
      <span className="shrink-0 text-muted-foreground">
        {attachment.status === "uploading"
          ? "lädt…"
          : attachment.status === "processing"
            ? "wird gelesen…"
            : null}
      </span>
      <button
        type="button"
        onClick={onRemove}
        className="shrink-0 rounded-full p-0.5 text-muted-foreground hover:bg-hover hover:text-foreground"
        aria-label="Anhang entfernen"
      >
        <X className="size-3.5" />
      </button>
    </div>
  );
}

export function Composer({
  value,
  onChange,
  onSubmit,
  onStop,
  streaming,
  attachments,
  onAttach,
  onRemoveAttachment,
  knowledge,
  selectedKnowledge,
  onSelectKnowledge,
  knowledgeLocked,
  baseKnowledge,
  models,
  selectedModel,
  onSelectModel,
  thinking = "",
  onSelectThinking,
  recording,
  transcribing = false,
  onToggleMic,
  micEnabled = true,
  webSearch = false,
  webSearchBlocked = false,
  research = false,
  onToggleResearch,
  researchAvailable = false,
  prompts = [],
  skills = [],
  skill = null,
  onSelectSkill,
  mcpServers = [],
  mcpSelected = [],
  onSelectMcp,
  piiActive = false,
  textareaRef,
  placeholder = "Frag etwas zu deinem Wissen…",
  history = [],
  seesImages = false,
}: ComposerProps) {
  const fileRef = useRef<HTMLInputElement>(null);
  // Position im Verlauf (null = es wird nicht geblättert) und der zuvor getippte Entwurf.
  const histIndex = useRef<number | null>(null);
  const histDraft = useRef("");

  // Prompt-Menü: offen bei "/wort" am Anfang, solange es Treffer gibt und nicht mit Escape geschlossen wurde
  const [menuIndex, setMenuIndex] = useState(0);
  const [menuDismissed, setMenuDismissed] = useState(false);
  const query = prompts.length + skills.length > 0 ? slashQuery(value) : null;
  const matches = useMemo(
    () => (query === null ? [] : filterPrompts(slashItems(prompts, skills), query)),
    [prompts, skills, query],
  );
  const menuOpen = matches.length > 0 && !menuDismissed;
  useEffect(() => {
    setMenuIndex(0);
    setMenuDismissed(false);
  }, [query]);

  // Setzt den Prompt-Text ein und markiert den ersten Platzhalter, damit man gleich darüber tippt
  const pick = (p: SlashItem) => {
    if (p.kind === "skill") {
      // Skill gilt fuer die naechsten Nachrichten (Chip), das "/wort" verschwindet aus dem Feld
      onSelectSkill?.(skills.find((s) => s.id === p.id) ?? null);
      onChange("");
      requestAnimationFrame(() => textareaRef.current?.focus());
      return;
    }
    const body = p.body ?? "";
    onChange(body);
    requestAnimationFrame(() => {
      const el = textareaRef.current;
      if (!el) return;
      el.focus();
      const ph = nextPlaceholder(body, 0);
      if (ph) el.setSelectionRange(ph[0], ph[1]);
      else el.setSelectionRange(body.length, body.length);
    });
  };

  // Tab springt zum nächsten Platzhalter {{...}} hinter dem Cursor
  const jumpPlaceholder = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    const el = e.currentTarget;
    const ph = nextPlaceholder(el.value, el.selectionEnd);
    if (!ph) return false;
    e.preventDefault();
    el.setSelectionRange(ph[0], ph[1]);
    return true;
  };

  const recall = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.shiftKey || e.altKey || e.ctrlKey || e.metaKey || e.nativeEvent.isComposing) return;
    const el = e.currentTarget;
    const atStart = el.selectionStart === 0 && el.selectionEnd === 0;
    const atEnd = el.selectionStart === el.value.length && el.selectionEnd === el.value.length;
    let next: number | null = null;
    if (e.key === "ArrowUp" && history.length > 0 && (atStart || el.value === "")) {
      const from = histIndex.current ?? history.length;
      if (from === 0) return;
      if (histIndex.current === null) histDraft.current = el.value;
      next = from - 1;
    } else if (e.key === "ArrowDown" && histIndex.current !== null && atEnd) {
      next = histIndex.current + 1;
    } else {
      return;
    }
    e.preventDefault();
    const text = next >= history.length ? histDraft.current : history[next];
    histIndex.current = next >= history.length ? null : next;
    onChange(text);
    // Cursor ans Ende, sonst bliebe er am Anfang und blockierte das nächste Blättern
    requestAnimationFrame(() => el.setSelectionRange(text.length, text.length));
  };

  // Wächst mit dem Inhalt, aber höchstens 8 Zeilen; danach scrollt das Feld.
  const autoGrow = useCallback(() => {
    const el = textareaRef.current;
    if (!el) return;
    const cs = window.getComputedStyle(el);
    const lineHeight = parseFloat(cs.lineHeight) || 24;
    const padding = parseFloat(cs.paddingTop) + parseFloat(cs.paddingBottom);
    const maxHeight = lineHeight * 8 + padding;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, maxHeight)}px`;
    el.style.overflowY = el.scrollHeight > maxHeight ? "auto" : "hidden";
  }, [textareaRef]);

  useEffect(() => {
    autoGrow();
  }, [value, autoGrow]);

  const pending = attachments.some(
    (a) => a.status === "uploading" || a.status === "processing",
  );
  // Fragen sind auch waehrend des Einlesens moeglich: die Antwort startet danach.
  const canSend = value.trim().length > 0;

  const submit = (e?: FormEvent) => {
    e?.preventDefault();
    if (streaming) {
      onStop();
      return;
    }
    if (canSend) onSubmit();
  };

  return (
    <form
      onSubmit={submit}
      className="w-full rounded-3xl border border-border-base bg-surface p-2 shadow-material-1 transition-colors focus-within:border-border-strong"
    >
      {attachments.length > 0 ? (
        <div className="flex flex-wrap gap-2 px-2 pb-1 pt-1">
          {attachments.map((a) => (
            <AttachmentChip
              key={a.id}
              attachment={a}
              onRemove={() => onRemoveAttachment(a.id)}
              seesImages={seesImages}
            />
          ))}
        </div>
      ) : null}

      {pending ? (
        <p className="px-3 pb-1 text-xs text-muted-foreground">
          Du kannst schon fragen, die Antwort startet, sobald der Anhang gelesen ist.
        </p>
      ) : null}

      {skill ? (
        <div className="flex flex-wrap gap-2 px-2 pb-1 pt-1">
          <span
            className="flex max-w-80 items-center gap-1.5 rounded-xl border border-primary/40 bg-primary/10 py-1.5 pl-2.5 pr-1.5 text-xs text-primary"
            title={`Skill „${skill.name}“ ist für diese Nachrichten gewählt${skill.description ? `: ${skill.description}` : ""}`}
          >
            <Sparkles className="size-4 shrink-0" />
            <span className="truncate">Skill: {skill.name}</span>
            <button
              type="button"
              onClick={() => onSelectSkill?.(null)}
              className="shrink-0 rounded-full p-0.5 hover:bg-primary/20"
              aria-label="Skill entfernen"
            >
              <X className="size-3.5" />
            </button>
          </span>
        </div>
      ) : null}

      {menuOpen ? (
        <PromptMenu items={matches} active={menuIndex} onPick={pick} onHover={setMenuIndex} />
      ) : null}

      <Textarea
        ref={textareaRef}
        value={value}
        onChange={(e) => {
          histIndex.current = null;
          onChange(e.target.value);
        }}
        onKeyDown={(e) => {
          if (menuOpen && !e.nativeEvent.isComposing) {
            if (e.key === "ArrowDown" || e.key === "ArrowUp") {
              e.preventDefault();
              const n = matches.length;
              setMenuIndex((i) => (e.key === "ArrowDown" ? (i + 1) % n : (i - 1 + n) % n));
              return;
            }
            if ((e.key === "Enter" && !e.shiftKey) || e.key === "Tab") {
              e.preventDefault();
              pick(matches[Math.min(menuIndex, matches.length - 1)]);
              return;
            }
            if (e.key === "Escape") {
              e.preventDefault();
              setMenuDismissed(true);
              return;
            }
          }
          if (e.key === "Tab" && !e.shiftKey && !e.nativeEvent.isComposing && jumpPlaceholder(e)) return;
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            histIndex.current = null;
            submit();
            return;
          }
          recall(e);
        }}
        onPaste={(e) => {
          // Eingefügte Bilder (Screenshot aus der Zwischenablage) werden wie Anhänge behandelt
          const images = Array.from(e.clipboardData.files).filter((f) => f.type.startsWith("image/"));
          if (images.length > 0) {
            e.preventDefault();
            onAttach(images);
          }
        }}
        placeholder={placeholder}
        rows={1}
        className="field-sizing-fixed min-h-0 w-full resize-none border-none bg-transparent px-3 py-2 leading-6 shadow-none focus-visible:ring-0"
      />

      <div className="flex items-center gap-1 pt-1">
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="size-8 rounded-full text-muted-foreground"
          title="Datei oder Bild anhängen (PDF, DOCX, DOC, ODT, MD, PNG, JPG, WebP)"
          onClick={() => fileRef.current?.click()}
        >
          <Paperclip className="size-5" />
        </Button>
        <input
          ref={fileRef}
          type="file"
          multiple
          accept={ATTACH_ACCEPT}
          className="hidden"
          onChange={(e) => {
            const files = Array.from(e.target.files ?? []);
            if (files.length > 0) onAttach(files);
            e.target.value = "";
          }}
        />

        {models.length > 0 ? (
          <ModelPicker
            models={models}
            selected={selectedModel}
            onChange={onSelectModel}
          />
        ) : null}

        {mcpServers.length > 0 && onSelectMcp ? (
          <McpPicker servers={mcpServers} selectedIds={mcpSelected} onChange={onSelectMcp} />
        ) : null}

        {knowledgeLocked ? (
          <span
            className="flex h-8 items-center gap-1.5 rounded-full px-3 text-sm text-muted-foreground"
            title="Dieses Modell hat festes Knowledge"
          >
            Knowledge vom Modell
          </span>
        ) : knowledge.length > 0 || (baseKnowledge?.length ?? 0) > 0 ? (
          <KnowledgePicker
            knowledge={knowledge}
            selectedIds={selectedKnowledge}
            onChange={onSelectKnowledge}
            base={baseKnowledge}
          />
        ) : null}

        {webSearch && onToggleResearch ? (
          <button
            type="button"
            onClick={onToggleResearch}
            disabled={!researchAvailable || webSearchBlocked}
            aria-pressed={research}
            className={cn(
              "flex h-7 items-center gap-1 rounded-full border px-2 text-xs transition-colors disabled:cursor-not-allowed disabled:opacity-50",
              research
                ? "border-primary bg-primary/10 text-primary"
                : "border-border text-muted-foreground hover:bg-hover",
            )}
            title={
              webSearchBlocked
                ? "DeepResearch geht nicht mit Datenbank-Knowledge (SQL oder extern) im Chat"
                : !researchAvailable
                  ? "DeepResearch ist nicht verfügbar: Der Abruf-Worker ist nicht erreichbar oder dir fehlt das Recht, Knowledge anzulegen"
                  : "DeepResearch: Das Modell recherchiert im Internet und legt aus den gefundenen Seiten ein eigenes Knowledge an (privat, du kannst es danach freigeben)"
            }
          >
            <Telescope className="size-3.5" />
            DeepResearch
          </button>
        ) : null}

        <div className="ml-auto flex items-center gap-1">
          {onSelectThinking ? (
            <ThinkingPicker
              value={thinking}
              modelDefault={models.find((m) => m.ref === selectedModel)?.thinking}
              onChange={onSelectThinking}
            />
          ) : null}
          {webSearch || piiActive ? (
            <span className="flex items-center gap-0.5 text-emerald-600 dark:text-emerald-400">
              {webSearch && webSearchBlocked ? (
                <span
                  className="flex size-6 items-center justify-center text-muted-foreground"
                  title="Websuche aus: Mit Datenbank-Knowledge (SQL oder externe Vektordatenbank) im Chat wird nicht im Internet gesucht"
                  aria-label="Websuche aus"
                >
                  <Globe className="size-4 opacity-50" />
                </span>
              ) : webSearch ? (
                <span
                  className="flex size-6 items-center justify-center"
                  title="Websuche aktiv: Das Modell darf im Internet recherchieren"
                  aria-label="Websuche aktiv"
                >
                  <Globe className="size-4" />
                </span>
              ) : null}
              {piiActive ? (
                <span
                  className="flex size-6 items-center justify-center"
                  title="PII-Filter aktiv: Personenbezogene Angaben werden vor dem Modell maskiert"
                  aria-label="PII-Filter aktiv"
                >
                  <ShieldCheck className="size-4" />
                </span>
              ) : null}
            </span>
          ) : null}
          {micEnabled ? (
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className={cn(
                "size-8 rounded-full text-muted-foreground",
                recording && "animate-pulse text-red-600",
              )}
              onClick={onToggleMic}
              disabled={transcribing}
              title={transcribing ? "Wird transkribiert …" : recording ? "Aufnahme stoppen" : "Spracheingabe"}
            >
              {transcribing ? <Loader2 className="size-5 animate-spin" /> : <Mic className="size-5" />}
            </Button>
          ) : null}
          <Button
            type="submit"
            size="icon"
            disabled={!streaming && !canSend}
            className={cn("size-8 rounded-full", streaming && "bg-red-600 hover:bg-red-700")}
            title={streaming ? "Stopp" : pending ? "Senden – die Antwort startet, sobald der Anhang gelesen ist" : "Senden"}
          >
            {streaming ? <Square className="size-3.5" /> : <ArrowUp className="size-5" />}
          </Button>
        </div>
      </div>
    </form>
  );
}
