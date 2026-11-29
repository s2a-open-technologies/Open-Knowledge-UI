import { useEffect, useState } from "react";
import { toast } from "sonner";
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
import { SettingRow, SettingsSection } from "@/components/SettingsSection";
import { Switch } from "@/components/ui/switch";
import { api, errorMessage } from "@/lib/api";
import type {
  ModelEntry,
  ProfileConfig,
  RetrievalProfile,
} from "@/lib/types";

const CHAT_MODEL = "__chat__";

interface Defaults {
  config: ProfileConfig;
  prompt: string;
}

interface ProfileDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  // Ohne Wert: neues Profil mit den Standardwerten.
  profile: RetrievalProfile | null;
  defaults: Defaults | null;
  models: ModelEntry[];
  onSaved: () => void;
}

function Num({
  id,
  label,
  hint,
  value,
  onChange,
  step,
}: {
  id: string;
  label: string;
  hint?: string;
  value: number | "" | null;
  onChange: (v: number | "") => void;
  step?: string;
}) {
  return (
    <div className="space-y-1">
      <Label htmlFor={id} className="text-xs">
        {label}
      </Label>
      <Input
        id={id}
        type="number"
        step={step ?? "1"}
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value === "" ? "" : Number(e.target.value))}
        placeholder={hint}
      />
    </div>
  );
}

