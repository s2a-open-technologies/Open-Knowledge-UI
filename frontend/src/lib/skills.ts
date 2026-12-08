export interface SkillFileInfo {
  path: string;
  kind: "doc" | "script";
  size: number;
}

export interface SkillItem {
  id: number;
  name: string;
  description: string;
  is_public: boolean;
  owner_id: number;
  owner: string | null;
  mine: boolean;
  version: number;
  has_scripts: boolean;
  files: SkillFileInfo[];
  /** nur in der Einzelabfrage */
  instructions?: string | null;
  updated_at: string | null;
}

export interface SkillsResponse {
  enabled: boolean;
  can_create: boolean;
  can_share: boolean;
  can_scripts: boolean;
  scripts_enabled: boolean;
  skills: SkillItem[];
}
