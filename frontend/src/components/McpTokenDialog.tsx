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
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (open) setToken("");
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
          <DialogTitle>Mein Token für „{server?.name}“</DialogTitle>
          <DialogDescription>
            Der Server erkennt dich an diesem Token und entscheidet selbst, was du darfst. Es wird verschlüsselt gespeichert, ist nur für dich
            und wird nie wieder angezeigt. Das Token holst du dir beim Betreiber des Servers.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-2">
          <Label htmlFor="mcp-my-token">Token</Label>
          <Input
            id="mcp-my-token"
            type="password"
            autoComplete="off"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            placeholder={server?.has_my_token ? "gespeichert (neu eingeben zum Ersetzen)" : "Bearer-Token"}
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
            disabled={busy || !token.trim()}
            onClick={() => server && void run(() => api.put(`/api/mcp/${server.id}/token`, { token: token.trim() }), "Token gespeichert")}
          >
            {busy ? <Loader2 className="size-4 animate-spin" /> : null}
            Speichern
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
