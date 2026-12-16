import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { PromptField } from "@/components/PromptField";
import { SettingRow } from "@/components/SettingsSection";
import { Switch } from "@/components/ui/switch";
import { api, errorMessage } from "@/lib/api";
import type { Knowledge, ModelEntry, ModelsResponse } from "@/lib/types";
import { toast } from "sonner";

const PARAM_FIELDS = [
  { key: "temperature", label: "Temperatur", hint: "0 – 2" },
  { key: "top_p", label: "Top P", hint: "0 – 1" },
  { key: "top_k", label: "Top K", hint: "ganze Zahl" },
  { key: "max_tokens", label: "Max. Tokens", hint: "leer = unbegrenzt" },
  { key: "num_ctx", label: "Kontext (num_ctx)", hint: "Ollama" },
] as const;

type OverrideGroup = "prompt" | "web" | "vision" | "params" | "knowledge";
const NO_OVERRIDES: Record<OverrideGroup, boolean> = {
  prompt: false,
  web: false,
  vision: false,
  params: false,
  knowledge: false,
};
const GROUP_FIELDS: Record<OverrideGroup, string[]> = {
  prompt: ["system_prompt"],
  web: ["web_search"],
  vision: ["vision"],
  params: ["params"],
  knowledge: ["knowledge_ids", "allow_extra_knowledge"],
};
const overrideFields = (own: Record<OverrideGroup, boolean>) =>
  (Object.keys(own) as OverrideGroup[]).filter((g) => own[g]).flatMap((g) => GROUP_FIELDS[g]);

/** Schalter "Eigener Wert" eines Bereichs bei verknüpften Klonen; aus = erbt vom Original. */
function InheritToggle({
  group,
  own,
  setOwn,
  parent,
  from,
}: {
  group: OverrideGroup;
  own: Record<OverrideGroup, boolean>;
  setOwn: (v: Record<OverrideGroup, boolean>) => void;
  parent: string;
  from?: string;
}) {
  return (
    <label className="flex items-center justify-between gap-3 rounded-lg bg-surface-muted px-3 py-1.5 text-xs text-white">
      <span>{own[group] ? "Eigener Wert" : `Erbt von „${from ?? parent}“`}</span>
      <Switch checked={own[group]} onCheckedChange={(v) => setOwn({ ...own, [group]: v })} aria-label="Eigener Wert" />
    </label>
  );
}

const THINKING = ["none", "low", "medium", "high", "xhigh"];
const DEFAULT_THINKING = "default";

interface ModelConfigDialogProps {
  model: ModelEntry | null;
  knowledge: Knowledge[];
  webSearchAvailable?: boolean;
  webSearchMasked?: boolean;
  paramDefaults?: ModelsResponse["param_defaults"];
  compaction?: ModelsResponse["compaction"];
  onOpenChange: (open: boolean) => void;
  onSaved: () => void;
}

