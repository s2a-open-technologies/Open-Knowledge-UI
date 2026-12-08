import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { PromptsResponse } from "@/lib/prompts";

const OFF: PromptsResponse = { enabled: false, can_create: false, can_share: false, prompts: [] };

/** Gespeicherte Prompts des Nutzers (geteilter Zwischenspeicher für Menü, Chat und Seite). */
export function usePrompts() {
  const query = useQuery({
    queryKey: ["prompts"],
    queryFn: () => api.get<PromptsResponse>("/api/prompts"),
  });
  return { ...(query.data ?? OFF), loading: query.isPending, refetch: query.refetch };
}
