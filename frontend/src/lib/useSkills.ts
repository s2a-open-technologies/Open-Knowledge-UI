import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { SkillsResponse } from "@/lib/skills";

const OFF: SkillsResponse = {
  enabled: false,
  can_create: false,
  can_share: false,
  can_scripts: false,
  scripts_enabled: false,
  skills: [],
};

/** Skills des Nutzers (geteilter Zwischenspeicher für Menü, Chat und Seite). */
export function useSkills() {
  const query = useQuery({
    queryKey: ["skills"],
    queryFn: () => api.get<SkillsResponse>("/api/skills"),
  });
  return { ...(query.data ?? OFF), loading: query.isPending, refetch: query.refetch };
}
