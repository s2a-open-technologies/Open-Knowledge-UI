import { useCallback, useEffect, useRef, useState, type MutableRefObject } from "react";
import { toast } from "sonner";
import { ATTACH_ACCEPT } from "@/components/chat/Composer";
import { addToStoredDraft } from "@/lib/chatDraft";
import { api, errorMessage } from "@/lib/api";
import type { ChatAttachment } from "@/lib/types";
import { uid } from "@/lib/utils";

const POLL_MS = 1500;

interface Options {
  sessionId: string | undefined;
  /** ``false`` sobald die Seite verlassen wurde (Polling stoppt, Uploads landen im Entwurf). */
  aliveRef: MutableRefObject<boolean>;
  /** Der erste Upload eines neuen Chats legt die Session an. */
  adoptSession: (id: string) => void;
  reloadSessions: () => Promise<unknown> | void;
}

/** Anhaenge des Chats: Upload, Polling bis „gelesen“ und der aktuelle Stand fuer wartende Sendevorgaenge. */
export function useAttachments({ sessionId, aliveRef, adoptSession, reloadSessions }: Options) {
  const [attachments, setAttachments] = useState<ChatAttachment[]>([]);
  // Aktueller Stand fuer wartende Sendevorgaenge (State in Closures waere veraltet)
  const attachmentsRef = useRef<ChatAttachment[]>([]);
  useEffect(() => {
    attachmentsRef.current = attachments;
  }, [attachments]);

  const patchAttachment = useCallback(
    (id: string, patch: Partial<ChatAttachment>) =>
      setAttachments((prev) => prev.map((a) => (a.id === id ? { ...a, ...patch } : a))),
    [],
  );

  const pollAttachment = useCallback(
    async (id: string) => {
      while (aliveRef.current) {
        await new Promise((r) => setTimeout(r, POLL_MS));
        try {
          const att = await api.get<{ status: string; error: string | null }>(
            `/api/chat/attachments/${id}`,
          );
          if (att.status === "ready") {
            patchAttachment(id, { status: "ready" });
            return;
          }
          if (att.status === "error") {
            patchAttachment(id, { status: "error", error: att.error });
            toast.error(att.error || "Anhang konnte nicht gelesen werden");
            return;
          }
        } catch (e) {
          patchAttachment(id, { status: "error", error: errorMessage(e) });
          return;
        }
      }
    },
    [aliveRef, patchAttachment],
  );

  const handleAttach = useCallback(
    async (files: File[]) => {
      const allowed = ATTACH_ACCEPT.split(",");
      let sid = sessionId ?? null;

      // Nacheinander: der erste Upload eines neuen Chats legt die Session an.
      for (const file of files) {
        const ext = `.${file.name.split(".").pop()?.toLowerCase() ?? ""}`;
        if (!allowed.includes(ext)) {
          toast.error(
            `„${file.name}“: Dateityp nicht unterstützt (PDF, DOCX, DOC, ODT, MD, Bilder). CSV/Excel bitte über Knowledge hochladen.`,
          );
          continue;
        }

        const localId = `local-${uid()}`;
        setAttachments((prev) => [...prev, { id: localId, filename: file.name, status: "uploading" }]);

        const form = new FormData();
        form.append("file", file);
        if (sid) form.append("session_id", sid);

        try {
          const res = await api.post<{
            id: string;
            session_id: string;
            status: "processing";
          }>("/api/chat/attachments", form);
          if (!sid) {
            sid = res.session_id;
            // Nur wenn der Nutzer noch im Chat ist; sonst wuerde der Upload ihn zurueckholen
            if (aliveRef.current) adoptSession(sid);
            else void reloadSessions();
          }
          patchAttachment(localId, { id: res.id, status: "processing" });
          if (!aliveRef.current) {
            // Die Seite wurde waehrend des Uploads verlassen: Datei im Entwurf vermerken,
            // damit sie beim Zurueckkehren wieder erscheint.
            addToStoredDraft(res.session_id, { id: res.id, filename: file.name, status: "processing" });
          }
          void pollAttachment(res.id);
        } catch (e) {
          patchAttachment(localId, { status: "error", error: errorMessage(e) });
          toast.error(errorMessage(e));
        }
      }
    },
    [sessionId, aliveRef, adoptSession, reloadSessions, patchAttachment, pollAttachment],
  );

  return { attachments, setAttachments, attachmentsRef, pollAttachment, handleAttach };
}
