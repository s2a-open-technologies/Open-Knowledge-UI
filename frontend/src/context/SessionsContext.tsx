import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { api } from "@/lib/api";
import type { ChatSession } from "@/lib/types";

interface SessionsContextValue {
  sessions: ChatSession[];
  archived: ChatSession[];
  reload: () => Promise<ChatSession[]>;
  remove: (id: string) => Promise<void>;
  setArchived: (id: string, archived: boolean) => Promise<void>;
}

const SessionsContext = createContext<SessionsContextValue>({
  sessions: [],
  archived: [],
  reload: async () => [],
  remove: async () => {},
  setArchived: async () => {},
});

// Chat-Verlauf für Sidebar und Chat-Seite (die Sidebar steht auf jeder Seite).
export function SessionsProvider({ children }: { children: ReactNode }) {
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [archived, setArchivedList] = useState<ChatSession[]>([]);

  const reload = useCallback(async () => {
    try {
      const [data, old] = await Promise.all([
        api.get<ChatSession[]>("/api/sessions"),
        api.get<ChatSession[]>("/api/sessions?archived=true"),
      ]);
      setSessions(data);
      setArchivedList(old);
      return data;
    } catch (e) {
      console.error(e);
      return [];
    }
  }, []);

  const remove = useCallback(
    async (id: string) => {
      await api.del(`/api/sessions/${id}`);
      await reload();
    },
    [reload],
  );

  const setArchived = useCallback(
    async (id: string, value: boolean) => {
      await api.post(`/api/sessions/${id}/${value ? "archive" : "unarchive"}`, {});
      await reload();
    },
    [reload],
  );

  useEffect(() => {
    void reload();
  }, [reload]);

  return (
    <SessionsContext.Provider value={{ sessions, archived, reload, remove, setArchived }}>
      {children}
    </SessionsContext.Provider>
  );
}

export function useSessions(): SessionsContextValue {
  return useContext(SessionsContext);
}