export function ProfileDialog({
  open,
  onOpenChange,
  profile,
  defaults,
  models,
  onSaved,
}: ProfileDialogProps) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [cfg, setCfg] = useState<ProfileConfig | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open || !defaults) return;
    setName(profile?.name ?? "");
    setDescription(profile?.description ?? "");
    setCfg(structuredClone(profile?.config ?? defaults.config));
  }, [open, profile, defaults]);

  if (!cfg || !defaults) {
    return null;
  }

  const dw = Number(cfg.search.dense_weight) || 0;
  const sw = Number(cfg.search.sparse_weight) || 0;
  const densePct = dw + sw > 0 ? Math.round((dw / (dw + sw)) * 20) * 5 : 50;

  const patch = <K extends keyof ProfileConfig>(key: K, value: Partial<ProfileConfig[K]>) =>
    setCfg((c) =>
      c ? { ...c, [key]: { ...(c[key] as object), ...(value as object) } } : c,
    );

  const save = async () => {
    // Leere optionale Zahlenfelder bedeuten "aus".
    const body: ProfileConfig = structuredClone(cfg);
    if (body.search.dense_min_score === "") body.search.dense_min_score = null;
    if (body.rerank.min_score === "") body.rerank.min_score = null;
    setBusy(true);
    try {
      if (profile) {
        await api.patch(`/api/retrieval/profiles/${profile.id}`, {
          name,
          description,
          config: body,
        });
      } else {
        await api.post("/api/retrieval/profiles", { name, description, config: body });
      }
      toast.success("Profil gespeichert");
      onSaved();
      onOpenChange(false);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const qe = cfg.query_enhancement;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>{profile ? "Profil bearbeiten" : "Neues Profil"}</DialogTitle>
          <DialogDescription>
            Steuert, wie aus einem Knowledge die passenden Textstellen geholt werden.
            Änderungen wirken sofort, ein erneutes Einlesen ist nicht nötig.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <Label htmlFor="p-name">Name</Label>
              <Input id="p-name" value={name} onChange={(e) => setName(e.target.value)} />
            </div>
            <div className="space-y-1">
              <Label htmlFor="p-desc">Beschreibung</Label>
              <Input
                id="p-desc"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </div>
          </div>

          <SettingsSection
            title="Suche"
            hint="Hybrid kombiniert semantische (Dense) und Stichwort-Suche (BM25). Die Gewichte steuern, welche mehr zählt."
          >
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="space-y-1">
                <Label className="text-xs">Modus</Label>
                <Select
                  value={cfg.search.mode}
                  onValueChange={(v) => patch("search", { mode: v as ProfileConfig["search"]["mode"] })}
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="hybrid">Hybrid</SelectItem>
                    <SelectItem value="dense">Nur semantisch</SelectItem>
                    <SelectItem value="sparse">Nur Stichwörter</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <Label className="text-xs">Fusion (nur Hybrid)</Label>
                <Select
                  value={cfg.search.fusion}
                  onValueChange={(v) => patch("search", { fusion: v as ProfileConfig["search"]["fusion"] })}
                  disabled={cfg.search.mode !== "hybrid"}
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="rrf">RRF (Rangfolge)</SelectItem>
                    <SelectItem value="dbsf">DBSF (Score-basiert)</SelectItem>
                  </SelectContent>
                </Select>
                <p className="text-xs text-muted-foreground">
                  {cfg.search.fusion === "dbsf"
                    ? "DBSF normalisiert die Scores beider Suchen und addiert sie. Ein sehr starker Treffer zählt dadurch mehr, kann aber bei wenigen Ergebnissen von Ausreißern verzerrt werden."
                    : "RRF mischt nur nach Platz in den beiden Trefferlisten, die Score-Werte spielen keine Rolle. Robust und der empfohlene Standard."}
                </p>
              </div>
              <Num
                id="p-cand"
                label="Kandidaten je Suche"
                value={cfg.search.candidates}
                onChange={(v) => patch("search", { candidates: v })}
              />
              <div className="space-y-1.5 sm:col-span-full">
                <Label htmlFor="p-balance" className="text-xs">
                  Gewichtung (nur Hybrid)
                </Label>
                <div className="flex items-center gap-3">
                  <span className="w-28 shrink-0 text-right text-sm tabular-nums">
                    Semantisch {densePct}&nbsp;%
                  </span>
                  <input
                    id="p-balance"
                    type="range"
                    min={0}
                    max={100}
                    step={5}
                    value={densePct}
                    disabled={cfg.search.mode !== "hybrid"}
                    onChange={(e) => {
                      // Links hoch = rechts runter: beide Anteile ergeben immer 100 %.
                      const p = Number(e.target.value);
                      patch("search", { dense_weight: p / 50, sparse_weight: (100 - p) / 50 });
                    }}
                    className="h-2 min-w-0 flex-1 cursor-pointer accent-primary disabled:cursor-not-allowed disabled:opacity-50"
                  />
                  <span className="w-28 shrink-0 text-sm tabular-nums">
                    {100 - densePct}&nbsp;% Stichwörter
                  </span>
                </div>
                <p className="text-xs text-muted-foreground">
                  Mitte (50 / 50) gewichtet beide gleich. Mehr Stichwörter hilft bei Namen, Nummern und
                  Fachbegriffen, mehr Bedeutung bei umschriebenen Fragen.
                </p>
              </div>
              <Num
                id="p-dmin"
                label="Mindest-Ähnlichkeit (semantisch)"
                hint="leer = aus"
                step="0.05"
                value={cfg.search.dense_min_score}
                onChange={(v) => patch("search", { dense_min_score: v })}
              />
            </div>
          </SettingsSection>

          <SettingsSection
            title="Query-Enhancement"
            hint="Ein LLM erzeugt zusätzliche Suchfragen. Mit allen wird gesucht, die besten Treffer gehen an das Chat-Modell. Kostet einen LLM-Aufruf pro Suche."
          >
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="space-y-1">
                <Label className="text-xs">Modus</Label>
                <Select
                  value={qe.mode}
                  onValueChange={(v) => patch("query_enhancement", { mode: v as typeof qe.mode })}
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="off">Aus</SelectItem>
                    <SelectItem value="multi_query">Mehrere Suchfragen</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <Num
                id="p-nq"
                label="Anzahl Fragen"
                value={qe.n_queries}
                onChange={(v) => patch("query_enhancement", { n_queries: v })}
              />
              <Num
                id="p-qt"
                label="Temperatur"
                step="0.1"
                value={qe.temperature}
                onChange={(v) => patch("query_enhancement", { temperature: v })}
              />
              <div className="space-y-1 sm:col-span-2">
                <Label className="text-xs">Helfer-Modell</Label>
                <Select
                  value={qe.model_ref ?? CHAT_MODEL}
                  onValueChange={(v) =>
                    patch("query_enhancement", { model_ref: v === CHAT_MODEL ? null : v })
                  }
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value={CHAT_MODEL}>Das gerade chattende Modell</SelectItem>
                    {models.map((m) => (
                      <SelectItem key={m.ref} value={m.ref}>
                        {m.name} ({m.connection_name})
                        {m.visible ? "" : " · im Chat ausgeblendet"}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <Num
                id="p-qto"
                label="Timeout (Sekunden)"
                value={qe.timeout_s}
                onChange={(v) => patch("query_enhancement", { timeout_s: v })}
              />
            </div>
            <SettingRow id="p-orig" label="Originalfrage zusätzlich suchen">
              <Switch
                id="p-orig"
                checked={qe.include_original}
                onCheckedChange={(v) => patch("query_enhancement", { include_original: v })}
              />
            </SettingRow>
            <div className="space-y-1">
              <PromptField
                id="p-prompt"
                label={
                  <>
                    Prompt (Platzhalter: <code>{"{frage}"}</code>, <code>{"{anzahl}"}</code>)
                  </>
                }
                value={qe.prompt}
                onChange={(v) => patch("query_enhancement", { prompt: v })}
                rows={8}
                action={
                  <Button
                    type="button"
                    variant="ghost"
                    size="xs"
                    onClick={() => patch("query_enhancement", { prompt: defaults.prompt })}
                  >
                    Standard-Prompt
                  </Button>
                }
              />
              <p className="text-xs text-muted-foreground">
                Das Helfer-LLM läuft ohne Thinking und ohne Begrenzung der Ausgabelänge.
              </p>
            </div>
          </SettingsSection>

          <SettingsSection
            title="Reranking"
            hint="Ein Cross-Encoder sortiert die besten Kandidaten gegen die Originalfrage neu. Meist der größte Qualitätsgewinn, kostet etwas Rechenzeit. Das Modell wird zentral unter „Einlesen & Modelle“ gewählt."
          >
            <SettingRow id="p-rr" label="Reranking aktiv">
              <Switch
                id="p-rr"
                checked={cfg.rerank.enabled}
                onCheckedChange={(v) => patch("rerank", { enabled: v })}
              />
            </SettingRow>
            <div className="grid gap-3 sm:grid-cols-2">
              <Num
                id="p-rrc"
                label="Kandidaten"
                value={cfg.rerank.candidates}
                onChange={(v) => patch("rerank", { candidates: v })}
              />
              <Num
                id="p-rrm"
                label="Mindest-Score"
                hint="leer = aus"
                step="0.1"
                value={cfg.rerank.min_score}
                onChange={(v) => patch("rerank", { min_score: v })}
              />
            </div>
          </SettingsSection>

          <SettingsSection
            title="Ergebnis"
            hint="Kontext-Erweiterung braucht Dokumente, die mit dieser Version eingelesen wurden (Chunk-Reihenfolge)."
          >
            <div className="grid gap-3 sm:grid-cols-3">
              <Num
                id="p-k"
                label="Treffer an das LLM"
                value={cfg.final_k}
                onChange={(v) => setCfg((c) => (c ? { ...c, final_k: v } : c))}
              />
              <Num
                id="p-nb"
                label="Nachbar-Chunks (je Seite)"
                value={cfg.neighbors}
                onChange={(v) => setCfg((c) => (c ? { ...c, neighbors: v } : c))}
              />
              <Num
                id="p-lm"
                label="MMR-Lambda (0 = vielfältig, 1 = relevant)"
                step="0.1"
                value={cfg.mmr.lambda_mult}
                onChange={(v) => patch("mmr", { lambda_mult: v })}
              />
            </div>
            <SettingRow id="p-mmr" label="MMR (Doppelte Treffer vermeiden)">
              <Switch
                id="p-mmr"
                checked={cfg.mmr.enabled}
                onCheckedChange={(v) => patch("mmr", { enabled: v })}
              />
            </SettingRow>
          </SettingsSection>
        </div>

        <DialogFooter>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>
            Abbrechen
          </Button>
          <Button onClick={save} disabled={busy || !name.trim()}>
            Speichern
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
