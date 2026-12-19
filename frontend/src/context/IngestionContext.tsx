import {
  createContext,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { api } from "@/lib/api";

interface IngestionContextValue {
  isIngesting: boolean;
  /** Knowledge-IDs, die gerade verarbeitet werden */
  activeIds: string[];
}

const IngestionContext = createContext<IngestionContextValue>({
  isIngesting: false,
  activeIds: [],
});

export function IngestionProvider({ children }: { children: ReactNode }) {
  const [activeIds, setActiveIds] = useState<string[]>([]);

  useEffect(() => {
    let active = true;
    const check = async () => {
      try {
        const data = await api.get<{ knowledge_ids?: string[] }>(
          "/api/ingestion-status",
        );
        const ids = data.knowledge_ids ?? [];
        if (active)
          setActiveIds((old) =>
            old.join() === ids.join() ? old : ids,
          );
      } catch {
        if (active) setActiveIds((old) => (old.length ? [] : old));
      }
    };
    check();
    const interval = setInterval(check, 5000);
    return () => {
      active = false;
      clearInterval(interval);
    };
  }, []);

  return (
    <IngestionContext.Provider value={{ isIngesting: activeIds.length > 0, activeIds }}>
      {children}
    </IngestionContext.Provider>
  );
}

export function useIngestion(): IngestionContextValue {
  return useContext(IngestionContext);
}
