import { useCallback, useEffect, useState } from "react";
import { Loader2, Mic, Play, Search, ShieldCheck } from "lucide-react";
import type { ReactNode } from "react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/ui/field";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { SettingRow } from "@/components/SettingsSection";
import { Switch } from "@/components/ui/switch";
import { CompactionCard } from "@/components/CompactionCard";
import { ToolWorkerCard } from "@/components/ToolWorkerCard";
import { api, errorMessage } from "@/lib/api";

interface ToolsOverview {
  stt: { base_url: string; model: string; mode: string; enabled: boolean; has_key: boolean };
  search: {
    provider: SearchProvider;
    url: string;
    categories: string;
    allow_unmasked: boolean;
    has_brave_key: boolean;
    has_tavily_key: boolean;
  };
  pii: { url: string; enabled: boolean; has_key: boolean; timeout_s?: number; max_chars?: number };
  library?: { prompts_enabled: boolean; skills_enabled: boolean; skill_scripts_enabled: boolean; mcp_enabled: boolean };
  web_search_available: boolean;
  web_search_masked: boolean;
}

type Kind = "stt" | "search" | "pii";

type SearchProvider = "searxng" | "brave" | "tavily";

const PROVIDER_LABELS: Record<SearchProvider, string> = {
  searxng: "SearXNG (selbst betrieben)",
  brave: "Brave Search",
  tavily: "Tavily",
};

const EMPTY_SEARCH = {
  provider: "searxng" as SearchProvider,
  url: "",
  categories: "general",
  allow_unmasked: false,
  brave_api_key: "",
  tavily_api_key: "",
  clear_brave_key: false,
  clear_tavily_key: false,
};

function ToolCard({
  icon,
  title,
  hint,
  badge,
  onTest,
  testing,
  children,
}: {
  icon: ReactNode;
  title: string;
  hint: string;
  badge?: ReactNode;
  onTest: () => void;
  testing: boolean;
  children: ReactNode;
}) {
  return (
    <Card>
      <CardContent className="space-y-3 p-4">
        <div className="flex items-start justify-between gap-2">
          <div>
            <h2 className="flex items-center gap-2 font-semibold">
              {icon}
              {title}
            </h2>
            <p className="text-sm text-muted-foreground">{hint}</p>
          </div>
          {badge}
        </div>
        <div className="grid gap-3 sm:grid-cols-2">{children}</div>
        <Button variant="outline" size="sm" onClick={onTest} disabled={testing}>
          {testing ? <Loader2 className="size-4 animate-spin" /> : <Play className="size-4" />}
          Testen
        </Button>
      </CardContent>
    </Card>
  );
}

