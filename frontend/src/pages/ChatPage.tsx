import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type DragEvent,
  type Dispatch,
  type ReactNode,
  type SetStateAction,
} from "react";
import { useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { loadDraft, saveDraft } from "@/lib/chatDraft";
import { ChatBackgroundLayer } from "@/components/ChatBackgroundLayer";
import { Composer } from "@/components/chat/Composer";
import { Message } from "@/components/chat/Message";
import { useSessions } from "@/context/SessionsContext";
import { useAttachments } from "@/hooks/useAttachments";
import { useStt, type SttMode } from "@/hooks/useStt";
import { api, errorMessage } from "@/lib/api";
import {
  MODELS_CHANGED,
  readChosenModel,
  readSeenDefault,
  reconcileChosenModel,
  writeChosenModel,
  writeSeenDefault,
} from "@/lib/modelChoice";
import { ChatSocket, type ChatStreamEvent } from "@/lib/chatSocket";
import { webSearchBlocked } from "@/lib/webSearch";
import { usePrompts } from "@/lib/usePrompts";
import { useMcp } from "@/lib/useMcp";
import { useSkills } from "@/lib/useSkills";
import type { SkillItem } from "@/lib/skills";
import {
  applyStreamEvent,
  visibleImageIds,
  waitForAttachments,
  waitingText,
  type LiveMessage,
} from "@/lib/chatStream";
import type {
  ChatMessage,
  Knowledge,
  ModelEntry,
  ModelsResponse,
  SessionWithMessages,
} from "@/lib/types";

/**
 * Ändert die letzte Assistenten-Nachricht, ohne sie zu mutieren. Updater laufen unter
 * StrictMode doppelt; ein Mutieren würde Tokens und Werkzeuge doppelt eintragen.
 */
function updateLastAssistant(
  set: Dispatch<SetStateAction<LiveMessage[]>>,
  update: (last: LiveMessage) => LiveMessage,
) {
  set((prev) => {
    const last = prev[prev.length - 1];
    if (last?.role !== "assistant") return prev;
    return [...prev.slice(0, -1), update(last)];
  });
}

const KNOWLEDGE_KEY = "rag.selectedKnowledge";

// Ohne gespeicherte Auswahl ist kein Knowledge gewählt; "all" steht für „alle“ (null).
function loadSelectedKnowledge(): string[] | null {
  try {
    const raw = localStorage.getItem(KNOWLEDGE_KEY);
    if (!raw) return [];
    if (raw === "all") return null;
    const parsed: unknown = JSON.parse(raw);
    // Alte Auswahl enthielt Integer-IDs; die sind nach der UUID-Umstellung ungueltig.
    return Array.isArray(parsed) ? parsed.filter((id): id is string => typeof id === "string") : [];
  } catch {
    return [];
  }
}

// Dateien lassen sich auf das ganze Chatfenster ziehen (nicht nur auf das Eingabefeld);
// sonst oeffnet der Browser eine fallengelassene Datei in einem neuen Tab.
function DropZone({
  onFiles,
  children,
}: {
  onFiles: (files: File[]) => void;
  children: ReactNode;
}) {
  const [over, setOver] = useState(false);
  const depth = useRef(0);
  const hasFiles = (e: DragEvent) => Array.from(e.dataTransfer?.types ?? []).includes("Files");

  return (
    <div
      className="relative h-full"
      onDragEnter={(e) => {
        if (!hasFiles(e)) return;
        e.preventDefault();
        depth.current += 1;
        setOver(true);
      }}
      onDragOver={(e) => {
        if (!hasFiles(e)) return;
        e.preventDefault();
        e.dataTransfer.dropEffect = "copy";
      }}
      onDragLeave={(e) => {
        if (!hasFiles(e)) return;
        depth.current = Math.max(0, depth.current - 1);
        if (depth.current === 0) setOver(false);
      }}
      onDrop={(e) => {
        if (!hasFiles(e)) return;
        e.preventDefault();
        depth.current = 0;
        setOver(false);
        const files = Array.from(e.dataTransfer.files);
        if (files.length > 0) onFiles(files);
      }}
    >
      {children}
      {over ? (
        <div className="pointer-events-none absolute inset-0 z-20 flex items-center justify-center rounded-2xl border-2 border-dashed border-primary bg-background/80">
          <p className="text-lg font-medium">Dateien hier ablegen (PDF, DOCX, DOC, ODT, MD)</p>
        </div>
      ) : null}
    </div>
  );
}

export function ChatPage() {
  const { sessionId } = useParams<{ sessionId?: string }>();
  const navigate = useNavigate();
  const { reload: reloadSessions } = useSessions();

  const [messages, setMessages] = useState<LiveMessage[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const inputRef = useRef("");
  useEffect(() => {
    inputRef.current = input;
  }, [input]);
  const promptList = usePrompts();
  const skillList = useSkills();
  const mcpList = useMcp();
  // Gewählte MCP-Server: gelten für die nächsten Fragen, bis man sie abwählt
  const [mcpSelected, setMcpSelected] = useState<number[]>([]);
  // Gewählter Skill: gilt für alle weiteren Nachrichten, bis er entfernt wird
  const [skill, setSkill] = useState<SkillItem | null>(null);
  const [knowledge, setKnowledge] = useState<Knowledge[]>([]);
  const [selectedKnowledge, setSelectedKnowledge] = useState<string[] | null>(
    loadSelectedKnowledge,
  );

  const [models, setModels] = useState<ModelEntry[]>([]);
  const [defaultModel, setDefaultModel] = useState("");
  const [piiActive, setPiiActive] = useState(false);
  // DeepResearch: pro Sitzung der Seite ein-/ausgeschaltet (nie stillschweigend gespeichert)
  const [research, setResearch] = useState(false);
  // Denkstufe für diesen Chat; leer = Einstellung des Modells
  const [thinking, setThinking] = useState("");
  const [researchAvailable, setResearchAvailable] = useState(false);
  const [chosenModel, setChosenModel] = useState<string>(readChosenModel);
  // Gewähltes Modell, sonst Standardmodell. Bewusst kein Fallback auf ein
  // beliebiges Modell: Daten sollen nicht unbemerkt an einen anderen Endpunkt gehen.
  const selectedModel =
    [chosenModel, defaultModel].find((r) => models.some((m) => m.ref === r)) ?? "";
  const activeModel = models.find((m) => m.ref === selectedModel);
  // Gesperrt nur, wenn der Admin zusätzliches Knowledge nicht erlaubt hat (sonst: Modell-Wissen + eigene Auswahl)
  const knowledgeLocked = Boolean(
    activeModel?.knowledge_locked ||
      (activeModel?.config?.knowledge_ids?.length && activeModel.config.allow_extra_knowledge === false),
  );
  const baseKnowledge = activeModel?.knowledge_base ?? [];

  const abortRef = useRef<AbortController | null>(null);
  // Eine WebSocket-Verbindung fuer alle Fragen dieser Seite (Stopp sofort, auch im ersten Chat)
  const socketRef = useRef<ChatSocket | null>(null);
  if (socketRef.current === null) socketRef.current = new ChatSocket();
  useEffect(() => () => socketRef.current?.close(), []);
  const scrollRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  // Session, die wir gerade selbst angelegt haben: beim Wechsel der URL darauf
  // darf der lokale Zustand (Nachrichten, Anhänge) nicht neu geladen werden.
  const skipLoadRef = useRef<string | null>(null);
  // Chat, der gerade selbst angelegt wurde: sein Entwurf bleibt im Speicher stehen
  const adoptedRef = useRef<string | null>(null);
  // Schluessel des Entwurfs, der gerade angezeigt wird ("new" oder die Session-ID)
  const draftKeyRef = useRef<string>(sessionId ?? "new");
  const aliveRef = useRef(true);

  useEffect(() => {
    aliveRef.current = true;
    return () => {
      aliveRef.current = false;
    };
  }, []);

  // Beim Streamen nur nachziehen, wenn der Nutzer am Ende steht (sonst liest er gerade weiter oben).
  const scrollToBottom = useCallback((force = false) => {
    const el = scrollRef.current;
    if (!el) return;
    if (force || el.scrollHeight - el.scrollTop - el.clientHeight < 160) el.scrollTop = el.scrollHeight;
  }, []);

  useEffect(() => {
    api
      .get<Knowledge[]>("/api/knowledge")
      .then(setKnowledge)
      .catch((e) => console.error(e));
  }, []);

  // Modellliste und Standardmodell: beim Öffnen, nach Änderungen im Admin-Dialog
  // (die Seite bleibt dahinter gemountet) und wenn das Fenster wieder Fokus bekommt.
  useEffect(() => {
    const load = () => {
      api
        .get<ModelsResponse>("/api/models?visible=1")
        .then((res) => {
          setModels(res.models);
          setDefaultModel(res.default);
          setPiiActive(Boolean(res.pii_active));
          setResearchAvailable(Boolean(res.research_available));
          // Neuer Standard des Admins gewinnt gegen eine früher gespeicherte Auswahl.
          const next = reconcileChosenModel(
            readChosenModel(),
            res.default,
            readSeenDefault(),
          );
          writeSeenDefault(next.seenDefault);
          setChosenModel((prev) => {
            if (next.chosen === prev) return prev;
            writeChosenModel(next.chosen);
            return next.chosen;
          });
        })
        .catch((e) => console.error(e));
    };
    const onVisible = () => {
      if (document.visibilityState === "visible") load();
    };
    load();
    window.addEventListener(MODELS_CHANGED, load);
    window.addEventListener("focus", load);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.removeEventListener(MODELS_CHANGED, load);
      window.removeEventListener("focus", load);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, []);

  const changeModel = (ref: string) => {
    setChosenModel(ref);
    setThinking(""); // die Wahl gilt für das Modell, bei dem sie getroffen wurde
    writeChosenModel(ref);
  };

  const changeKnowledge = (ids: string[] | null) => {
    setSelectedKnowledge(ids);
    try {
      if (ids === null) localStorage.setItem(KNOWLEDGE_KEY, "all");
      else localStorage.setItem(KNOWLEDGE_KEY, JSON.stringify(ids));
    } catch {
      // localStorage nicht verfügbar: Auswahl gilt nur für diese Sitzung.
    }
  };

  // Session aus der URL laden bzw. bei "/" einen leeren Chat zeigen.
  useEffect(() => {
    if (sessionId && skipLoadRef.current === sessionId) {
      skipLoadRef.current = null;
      return;
    }
    if (!sessionId) {
      setMessages([]);
      return;
    }
    let cancelled = false;
    api
      .get<SessionWithMessages>(`/api/sessions/${sessionId}`)
      .then((session) => {
        if (cancelled) return;
        setMessages(
          (session.messages || []).map((m: ChatMessage) => ({
            role: m.role,
            content: m.content,
          })),
        );
        requestAnimationFrame(() => scrollToBottom(true));
      })
      .catch((e) => {
        if (cancelled) return;
        toast.error(errorMessage(e));
        navigate("/", { replace: true });
      });
    return () => {
      cancelled = true;
    };
  }, [sessionId, navigate, scrollToBottom]);

  const adoptSession = useCallback(
    (id: string) => {
      skipLoadRef.current = id;
      adoptedRef.current = id;
      navigate(`/c/${id}`, { replace: true });
      void reloadSessions();
    },
    [navigate, reloadSessions],
  );

  // ---- Anhänge -----------------------------------------------------------

  const { attachments, setAttachments, attachmentsRef, pollAttachment, handleAttach } = useAttachments({
    sessionId,
    aliveRef,
    adoptSession,
    reloadSessions,
  });

  // Entwurf (Anhaenge und Text) beim Wechsel des Chats wiederherstellen: wer ein Menue
  // besucht und zurueckkehrt, soll seine hochgeladenen Dateien noch sehen.
  useEffect(() => {
    const key = sessionId ?? "new";
    if (adoptedRef.current && adoptedRef.current === sessionId) {
      adoptedRef.current = null;
      draftKeyRef.current = key; // der aktuelle Zustand gehoert jetzt zu diesem Chat
      saveDraft(key, { attachments: attachmentsRef.current, input: inputRef.current });
      saveDraft("new", { attachments: [], input: "" }); // der Entwurf zog in den neuen Chat um
      return;
    }
    draftKeyRef.current = key;
    const draft = loadDraft(key);
    setAttachments(draft.attachments);
    setInput(draft.input);
    // Dateien, die beim Verlassen noch gelesen wurden, weiter beobachten
    for (const a of draft.attachments) {
      if (a.status === "processing" || a.status === "uploading") void pollAttachment(a.id);
    }
  }, [sessionId, pollAttachment]);

  useEffect(() => {
    saveDraft(draftKeyRef.current, { attachments, input });
  }, [attachments, input]);

  // ---- Chat --------------------------------------------------------------

  const stop = useCallback(() => {
    abortRef.current?.abort(); // falls noch auf Anhaenge gewartet wird
    socketRef.current?.stop();
  }, []);

  const handleEvent = useCallback(
    (event: ChatStreamEvent) => {
      if (event.warning) toast.warning(event.warning);
      if (event.knowledge_created) {
        const created = event.knowledge_created;
        toast.success(`Knowledge „${created.name}“ angelegt. Es gehört dir; freigeben kannst du es unter Knowledge.`);
        api
          .get<Knowledge[]>("/api/knowledge")
          .then(setKnowledge)
          .catch((e) => console.error(e));
        // Der Folgechat soll darauf fragen können: in die Auswahl aufnehmen (null = alles Lesbare, schon enthalten)
        setSelectedKnowledge((prev) => (prev === null || prev.includes(created.id) ? prev : [...prev, created.id]));
      }
      if (event.skill_created) {
        toast.success(`Skill „${event.skill_created.name}“ angelegt. Er gehört dir; prüfen, ändern und freigeben kannst du ihn unter Skills.`);
        void skillList.refetch();
      }
      if (event.compaction) {
        toast.info("Der bisherige Verlauf wurde zusammengefasst, damit der Kontext des Modells nicht überläuft.");
      }
      if (event.error) {
        toast.error(`Fehler: ${event.error}`);
        updateLastAssistant(setMessages, (last) => ({ ...last, streaming: false, content: "", failed: event.error }));
        return;
      }

      updateLastAssistant(setMessages, (last) => applyStreamEvent(last, event));
      scrollToBottom();
    },
    [scrollToBottom],
  );

  const sendMessage = useCallback(
    async (message: string, regenerate = false) => {
      const controller = new AbortController();
      abortRef.current = controller;
      setStreaming(true);

      // Die Frage erscheint sofort; liegen noch Anhaenge in der Verarbeitung, wartet die
      // Antwort darauf (sonst wuerde das Modell ohne den Dateiinhalt antworten).
      // Bilder warten nicht auf das Lesen, wenn das Modell sie selbst sieht (nur auf den Upload).
      const sees = Boolean(activeModel?.vision);
      const initial = attachments.filter((a) => a.status !== "error");
      setMessages((prev) => [
        ...prev,
        {
          role: "user",
          content: message,
          attachments: initial.map((a) => a.filename),
        },
        {
          role: "assistant",
          content: "",
          streaming: true,
          timeline: [],
          toolResults: [],
          waiting: waitingText(attachments, sees),
        },
      ]);
      requestAnimationFrame(() => scrollToBottom(true));

      try {
        await waitForAttachments(() => attachmentsRef.current, sees, controller.signal);
        const failed = attachmentsRef.current.filter((a) => a.status === "error");
        if (failed.length > 0) {
          toast.error(
            `„${failed.map((a) => a.filename).join("“, „")}“ konnte nicht gelesen werden – die Frage wird ohne diesen Anhang gestellt.`,
          );
        }
        const imageIds = visibleImageIds(attachmentsRef.current, sees);
        setAttachments([]);
        updateLastAssistant(setMessages, (last) => ({ ...last, waiting: undefined }));

        if (controller.signal.aborted) throw new DOMException("abgebrochen", "AbortError");
        const outcome = await socketRef.current!.ask(
          {
            message,
            session_id: sessionId ?? null,
            knowledge_ids: selectedKnowledge,
            attachment_ids: imageIds,
            model: selectedModel || undefined,
            regenerate: regenerate || undefined,
            research: (research && researchAvailable) || undefined,
            thinking: thinking || undefined,
            skill: skill?.id,
            mcp_ids: mcpSelected.length ? mcpSelected : undefined,
          },
          (event) => {
            if (event.done && event.session_id) {
              if (!sessionId) adoptSession(event.session_id);
              else void reloadSessions();
            }
            handleEvent(event);
          },
        );
        if (outcome === "cancelled") throw new DOMException("abgebrochen", "AbortError");
      } catch (e) {
        if ((e as Error).name === "AbortError") {
          updateLastAssistant(setMessages, (last) => ({
            ...last,
            streaming: false,
            content: last.content || "*Antwort abgebrochen.*",
            failed: "abgebrochen",
          }));
        } else {
          toast.error(errorMessage(e));
          updateLastAssistant(setMessages, (last) => ({
            ...last,
            streaming: false,
            waiting: undefined,
            failed: errorMessage(e),
          }));
        }
      } finally {
        setStreaming(false);
        abortRef.current = null;
        updateLastAssistant(setMessages, (last) => ({
          ...last,
          streaming: false,
          // Leere Antwort ohne Fehlermeldung (Modell "haengt" oder liefert nichts): auch erneut versuchbar
          failed: last.failed ?? (last.content.trim() || last.toolResults?.length ? undefined : "Das Modell hat nichts geantwortet."),
        }));
        textareaRef.current?.focus();
      }
    },
    [
      attachments,
      sessionId,
      selectedKnowledge,
      selectedModel,
      activeModel,
      research,
      researchAvailable,
      thinking,
      skill,
      mcpSelected,
      adoptSession,
      reloadSessions,
      handleEvent,
      scrollToBottom,
    ],
  );

  // Letzte Antwort fehlgeschlagen oder neu gewuenscht: Antwort und Frage entfernen und die Frage erneut senden
  // (der Server speichert vor "done" nichts; eine gespeicherte Antwort ersetzt er mit regenerate)
  const retry = useCallback(() => {
    if (streaming) return;
    const last = messages[messages.length - 1];
    const question = messages[messages.length - 2];
    if (last?.role !== "assistant" || question?.role !== "user") return;
    setMessages((prev) => prev.slice(0, -2));
    // Gescheiterte Antworten sind nie gespeichert; eine fertige Antwort ersetzt der Server
    void sendMessage(question.content, !last.failed);
  }, [messages, streaming, sendMessage]);

  // Folgefrage ohne Tippen: das Modell kennt Verlauf und Ergebnis
  const chart = useCallback(() => {
    if (streaming) return;
    void sendMessage("Stelle das Ergebnis als passendes Diagramm dar.");
  }, [streaming, sendMessage]);

  const submit = () => {
    const message = input.trim();
    if (!message) return;
    setInput("");
    void sendMessage(message);
  };

  const [sttConfig, setSttConfig] = useState<{ available: boolean; mode: SttMode; enabled: boolean }>({
    // Bis die Einstellung geladen ist, bleibt der Mikrofon-Knopf aus (kein Aufblitzen)
    available: false,
    mode: "stream",
    enabled: false,
  });
  // Auch nach Änderungen im Admin-Dialog (die Seite bleibt dahinter gemountet) und bei Fokus neu laden
  useEffect(() => {
    const load = () => {
      api
        .get<{ available: boolean; mode: SttMode; enabled: boolean }>("/api/stt/config")
        .then(setSttConfig)
        .catch(() => undefined);
    };
    load();
    window.addEventListener(MODELS_CHANGED, load);
    window.addEventListener("focus", load);
    return () => {
      window.removeEventListener(MODELS_CHANGED, load);
      window.removeEventListener("focus", load);
    };
  }, []);

  const stt = useStt({
    mode: sttConfig.mode,
    onText: (text) => setInput(text),
    onFinal: (text) => {
      setInput("");
      if (text.trim()) void sendMessage(text.trim());
    },
    onError: (message) => toast.error(message),
  });

  const toggleMic = async () => {
    try {
      if (stt.recording) stt.stop();
      else if (stt.transcribing) return;
      else if (!sttConfig.available) toast.error("Die Spracheingabe ist nicht eingerichtet (Administration › Tools).");
      else await stt.start();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  const composer = (
    <Composer
      seesImages={Boolean(activeModel?.vision)}
      history={messages
        .filter((m) => m.role === "user" && m.content.trim())
        .map((m) => m.content)
        .filter((c, i, all) => i === 0 || c !== all[i - 1])}
      value={input}
      onChange={setInput}
      onSubmit={submit}
      onStop={stop}
      streaming={streaming}
      // Nach dem Senden zeigt die Antwort den Wartezustand; hier nicht noch einmal
      attachments={streaming ? [] : attachments}
      onAttach={(files) => void handleAttach(files)}
      onRemoveAttachment={(id) =>
        setAttachments((prev) => prev.filter((a) => a.id !== id))
      }
      knowledge={knowledge}
      selectedKnowledge={selectedKnowledge}
      onSelectKnowledge={changeKnowledge}
      knowledgeLocked={knowledgeLocked}
      baseKnowledge={baseKnowledge}
      models={models}
      selectedModel={selectedModel}
      onSelectModel={changeModel}
      thinking={thinking}
      onSelectThinking={setThinking}
      recording={stt.recording}
      transcribing={stt.transcribing}
      onToggleMic={toggleMic}
      micEnabled={sttConfig.enabled && sttConfig.available}
      webSearch={Boolean(activeModel?.web_search)}
      webSearchBlocked={webSearchBlocked(knowledge, selectedKnowledge, baseKnowledge.map((k) => k.id), knowledgeLocked)}
      research={research && researchAvailable}
      onToggleResearch={() => setResearch((on) => !on)}
      researchAvailable={researchAvailable}
      prompts={promptList.enabled ? promptList.prompts : []}
      skills={skillList.enabled ? skillList.skills : []}
      skill={skill}
      onSelectSkill={setSkill}
      mcpServers={mcpList.enabled ? mcpList.servers : []}
      mcpSelected={mcpSelected}
      onSelectMcp={setMcpSelected}
      piiActive={piiActive}
      textareaRef={textareaRef}
    />
  );

  if (messages.length === 0) {
    return (
      <DropZone onFiles={(files) => void handleAttach(files)}>
      <div className="relative isolate flex h-full flex-col items-center justify-center gap-8 px-4">
        <ChatBackgroundLayer />
        <h1 className="text-center text-3xl font-semibold tracking-tight">
          Womit kann ich helfen?
        </h1>
        <div className="w-full max-w-5xl">{composer}</div>
      </div>
      </DropZone>
    );
  }

  return (
    <DropZone onFiles={(files) => void handleAttach(files)}>
    <div className="relative isolate flex h-full flex-col">
      <ChatBackgroundLayer />
      <div
        ref={scrollRef}
        className="min-h-0 flex-1 overflow-y-auto [scrollbar-gutter:stable]"
      >
        <div className="mx-auto flex w-full max-w-5xl flex-col gap-6 px-4 py-6">
          {messages.map((m, i) => (
            <Message
              key={i}
              role={m.role}
              content={m.content}
              timeline={m.timeline}
              toolResults={m.toolResults}
              figures={m.figures}
              sources={m.sources}
              streaming={m.streaming}
              attachments={m.attachments}
              waiting={m.waiting}
              failed={m.failed}
              onRetry={i === messages.length - 1 && !streaming ? retry : undefined}
              onChart={i === messages.length - 1 && !streaming ? chart : undefined}
            />
          ))}
        </div>
      </div>
      <div className="mx-auto w-full max-w-5xl shrink-0 px-4 pb-4 pt-2">
        {composer}
      </div>
      {stt.recording || stt.transcribing ? (
        <span className="sr-only" aria-live="polite">
          {stt.recording ? "Aufnahme läuft" : "Wird transkribiert"}
        </span>
      ) : null}
    </div>
    </DropZone>
  );
}
