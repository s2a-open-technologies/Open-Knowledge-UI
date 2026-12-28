import { useEffect, useState } from "react";
import { Loader2, Plug } from "lucide-react";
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
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { api, errorMessage } from "@/lib/api";
import {
  MCP_AUTH_LABELS,
  MCP_SCHEME_LABELS,
  MCP_TRANSPORT_LABELS,
  type McpAuthMode,
  type McpAuthScheme,
  type McpItem,
  type McpTestResult,
  type McpTool,
  type McpTransport,
} from "@/lib/mcp";

interface McpDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** null = neuer Server */
  server: McpItem | null;
  onChanged: () => void;
}

// Anlegen und Bearbeiten eines MCP-Servers, mit Verbindungstest und Werkzeugwahl.
export function McpDialog({ open, onOpenChange, server, onChanged }: McpDialogProps) {
  const [current, setCurrent] = useState<McpItem | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [url, setUrl] = useState("");
  const [transport, setTransport] = useState<McpTransport>("http");
  const [command, setCommand] = useState("npx");
  const [args, setArgs] = useState("");
  const [tokenEnv, setTokenEnv] = useState("");
  const [authMode, setAuthMode] = useState<McpAuthMode>("per_user");
  const [token, setToken] = useState("");
  const [scheme, setScheme] = useState<McpAuthScheme>("bearer");
  const [username, setUsername] = useState("");
  const [busy, setBusy] = useState(false);
  const [testing, setTesting] = useState(false);
  const [test, setTest] = useState<McpTestResult | null>(null);

  useEffect(() => {
    if (!open) return;
    setCurrent(server);
    setName(server?.name ?? "");
    setDescription(server?.description ?? "");
    setUrl(server?.url ?? "");
    setTransport(server?.transport ?? "http");
    setCommand(server?.command || "npx");
    setArgs(server?.args ?? "");
    setTokenEnv(server?.token_env ?? "");
    setAuthMode(server?.auth_mode ?? "per_user");
    setToken("");
    setScheme(server?.auth_scheme ?? "bearer");
    setUsername("");
    setTest(null);
  }, [open, server]);

  const stdio = transport === "stdio";
  // Benutzername und Passwort gibt es nur bei einer Adresse
  const basic = !stdio && authMode !== "none" && scheme === "basic";
  const valid =
    name.trim().length > 0 &&
    (stdio ? args.trim().length > 0 && (authMode === "none" || tokenEnv.trim().length > 0) : url.trim().length > 0);

  const save = async () => {
    if (!valid) return;
    setBusy(true);
    try {
      const body: Record<string, unknown> = {
        name: name.trim(),
        description: description.trim(),
        transport,
        url: stdio ? "" : url.trim(),
        command: stdio ? command : "",
        args: stdio ? args.trim() : "",
        token_env: stdio && authMode !== "none" ? tokenEnv.trim() : "",
        auth_mode: authMode,
        auth_scheme: basic ? "basic" : "bearer",
      };
      // leer lassen = Token unverändert; nur im Modus „gemeinsam“ gibt es eines
      if (authMode === "shared" && (token || (basic && username))) {
        body.token = token;
        if (basic) body.username = username.trim();
      }
      const saved = current
        ? await api.put<McpItem>(`/api/mcp/${current.id}`, body)
        : await api.post<McpItem>("/api/mcp", body);
      setCurrent(saved);
      setToken("");
      setUsername("");
      onChanged();
      toast.success("MCP-Server gespeichert. Du kannst die Verbindung jetzt testen.");
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const runTest = async () => {
    if (!current) return;
    setTesting(true);
    try {
      setTest(await api.post<McpTestResult>(`/api/mcp/${current.id}/test`));
      onChanged();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setTesting(false);
    }
  };

  const toggleTool = async (tool: McpTool, enabled: boolean) => {
    if (!current || !test) return;
    const tools = test.tools.map((t) => (t.name === tool.name ? { ...t, enabled } : t));
    setTest({ ...test, tools });
    try {
      setCurrent(
        await api.put<McpItem>(`/api/mcp/${current.id}/tools`, {
          disabled: tools.filter((t) => !t.enabled).map((t) => t.name),
        }),
      );
      onChanged();
    } catch (e) {
      toast.error(errorMessage(e));
      setTest(test);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{server ? "MCP-Server bearbeiten" : "Neuer MCP-Server"}</DialogTitle>
          <DialogDescription>
            Ein MCP-Server stellt dem Modell zusätzliche Werkzeuge bereit. Er läuft schon irgendwo (Adresse) oder wird als
            Programm im Netz-Worker gestartet (npx / uvx). Du wählst ihn im Chat; Antworten des Servers gehen durch den
            PII-Filter.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="mcp-name">Name</Label>
            <Input
              id="mcp-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="z. B. ShuttleCode"
              maxLength={40}
              autoFocus
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="mcp-description">Beschreibung</Label>
            <Input
              id="mcp-description"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Wofür ist der Server gut?"
              maxLength={300}
            />
          </div>
          <div className="space-y-2">
            <Label>Art des Servers</Label>
            <Select value={transport} onValueChange={(v) => setTransport(v as McpTransport)}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {(Object.keys(MCP_TRANSPORT_LABELS) as McpTransport[]).map((m) => (
                  <SelectItem key={m} value={m}>
                    {MCP_TRANSPORT_LABELS[m]}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          {stdio ? (
            <div className="space-y-2">
              <Label htmlFor="mcp-args">Befehl und Paket</Label>
              <div className="flex gap-2">
                <Select value={command} onValueChange={setCommand}>
                  <SelectTrigger className="w-28">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="npx">npx</SelectItem>
                    <SelectItem value="uvx">uvx</SelectItem>
                  </SelectContent>
                </Select>
                <Input
                  id="mcp-args"
                  value={args}
                  onChange={(e) => setArgs(e.target.value)}
                  placeholder={command === "npx" ? "-y @modelcontextprotocol/server-github" : "mcp-server-fetch"}
                  maxLength={1000}
                />
              </div>
              <p className="text-xs text-muted-foreground">
                Das Programm läuft im Netz-Worker, nie in der App. Beim ersten Start wird das Paket geladen; das kann etwas
                dauern. Ändert sich das Paket, müssen Tokens neu eingegeben werden.
              </p>
            </div>
          ) : (
            <div className="space-y-2">
              <Label htmlFor="mcp-url">Adresse</Label>
              <Input
                id="mcp-url"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                placeholder="https://server.example/mcp"
                maxLength={500}
              />
              <p className="text-xs text-muted-foreground">
                Ändert sich die Adresse, müssen Tokens neu eingegeben werden: Sie sollen nicht an ein anderes Ziel wandern.
              </p>
            </div>
          )}
          <div className="space-y-2">
            <Label>Anmeldung am Server</Label>
            <Select value={authMode} onValueChange={(v) => setAuthMode(v as McpAuthMode)}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {(Object.keys(MCP_AUTH_LABELS) as McpAuthMode[]).map((m) => (
                  <SelectItem key={m} value={m}>
                    {MCP_AUTH_LABELS[m]}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <p className="text-xs text-muted-foreground">
              {authMode === "per_user"
                ? "Jeder, dem du den Server freigibst, trägt sein eigenes Token ein. Der Server sieht damit den echten Nutzer und entscheidet selbst über dessen Rechte."
                : authMode === "shared"
                  ? "Alle, die den Server nutzen, arbeiten mit deinem Token und damit mit deinen Rechten am Server."
                  : "Der Server braucht keine Anmeldung."}
            </p>
          </div>
          {!stdio && authMode !== "none" ? (
            <div className="space-y-2">
              <Label>Verfahren</Label>
              <Select value={scheme} onValueChange={(v) => setScheme(v as McpAuthScheme)}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {(Object.keys(MCP_SCHEME_LABELS) as McpAuthScheme[]).map((m) => (
                    <SelectItem key={m} value={m}>
                      {MCP_SCHEME_LABELS[m]}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              {basic ? (
                <p className="text-xs text-muted-foreground">
                  Viele Server, etwa Nextcloud, erwarten hier ein App-Passwort statt des Anmeldepassworts.
                </p>
              ) : null}
            </div>
          ) : null}
          {stdio && authMode !== "none" ? (
            <div className="space-y-2">
              <Label htmlFor="mcp-token-env">Umgebungsvariable für das Token</Label>
              <Input
                id="mcp-token-env"
                value={tokenEnv}
                onChange={(e) => setTokenEnv(e.target.value)}
                placeholder="z. B. GITHUB_PERSONAL_ACCESS_TOKEN"
                maxLength={100}
              />
              <p className="text-xs text-muted-foreground">
                So heißt die Variable, in der das Programm sein Token erwartet (steht in der Anleitung des Pakets).
              </p>
            </div>
          ) : null}
          {authMode === "shared" && basic ? (
            <div className="space-y-2">
              <Label htmlFor="mcp-username">Benutzername</Label>
              <Input
                id="mcp-username"
                autoComplete="off"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder={current?.has_owner_token ? "gespeichert (leer lassen = unverändert)" : ""}
              />
            </div>
          ) : null}
          {authMode === "shared" ? (
            <div className="space-y-2">
              <Label htmlFor="mcp-token">{basic ? "Passwort" : "Token"}</Label>
              <Input
                id="mcp-token"
                type="password"
                autoComplete="off"
                value={token}
                onChange={(e) => setToken(e.target.value)}
                placeholder={current?.has_owner_token ? "gespeichert (leer lassen = unverändert)" : basic ? "" : "Bearer-Token"}
              />
            </div>
          ) : null}
        </div>

        {current ? (
          <div className="space-y-3 border-t border-border-base pt-4">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-semibold">Verbindung und Werkzeuge</h3>
              <Button variant="secondary" size="sm" onClick={() => void runTest()} disabled={testing}>
                {testing ? <Loader2 className="size-4 animate-spin" /> : <Plug className="size-4" />}
                Testen
              </Button>
            </div>
            {current.auth_mode === "per_user" && !current.has_my_token ? (
              <p className="text-xs text-muted-foreground">
                Zum Testen brauchst du {current.auth_scheme === "basic" ? "deine eigene Anmeldung" : "dein eigenes Token"} (Schaltfläche „
                {current.auth_scheme === "basic" ? "Meine Anmeldung" : "Mein Token"}“ an der Karte).
              </p>
            ) : null}
            {test && !test.success ? <p className="text-sm text-destructive">{test.error}</p> : null}
            {test?.success ? (
              <ul className="space-y-2">
                {test.tools.map((t) => (
                  <li key={t.name} className="flex items-start justify-between gap-3 text-sm">
                    <div className="min-w-0">
                      <code className="text-xs">{t.name}</code>
                      <p className="line-clamp-2 text-xs text-muted-foreground">{t.description}</p>
                    </div>
                    <Switch checked={t.enabled} onCheckedChange={(v) => void toggleTool(t, v)} aria-label={`${t.name} erlauben`} />
                  </li>
                ))}
                {test.tools.length === 0 ? <li className="text-sm text-muted-foreground">Der Server bietet keine Werkzeuge an.</li> : null}
              </ul>
            ) : null}
          </div>
        ) : null}

        <DialogFooter>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>
            Schließen
          </Button>
          <Button onClick={() => void save()} disabled={busy || !valid}>
            {busy ? <Loader2 className="size-4 animate-spin" /> : null}
            Speichern
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