export function AdminToolsPage() {
  const [data, setData] = useState<ToolsOverview | null>(null);
  const [stt, setStt] = useState({ base_url: "", model: "", mode: "auto", enabled: true, api_key: "" });
  const [search, setSearch] = useState(EMPTY_SEARCH);
  const [pii, setPii] = useState({ url: "", enabled: true, api_key: "", timeout_s: 10, max_chars: 12000 });
  const [library, setLibrary] = useState({ prompts_enabled: true, skills_enabled: true, skill_scripts_enabled: false, mcp_enabled: false });
  const [testing, setTesting] = useState<Kind | null>(null);
  const [saving, setSaving] = useState(false);

  const apply = (d: ToolsOverview) => {
    setData(d);
    setStt({ base_url: d.stt.base_url, model: d.stt.model, mode: d.stt.mode || "auto", enabled: d.stt.enabled ?? true, api_key: "" });
    setSearch({
      ...EMPTY_SEARCH,
      provider: d.search.provider ?? "searxng",
      url: d.search.url,
      categories: d.search.categories,
      allow_unmasked: d.search.allow_unmasked,
    });
    setLibrary({
      prompts_enabled: d.library?.prompts_enabled ?? true,
      skills_enabled: d.library?.skills_enabled ?? true,
      skill_scripts_enabled: d.library?.skill_scripts_enabled ?? false,
      mcp_enabled: d.library?.mcp_enabled ?? false,
    });
    setPii({ url: d.pii.url, enabled: d.pii.enabled, api_key: "", timeout_s: d.pii.timeout_s ?? 10, max_chars: d.pii.max_chars ?? 12000 });
  };

  const load = useCallback(async () => {
    try {
      apply(await api.get<ToolsOverview>("/api/admin/tools"));
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const save = async () => {
    setSaving(true);
    try {
      apply(await api.put<ToolsOverview>("/api/admin/tools", { stt, search, pii, library }));
      toast.success("Gespeichert");
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  const test = async (kind: Kind) => {
    const values = kind === "stt" ? stt : kind === "search" ? search : pii;
    setTesting(kind);
    try {
      const r = await api.post<{ message?: string; details?: string }>("/api/admin/tools/test", {
        kind,
        values,
      });
      toast.success((r.message || "Test erfolgreich") + (r.details ? ` – ${r.details}` : ""));
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setTesting(null);
    }
  };

  const keyed = search.provider === "searxng" ? null : search.provider;
  const hasKey = keyed === "brave" ? data?.search.has_brave_key : data?.search.has_tavily_key;
  const clearKey = keyed === "brave" ? search.clear_brave_key : search.clear_tavily_key;

  if (!data) return <div className="p-6 text-sm text-muted-foreground">Lädt …</div>;

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-5xl space-y-6 p-6">
        <div>
          <h1 className="text-xl font-semibold">Tools</h1>
          <p className="text-sm text-muted-foreground">
            Zusatzdienste für Spracheingabe und Websuche sowie die automatische Compaction des Chat-Kontexts. Die Websuche schaltest du je Modell
            zu (Modelle › Konfigurieren). Sie läuft mit aktivem PII-Filter maskiert, ohne Filter nur mit deiner ausdrücklichen Freigabe.
          </p>
        </div>

        <ToolCard
          icon={<Mic className="size-4" />}
          title="Spracheingabe"
          hint="Speech-to-Text für den Mikrofon-Knopf im Chat. Parakeet schreibt live ins Feld; Whisper und jeder andere OpenAI-kompatible Dienst (vLLM, speaches, OpenAI, Groq …) funktionieren über Aufnehmen & senden."
          badge={
            <Badge variant={data.stt.base_url && data.stt.enabled ? "secondary" : "outline"}>
              {data.stt.base_url && data.stt.enabled ? "aktiv" : "aus"}
            </Badge>
          }
          onTest={() => void test("stt")}
          testing={testing === "stt"}
        >
          <SettingRow label="Spracheingabe anbieten" hint={<>Aus: Der Mikrofon-Knopf verschwindet im Chat, der Server nimmt keine Aufnahmen mehr an.</>} className="sm:col-span-2">
            <Switch
              checked={stt.enabled}
              onCheckedChange={(v) => setStt({ ...stt, enabled: v })}
            />
          </SettingRow>
          <Field label="Adresse (Base-URL)">
            <Input
              value={stt.base_url}
              onChange={(e) => setStt({ ...stt, base_url: e.target.value })}
              placeholder="http://parakeet:5001/v1 oder http://whisper:8000/v1"
            />
          </Field>
          <Field label="Modell">
            <Input
              value={stt.model}
              onChange={(e) => setStt({ ...stt, model: e.target.value })}
              placeholder="nemo-parakeet-tdt-0.6b-v3 oder whisper-large-v3"
            />
          </Field>
          <Field
            label="Betriebsart"
            hint="Automatisch: Live-Streaming, wenn der Dienst es anbietet, sonst Aufnehmen & senden."
          >
            <Select value={stt.mode} onValueChange={(v) => setStt({ ...stt, mode: v })}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="auto">Automatisch</SelectItem>
                <SelectItem value="stream">Live-Streaming (Parakeet)</SelectItem>
                <SelectItem value="upload">Aufnehmen & senden (Whisper & Co.)</SelectItem>
              </SelectContent>
            </Select>
          </Field>
          <Field
            label="API-Key"
            hint={data.stt.has_key ? "Ein Key ist gespeichert. Leer lassen, um ihn zu behalten." : undefined}
          >
            <Input
              type="password"
              value={stt.api_key}
              onChange={(e) => setStt({ ...stt, api_key: e.target.value })}
              placeholder={data.stt.has_key ? "••••••••" : "optional"}
            />
          </Field>
        </ToolCard>

        <ToolCard
          icon={<ShieldCheck className="size-4" />}
          title="PII-Filter"
          hint="Maskiert personenbezogene Daten in Anfragen, bevor sie das System verlassen. Jeder Dienst mit der unten beschriebenen Schnittstelle funktioniert (entityguard ist ein Beispiel)."
          badge={
            <Badge variant={data.pii.url && data.pii.enabled ? "secondary" : "outline"}>
              {data.pii.url && data.pii.enabled ? "aktiv" : "aus"}
            </Badge>
          }
          onTest={() => void test("pii")}
          testing={testing === "pii"}
        >
          <Field label="Adresse (vollständiger Endpoint)">
            <Input
              value={pii.url}
              onChange={(e) => setPii({ ...pii, url: e.target.value })}
              placeholder="http://entityguard:9500/api/v1/sanitize"
            />
          </Field>
          <Field
            label="API-Key"
            hint={data.pii.has_key ? "Ein Key ist gespeichert. Leer lassen, um ihn zu behalten." : undefined}
          >
            <Input
              type="password"
              value={pii.api_key}
              onChange={(e) => setPii({ ...pii, api_key: e.target.value })}
              placeholder={data.pii.has_key ? "••••••••" : "optional"}
            />
          </Field>
          <SettingRow label="PII-Filter verwenden" hint={<>Aus: Nachrichten gehen ungefiltert ans Modell; die Websuche braucht dann die Freigabe „Auch ohne PII-Filter erlauben“.</>} className="sm:col-span-2">
            <Switch
              checked={pii.enabled}
              onCheckedChange={(v) => setPii({ ...pii, enabled: v })}
            />
          </SettingRow>
          <div className="space-y-1">
            <Label className="text-xs">Zeitlimit (Sekunden)</Label>
            <Input
              type="number"
              min={2}
              max={120}
              value={pii.timeout_s}
              onChange={(e) => setPii({ ...pii, timeout_s: Number(e.target.value) })}
            />
            <p className="text-xs text-muted-foreground">
              Grundwert je Aufruf, wächst mit der Textlänge; ein zweiter Versuch bekommt das doppelte Limit.
            </p>
          </div>
          <div className="space-y-1">
            <Label className="text-xs">Höchstlänge je Aufruf (Zeichen)</Label>
            <Input
              type="number"
              min={2000}
              max={100000}
              value={pii.max_chars}
              onChange={(e) => setPii({ ...pii, max_chars: Number(e.target.value) })}
            />
            <p className="text-xs text-muted-foreground">
              Längere Texte (langer Verlauf, große Ergebnisse) gehen in Stücken an den Filter. Sehr große Texte können
              manche Filter überlasten.
            </p>
          </div>
          <details className="rounded-lg border border-border-base px-3 py-2 text-xs text-muted-foreground sm:col-span-2">
            <summary className="cursor-pointer text-sm font-medium text-foreground">
              Anforderungen an den Dienst
            </summary>
            <div className="mt-2 space-y-2">
              <p>
                Die App sendet <code>POST &lt;Adresse&gt;</code> mit JSON und erwartet <code>200</code> mit dem
                maskierten Text und, für das Zurückübersetzen der Antwort, einem Mapping. Optional kommt der Key als
                <code> Authorization: Bearer …</code>.
              </p>
              <pre className="overflow-x-auto rounded bg-surface-muted p-2 text-white">{`Anfrage:  {"text": "Schreibe Max Mustermann"}
Antwort:  {"filtered": "Schreibe [NAME_1]",
           "mapping": {"[NAME_1]": "Max Mustermann"}}`}</pre>
              <p>
                Platzhalter müssen im Text eindeutig sein. Ein Dienst ohne <code>mapping</code> funktioniert für die
                Websuche, die Antworten des Modells lassen sich dann aber nicht zurückübersetzen. Nicht-200 gilt als
                Fehler. Die ganze Beschreibung steht in <code>docs/sanitizer-api.md</code>. „Testen“ prüft all das
                mit erfundenen Daten.
              </p>
            </div>
          </details>
        </ToolCard>

        <ToolCard
          icon={<Search className="size-4" />}
          title="Websuche"
          hint="Suche im Web, die ein Modell als Werkzeug nutzen darf. Standard ist aus; zuschaltbar je Modell."
          badge={
            <Badge variant={data.web_search_available ? "secondary" : "outline"}>
              {data.web_search_available
                ? data.web_search_masked
                  ? "bereit (maskiert)"
                  : "bereit, ohne Maskierung"
                : data.search.provider !== "searxng" || data.search.url
                  ? "braucht PII-Filter oder Freigabe"
                  : "nicht eingerichtet"}
            </Badge>
          }
          onTest={() => void test("search")}
          testing={testing === "search"}
        >
          <Field label="Anbieter">
            <Select value={search.provider} onValueChange={(v) => setSearch({ ...search, provider: v as SearchProvider })}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {(Object.keys(PROVIDER_LABELS) as SearchProvider[]).map((p) => (
                  <SelectItem key={p} value={p}>
                    {PROVIDER_LABELS[p]}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
          {keyed ? (
            <Field
              label="API-Key"
              hint={
                clearKey
                  ? "Der gespeicherte Key wird beim Speichern entfernt."
                  : hasKey
                    ? "Ein Key ist gespeichert. Leer lassen, um ihn zu behalten."
                    : "Den Key bekommst du beim Anbieter."
              }
            >
              <div className="flex gap-2">
                <Input
                  type="password"
                  autoComplete="off"
                  value={keyed === "brave" ? search.brave_api_key : search.tavily_api_key}
                  onChange={(e) => setSearch({ ...search, [`${keyed}_api_key`]: e.target.value, [`clear_${keyed}_key`]: false })}
                  placeholder={hasKey ? "••••••••" : ""}
                />
                {hasKey ? (
                  <Button
                    variant="ghost"
                    className="text-destructive"
                    disabled={clearKey}
                    onClick={() => setSearch({ ...search, [`${keyed}_api_key`]: "", [`clear_${keyed}_key`]: true })}
                  >
                    Entfernen
                  </Button>
                ) : null}
              </div>
            </Field>
          ) : null}
          {keyed ? (
            <p className="text-xs text-muted-foreground sm:col-span-2">
              Suchanfragen gehen direkt an {PROVIDER_LABELS[keyed]}. Prüfe dessen Datenschutzbedingungen und Kosten.
            </p>
          ) : (
            <>
            <Field label="Adresse">
              <Input
                value={search.url}
                onChange={(e) => setSearch({ ...search, url: e.target.value })}
                placeholder="http://searxng:8080"
              />
            </Field>
            <Field label="Kategorien" hint="Komma-getrennt, z. B. general,news,science">
              <Input
                value={search.categories}
                onChange={(e) => setSearch({ ...search, categories: e.target.value })}
              />
            </Field>
            </>
          )}
          <div className="flex items-center justify-between gap-3 rounded-lg border border-border-base px-3 py-2 sm:col-span-2">
            <div>
              <Label className="text-sm">Auch ohne PII-Filter erlauben</Label>
              <p className="text-xs text-muted-foreground">
                Ohne aktiven PII-Filter gehen Suchanfragen unmaskiert an den Anbieter bzw. die Suchmaschinen.
                Zuschalten musst du die Websuche weiterhin je Modell.
              </p>
            </div>
            <Switch
              checked={search.allow_unmasked}
              onCheckedChange={(v) => setSearch({ ...search, allow_unmasked: v })}
            />
          </div>
        </ToolCard>

        <Card>
          <CardContent className="space-y-3 p-4">
            <div>
              <h2 className="font-semibold">Prompts, Skills und MCP</h2>
              <p className="text-sm text-muted-foreground">
                Gespeicherte Textvorlagen und Arbeitsanleitungen, die Nutzer im Chat mit „/“ einfügen bzw. wählen und freigeben können, dazu eigene MCP-Server als zusätzliche Werkzeuge.
              </p>
            </div>
            <SettingRow label="Prompts anbieten" hint={<>Aus: Die Seite „Prompts“ und das „/“-Menü verschwinden, die Schnittstelle antwortet nicht mehr. Gespeicherte Prompts bleiben erhalten.</>}>
              <Switch
                checked={library.prompts_enabled}
                onCheckedChange={(v) => setLibrary({ ...library, prompts_enabled: v })}
              />
            </SettingRow>
            <SettingRow label="Skills anbieten" hint={<>Aus: Die Seite „Skills“ verschwindet, im Chat lassen sich keine Skills mehr wählen und das Modell legt keine an. Gespeicherte Skills bleiben erhalten.</>}>
              <Switch
                checked={library.skills_enabled}
                onCheckedChange={(v) => setLibrary({ ...library, skills_enabled: v })}
              />
            </SettingRow>
            <SettingRow label="Skripte in Skills erlauben" hint={<>Skripte (Python) laufen im Pandas-Worker ohne Netz, in einer Sandbox. Nur Rollen mit dem Recht „Skripte in Skills pflegen“ können sie anlegen. Aus: Skripte werden weder gespeichert noch ausgeführt.</>}>
              <Switch
                checked={library.skill_scripts_enabled}
                disabled={!library.skills_enabled}
                onCheckedChange={(v) => setLibrary({ ...library, skill_scripts_enabled: v })}
              />
            </SettingRow>
            <SettingRow label="MCP-Server anbieten" hint={<>Nutzer mit dem Recht „Eigene MCP-Server anlegen“ verbinden externe MCP-Server, geben sie an Nutzer oder Gruppen frei und wählen sie im Chat. Aufrufe laufen über die Maskierung des PII-Filters und stehen im Protokoll. Aus: Die Seite „MCP-Server“ und die Auswahl im Chat verschwinden, gespeicherte Server bleiben erhalten.</>}>
              <Switch
                checked={library.mcp_enabled}
                onCheckedChange={(v) => setLibrary({ ...library, mcp_enabled: v })}
              />
            </SettingRow>
          </CardContent>
        </Card>

        <div className="flex justify-end">
          <Button onClick={() => void save()} disabled={saving}>
            {saving ? <Loader2 className="size-4 animate-spin" /> : null}
            Speichern
          </Button>
        </div>

        <CompactionCard />
        <ToolWorkerCard />
      </div>
    </div>
  );
}
