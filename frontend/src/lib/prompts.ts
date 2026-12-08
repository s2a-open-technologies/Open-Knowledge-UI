import type { SkillItem } from "@/lib/skills";

export interface PromptItem {
  id: number;
  name: string;
  description: string;
  body: string;
  placeholders: string[];
  is_public: boolean;
  owner_id: number;
  owner: string | null;
  mine: boolean;
  updated_at: string | null;
}

export interface PromptsResponse {
  enabled: boolean;
  can_create: boolean;
  can_share: boolean;
  prompts: PromptItem[];
}

/** Suchtext nach dem "/" am Anfang des Eingabefelds (ohne Leerzeichen); sonst null. */
export function slashQuery(value: string): string | null {
  const m = /^\/([^\s]*)$/.exec(value);
  return m ? m[1] : null;
}

/** Eintrag im "/"-Menü: ein Prompt (wird eingefügt) oder ein Skill (wird für die Nachricht gewählt). */
export interface SlashItem {
  kind: "prompt" | "skill";
  id: number;
  name: string;
  description: string;
  /** Vorschau, wenn es keine Beschreibung gibt */
  preview: string;
  owner: string | null;
  mine: boolean;
  /** nur Prompts: der Text zum Einfügen */
  body?: string;
}

export function slashItems(prompts: PromptItem[], skills: SkillItem[]): SlashItem[] {
  return [
    ...skills.map((s) => ({
      kind: "skill" as const, id: s.id, name: s.name, description: s.description,
      preview: "Skill", owner: s.owner, mine: s.mine,
    })),
    ...prompts.map((p) => ({
      kind: "prompt" as const, id: p.id, name: p.name, description: p.description,
      preview: p.body.replace(/\s+/g, " "), owner: p.owner, mine: p.mine, body: p.body,
    })),
  ];
}

/** Einträge, deren Name oder Beschreibung den Suchtext enthalten; Namensanfang zuerst. */
export function filterPrompts<T extends { name: string; description: string }>(items: T[], query: string): T[] {
  const q = query.trim().toLowerCase();
  if (!q) return items;
  const starts: T[] = [];
  const contains: T[] = [];
  for (const p of items) {
    const name = p.name.toLowerCase();
    if (name.startsWith(q)) starts.push(p);
    else if (name.includes(q) || p.description.toLowerCase().includes(q)) contains.push(p);
  }
  return [...starts, ...contains];
}

const PLACEHOLDER = /\{\{[^{}\n]*\}\}/g;

/** Nächster Platzhalter `{{...}}` ab `from` (rundet nicht um): [Anfang, Ende) oder null. */
export function nextPlaceholder(text: string, from: number): [number, number] | null {
  PLACEHOLDER.lastIndex = from;
  const m = PLACEHOLDER.exec(text);
  return m ? [m.index, m.index + m[0].length] : null;
}
