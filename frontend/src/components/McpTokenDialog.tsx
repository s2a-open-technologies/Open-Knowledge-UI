import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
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
import { api, errorMessage } from "@/lib/api";
import type { McpItem } from "@/lib/mcp";

interface McpTokenDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  server: McpItem | null;
  onChanged: () => void;
}

// Eigenes Token für einen freigegebenen Server (Modus „jeder mit eigenem Token“).
export function McpTokenDialog({ open, onOpenChange, server, onChanged }: McpTokenDialogProps) {
  const [token, setToken] = useState("");
  const [username, setUsername] = useState("");
  const basic = server?.auth_scheme === "basic";
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setToken("");
    setUsername("");
  }, [open]);

  const run = async (call: () => Promise<unknown>, done: string) => {
    setBusy(true);
    try {
      await call();
      toast.success(done);
      onChanged();
      onOpenChange(false);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>
            {basic ? "Meine Anmeldung" : "Mein Token"} für „{server?.name}“
          </DialogTitle>
          <DialogDescription>
            Der Server erkennt dich daran und entscheidet selbst, was du darfst. Die Angaben werden verschlüsselt
            gespeichert, sind nur für dich und werden nie wieder angezeigt.{" "}
            {basic
              ? "Viele Server, etwa Nextcloud, erwarten ein App-Passwort statt des Anmeldepassworts."
              : "Das Token holst du dir beim Betreiber des Servers."}
          </DialogDescription>
        </DialogHeader>
        {basic ? (
          <div className="space-y-2">
            <Label htmlFor="mcp-my-username">Benutzername</Label>
            <Input id="mcp-my-username" autoComplete="off" value={username} onChange={(e) => setUsername(e.target.value)} />
          </div>
        ) : null}
        <div className="space-y-2">
          <Label htmlFor="mcp-my-token">{basic ? "Passwort" : "Token"}</Label>
          <Input
            id="mcp-my-token"
            type="password"
            autoComplete="off"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            placeholder={server?.has_my_token ? "gespeichert (neu eingeben zum Ersetzen)" : basic ? "" : "Bearer-Token"}
          />
        </div>
        <DialogFooter>
          {server?.has_my_token ? (
            <Button
              variant="ghost"
              className="mr-auto text-destructive"
              disabled={busy}
              onClick={() => void run(() => api.del(`/api/mcp/${server.id}/token`), "Token entfernt")}
            >
              Entfernen
            </Button>
          ) : null}
          <Button variant="secondary" onClick={() => onOpenChange(false)}>
            Abbrechen
          </Button>
          <Button
            disabled={busy || !token.trim() || (basic && !username.trim())}
            onClick={() => server && void run(() => api.put(`/api/mcp/${server.id}/token`, { token: token.trim(), username: username.trim() }), "Gespeichert")}
          >
            {busy ? <Loader2 className="size-4 animate-spin" /> : null}
            Speichern
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
