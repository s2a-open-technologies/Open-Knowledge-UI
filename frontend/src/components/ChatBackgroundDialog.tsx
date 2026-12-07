import { useRef, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { useAuth } from "@/context/AuthContext";
import {
  ACCEPT,
  DEFAULT_OPACITY,
  clampOpacity,
  clearBackground,
  prepareImage,
  saveBackground,
  useChatBackground,
} from "@/lib/chatBackground";
import { errorMessage } from "@/lib/api";

// Eigener Chat-Hintergrund: Bild wählen, Deckkraft einstellen. Gilt nur für dieses Konto in diesem Browser.
export function ChatBackgroundDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const { user } = useAuth();
  const bg = useChatBackground(user?.id);
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  if (!user) return null;

  const pick = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true);
    try {
      const src = await prepareImage(file);
      saveBackground(user.id, { src, opacity: bg?.opacity ?? DEFAULT_OPACITY });
      toast.success("Hintergrund gesetzt");
    } catch (err) {
      const quota = err instanceof DOMException && err.name === "QuotaExceededError";
      toast.error(quota ? "Der Browser-Speicher reicht für dieses Bild nicht." : errorMessage(err));
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Chat-Hintergrund</DialogTitle>
          <DialogDescription>
            SVG, PNG oder JPG. Das Bild bleibt in diesem Browser und gilt nur für dein Konto.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          {bg ? (
            <div
              className="relative h-32 overflow-hidden rounded-md border bg-background"
              aria-label="Vorschau"
            >
              <div
                className="absolute inset-0 bg-cover bg-center"
                style={{ backgroundImage: `url("${bg.src}")`, opacity: bg.opacity / 100 }}
              />
            </div>
          ) : null}
          <input
            ref={input}
            type="file"
            accept={ACCEPT}
            className="hidden"
            onChange={(e) => void pick(e.target.files?.[0])}
          />
          <div className="flex gap-2">
            <Button type="button" variant="outline" disabled={busy} onClick={() => input.current?.click()}>
              {bg ? "Bild ändern" : "Bild auswählen"}
            </Button>
            {bg ? (
              <Button type="button" variant="ghost" onClick={() => clearBackground(user.id)}>
                Entfernen
              </Button>
            ) : null}
          </div>
          {bg ? (
            <div className="space-y-2">
              <Label htmlFor="bg-opacity">Deckkraft: {bg.opacity} %</Label>
              <input
                id="bg-opacity"
                type="range"
                min={5}
                max={100}
                step={5}
                value={bg.opacity}
                onChange={(e) =>
                  saveBackground(user.id, { src: bg.src, opacity: clampOpacity(Number(e.target.value)) })
                }
                className="w-full accent-primary"
              />
            </div>
          ) : null}
        </div>
      </DialogContent>
    </Dialog>
  );
}