export function ModelConfigDialog({
  model,
  knowledge,
  webSearchAvailable = false,
  webSearchMasked = false,
  paramDefaults,
  compaction,
  onOpenChange,
  onSaved,
}: ModelConfigDialogProps) {
  const [name, setName] = useState("");
  const [visible, setVisible] = useState(true);
  const [prompt, setPrompt] = useState("");
  const [webSearch, setWebSearch] = useState(false);
  const [vision, setVision] = useState(false);
  const [params, setParams] = useState<Record<string, string>>({});
  const [thinking, setThinking] = useState(DEFAULT_THINKING);
  const [knowledgeIds, setKnowledgeIds] = useState<string[]>([]);
  const [allowExtra, setAllowExtra] = useState(true);
  const [busy, setBusy] = useState(false);
  // Verknüpfter Klon: je Bereich "eigener Wert" (sonst erbt er vom Original)
  const [own, setOwn] = useState<Record<OverrideGroup, boolean>>(NO_OVERRIDES);
  const linked = model?.config?.linked ?? false;
  const parentName = model?.config?.parent_name ?? "Original";
  const inherits = (g: OverrideGroup) => linked && !own[g];
  // Eingabe-Budget = Kontext − Ausgabe; Compaction ab (100 − Luft) % davon
  const budgetInfo = (() => {
    const pick = (key: "num_ctx" | "max_tokens") => {
      const own = parseInt(params[key] ?? "", 10);
      if (Number.isFinite(own)) return own;
      const d = paramDefaults?.[key];
      return typeof d === "number" ? d : null;
    };
    const window = pick("num_ctx");
    if (!window || !compaction) return null;
    const out = pick("max_tokens") ?? Math.ceil((window * compaction.output_reserve_percent) / 100);
    const usable = window - out;
    return { window, out, usable, trigger: Math.floor((usable * (100 - compaction.headroom_percent)) / 100) };
  })();
  const defaultFor = (key: string, hint: string) => {
    const v = paramDefaults?.[key as keyof NonNullable<typeof paramDefaults>];
    if (v === undefined) return hint;
    return v === null || v === "" ? hint : `Standard: ${v}`;
  };

  useEffect(() => {
    if (!model) return;
    const cfg = model.config;
    setName(model.is_clone ? (cfg?.name ?? model.name) : (cfg?.name ?? ""));
    setVisible(cfg?.visible ?? true);
    setPrompt(cfg?.system_prompt ?? "");
    setWebSearch(cfg?.web_search ?? false);
    setVision(cfg?.vision ?? false);
    const p: Record<string, string> = {};
    for (const f of PARAM_FIELDS) {
      const v = cfg?.params?.[f.key];
      if (v !== undefined) p[f.key] = String(v);
    }
    setParams(p);
    setThinking(cfg?.params?.thinking ?? DEFAULT_THINKING);
    setKnowledgeIds(cfg?.knowledge_ids ?? []);
    setAllowExtra(cfg?.allow_extra_knowledge ?? true);
    const set = new Set(cfg?.overrides ?? []);
    setOwn({
      prompt: set.has("system_prompt"),
      web: set.has("web_search"),
      vision: set.has("vision"),
      params: set.has("params"),
      knowledge: set.has("knowledge_ids") || set.has("allow_extra_knowledge"),
    });
  }, [model]);

  const save = async () => {
    if (!model) return;
    setBusy(true);
    try {
      await api.put("/api/models/config", {
        ref: model.ref,
        name,
        visible,
        system_prompt: prompt,
        web_search: webSearch && webSearchAvailable,
        vision,
        params: {
          ...params,
          thinking: thinking === DEFAULT_THINKING ? "" : thinking,
        },
        knowledge_ids: knowledgeIds,
        allow_extra_knowledge: allowExtra,
        ...(linked ? { overrides: overrideFields(own) } : {}),
      });
      toast.success("Modell gespeichert");
      onSaved();
      onOpenChange(false);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const toggleKnowledge = (id: string, on: boolean) =>
    setKnowledgeIds((prev) =>
      on ? [...new Set([...prev, id])] : prev.filter((x) => x !== id),
    );

  return (
    <Dialog open={model !== null} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>
            {linked ? "Verknüpften Klon konfigurieren" : model?.is_clone ? "Klon konfigurieren" : "Modell konfigurieren"}
          </DialogTitle>
          <DialogDescription>
            {model?.model_id} · {model?.connection_name}
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-6">
          <div className="space-y-2">
            <Label htmlFor="mc-name">{model?.is_clone ? "Name" : "Anzeigename (Alias)"}</Label>
            <Input
              id="mc-name"
              value={name}
              placeholder={model?.is_clone ? undefined : model?.model_id}
              onChange={(e) => setName(e.target.value)}
            />
            {!model?.is_clone ? (
              <p className="text-xs text-muted-foreground">
                So heißt das Modell im Chat. Leer lassen für die Original-ID.
              </p>
            ) : null}
          </div>

          <SettingRow id="mc-visible" label="Im Chat sichtbar" hint="Ausblenden z. B. für Embedding-Modelle.">
            <Switch id="mc-visible" checked={visible} onCheckedChange={setVisible} />
          </SettingRow>

          {linked ? (
            <p className="rounded-lg border border-border-base bg-surface px-3 py-2 text-xs text-muted-foreground">
              Verknüpfter Klon von „{parentName}“: Bereiche mit „Erbt von …“ folgen Änderungen am Original. Mit „Eigener
              Wert“ überschreibst du sie nur für diesen Klon.
            </p>
          ) : null}

          <fieldset disabled={inherits("prompt")} className="min-w-0 space-y-2 border-0 p-0">
            {linked ? (
              <InheritToggle group="prompt" own={own} setOwn={setOwn} parent={parentName} from={model?.config?.inherited_from?.system_prompt} />
            ) : null}
          <div className="space-y-1">
            <PromptField id="mc-prompt" label="Prompt" value={prompt} onChange={setPrompt} rows={8} />
            <p className="text-xs text-muted-foreground">
              Wird an die Standard-Anweisungen (Seite Modelle) angehängt, z. B. für die Brand Voice dieses Modells.
              Die Regeln für Werkzeuge und Quellen sind fest eingebaut.
            </p>
          </div>
          </fieldset>

          <section className="space-y-2">
            <h3 className="text-sm font-semibold">Werkzeuge</h3>
            {linked ? (
              <InheritToggle group="web" own={own} setOwn={setOwn} parent={parentName} from={model?.config?.inherited_from?.web_search} />
            ) : null}
            <fieldset disabled={inherits("web")} className="min-w-0 border-0 p-0">
            <SettingRow id="mc-web" label="Websuche (SearXNG)" hint={<>{webSearchAvailable
                    ? webSearchMasked
                      ? "Das Modell darf im Web recherchieren. Suchanfragen werden vorher durch den PII-Filter maskiert."
                      : "Das Modell darf im Web recherchieren. Achtung: Ohne PII-Filter gehen Suchanfragen unmaskiert an SearXNG und die Suchmaschinen."
                    : "Nicht verfügbar: Dafür muss SearXNG unter Administration › Tools eingerichtet sein, dazu ein PII-Filter oder die Freigabe „Auch ohne PII-Filter erlauben“."}</>}>
              <Switch
                id="mc-web"
                checked={webSearch && webSearchAvailable}
                disabled={!webSearchAvailable}
                onCheckedChange={setWebSearch}
              />
            </SettingRow>
            </fieldset>
            {linked ? (
              <InheritToggle group="vision" own={own} setOwn={setOwn} parent={parentName} from={model?.config?.inherited_from?.vision} />
            ) : null}
            <fieldset disabled={inherits("vision")} className="min-w-0 border-0 p-0">
            <SettingRow id="mc-vision" label="Versteht Bilder" hint={<>Im Chat angehängte Bilder sieht das Modell selbst (zusätzlich zum gelesenen Text, der sie durchsuchbar macht).
                  Achtung: Der PII-Filter kann Bilder nicht schwärzen, sie gehen unverändert an dieses Modell. Nur einschalten, wenn das
                  Modell Bilder versteht und dafür vertrauenswürdig ist.</>}>
              <Switch id="mc-vision" checked={vision} onCheckedChange={setVision} />
            </SettingRow>
            </fieldset>
          </section>

          <section className="space-y-2">
            <h3 className="text-sm font-semibold">Parameter</h3>
            <p className="text-xs text-muted-foreground">
              Leere Felder verwenden den Standardwert (grau angezeigt).
            </p>
            {linked ? (
              <InheritToggle group="params" own={own} setOwn={setOwn} parent={parentName} from={model?.config?.inherited_from?.params} />
            ) : null}
            <fieldset disabled={inherits("params")} className="min-w-0 border-0 p-0">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {PARAM_FIELDS.map((f) => (
                <div key={f.key} className="space-y-1">
                  <Label htmlFor={`mc-${f.key}`} className="text-xs">
                    {f.label}
                  </Label>
                  <Input
                    id={`mc-${f.key}`}
                    inputMode="decimal"
                    value={params[f.key] ?? ""}
                    onChange={(e) =>
                      setParams((prev) => ({ ...prev, [f.key]: e.target.value }))
                    }
                    placeholder={defaultFor(f.key, f.hint)}
                  />
                </div>
              ))}
              {budgetInfo ? (
                <p
                  className={`text-xs sm:col-span-2 ${budgetInfo.usable < 1024 ? "text-destructive" : "text-muted-foreground"}`}
                >
                  {budgetInfo.usable < 1024
                    ? `Eingabe-Budget nur ${budgetInfo.usable} Token (Kontext ${budgetInfo.window} − Ausgabe ${budgetInfo.out}): zu klein, die Compaction ist für dieses Modell aus.`
                    : `Eingabe-Budget ${budgetInfo.usable} Token (Kontext ${budgetInfo.window} − Ausgabe ${budgetInfo.out})${compaction?.enabled ? `, Compaction ab ${budgetInfo.trigger} Token.` : ", Compaction ist abgeschaltet."}`}
                </p>
              ) : null}
              <div className="space-y-1">
                <Label className="text-xs">Thinking</Label>
                <Select value={thinking} onValueChange={setThinking}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value={DEFAULT_THINKING}>
                      Standard{paramDefaults?.thinking ? ` (${paramDefaults.thinking})` : ""}
                    </SelectItem>
                    {THINKING.map((t) => (
                      <SelectItem key={t} value={t}>
                        {t}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </div>
            </fieldset>
          </section>

          <section className="space-y-2">
            <h3 className="text-sm font-semibold">Knowledge</h3>
            <p className="text-xs text-muted-foreground">
              Dieses Wissen durchsucht das Modell immer. Ohne Auswahl gilt die Auswahl im Chat.
            </p>
            {linked ? (
              <InheritToggle group="knowledge" own={own} setOwn={setOwn} parent={parentName} from={model?.config?.inherited_from?.knowledge_ids} />
            ) : null}
            <fieldset disabled={inherits("knowledge")} className="min-w-0 space-y-2 border-0 p-0">
            {knowledgeIds.length > 0 ? (
              <label className="flex items-center justify-between gap-3 rounded-lg border border-border-base px-3 py-2 text-sm">
                <span>
                  Nutzer dürfen zusätzliches eigenes Knowledge wählen
                  <span className="block text-xs text-muted-foreground">
                    Aus: Das Modell durchsucht nur das Wissen oben (z. B. für einen kuratierten Fach-Assistenten).
                  </span>
                </span>
                <Switch checked={allowExtra} onCheckedChange={setAllowExtra} />
              </label>
            ) : null}
            {knowledge.length === 0 ? (
              <p className="text-sm text-muted-foreground">Kein Knowledge vorhanden.</p>
            ) : (
              <div className="max-h-44 space-y-1 overflow-y-auto rounded-lg border border-border-base p-2">
                {knowledge.map((k) => (
                  <label
                    key={k.id}
                    className="flex cursor-pointer items-center gap-2 rounded px-2 py-1.5 text-sm hover:bg-hover"
                  >
                    <input
                      type="checkbox"
                      className="size-4"
                      checked={knowledgeIds.includes(k.id)}
                      onChange={(e) => toggleKnowledge(k.id, e.target.checked)}
                    />
                    <span className="truncate">{k.name}</span>
                  </label>
                ))}
              </div>
            )}
            </fieldset>
          </section>
        </div>

        <DialogFooter>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>
            Abbrechen
          </Button>
          <Button onClick={save} disabled={busy || (model?.is_clone && !name.trim())}>
            Speichern
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
