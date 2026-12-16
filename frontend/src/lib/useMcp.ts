import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { McpResponse } from "@/lib/mcp";

const OFF: McpResponse = { enabled: false, can_create: false, can_share: false, servers: [] };

/** MCP-Server des Nutzers (geteilter Zwischenspeicher für Menü, Chat und Seite). */
export function useMcp() {
  const query = useQuery({
    queryKey: ["mcp"],
    queryFn: () => api.get<McpResponse>("/api/mcp"),
  });
  return { ...(query.data ?? OFF), loading: query.isPending, refetch: query.refetch };
}
