import { useSyncExternalStore } from "react";

// Chat-Hintergrund je Benutzer. Das Bild bleibt im Browser (localStorage, Schlüssel je Benutzer-ID),
// es wird nichts an den Server gesendet. SVG wird nur als Bild (data-URL) angezeigt, Skripte laufen darin nicht.

export interface ChatBackground {
  src: string;
  /** Deckkraft in Prozent (5 bis 100) */
  opacity: number;
}

export const ALLOWED_TYPES = ["image/png", "image/jpeg", "image/svg+xml"] as const;
export const ACCEPT = ".png,.jpg,.jpeg,.svg,image/png,image/jpeg,image/svg+xml";
export const MAX_INPUT_BYTES = 8 * 1024 * 1024;
export const MAX_SVG_BYTES = 1024 * 1024;
export const MAX_EDGE = 1920;
export const DEFAULT_OPACITY = 20;
const CHANGED = "chat-background-changed";

export function storageKey(userId: number): string {
  return `chat_bg:${userId}`;
}

export function clampOpacity(value: number): number {
  if (!Number.isFinite(value)) return DEFAULT_OPACITY;
  return Math.min(100, Math.max(5, Math.round(value)));
}

export function isAllowedType(file: { type: string; name: string }): boolean {
  if ((ALLOWED_TYPES as readonly string[]).includes(file.type)) return true;
  return !file.type && /\.(png|jpe?g|svg)$/i.test(file.name);
}

/** Zielgröße: lange Kante höchstens max, Seitenverhältnis bleibt, nie vergrößern. */
export function scaleSize(w: number, h: number, max = MAX_EDGE): [number, number] {
  const long = Math.max(w, h);
  if (long <= max) return [w, h];
  const f = max / long;
  return [Math.max(1, Math.round(w * f)), Math.max(1, Math.round(h * f))];
}

export function parseStored(raw: string | null): ChatBackground | null {
  if (!raw) return null;
  try {
    const v = JSON.parse(raw) as Partial<ChatBackground>;
    if (typeof v.src !== "string" || !v.src.startsWith("data:image/")) return null;
    return { src: v.src, opacity: clampOpacity(Number(v.opacity ?? DEFAULT_OPACITY)) };
  } catch {
    return null;
  }
}

export function loadBackground(userId: number): ChatBackground | null {
  return parseStored(localStorage.getItem(storageKey(userId)));
}

export function saveBackground(userId: number, bg: ChatBackground): void {
  // wirft bei überschrittenem Speicherkontingent; der Aufrufer zeigt die Meldung
  localStorage.setItem(storageKey(userId), JSON.stringify({ ...bg, opacity: clampOpacity(bg.opacity) }));
  window.dispatchEvent(new Event(CHANGED));
}

export function clearBackground(userId: number): void {
  localStorage.removeItem(storageKey(userId));
  window.dispatchEvent(new Event(CHANGED));
}

function readAsDataUrl(file: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result));
    r.onerror = () => reject(new Error("Datei konnte nicht gelesen werden."));
    r.readAsDataURL(file);
  });
}

/** Prüft die Datei und liefert eine data-URL. Rasterbilder werden verkleinert (lange Kante 1920 px). */
export async function prepareImage(file: File): Promise<string> {
  if (!isAllowedType(file)) throw new Error("Nur SVG, PNG und JPG sind erlaubt.");
  if (file.size > MAX_INPUT_BYTES) throw new Error("Die Datei ist größer als 8 MB.");
  const isSvg = file.type === "image/svg+xml" || /\.svg$/i.test(file.name);
  if (isSvg) {
    if (file.size > MAX_SVG_BYTES) throw new Error("Die SVG-Datei ist größer als 1 MB.");
    const svg = file.type === "image/svg+xml" ? file : new Blob([file], { type: "image/svg+xml" });
    return readAsDataUrl(svg);
  }
  let bitmap: ImageBitmap;
  try {
    bitmap = await createImageBitmap(file);
  } catch {
    throw new Error("Das Bild ist beschädigt oder wird nicht unterstützt.");
  }
  const [w, h] = scaleSize(bitmap.width, bitmap.height);
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Das Bild konnte nicht verarbeitet werden.");
  ctx.drawImage(bitmap, 0, 0, w, h);
  bitmap.close();
  const png = file.type === "image/png" || /\.png$/i.test(file.name);
  let out = png ? canvas.toDataURL("image/png") : canvas.toDataURL("image/jpeg", 0.85);
  if (out.length > 3_000_000) out = canvas.toDataURL("image/jpeg", 0.7); // große PNGs: als JPG, sonst sprengt es den Speicher
  return out;
}

function subscribe(cb: () => void): () => void {
  window.addEventListener(CHANGED, cb);
  window.addEventListener("storage", cb);
  return () => {
    window.removeEventListener(CHANGED, cb);
    window.removeEventListener("storage", cb);
  };
}

export function useChatBackground(userId: number | undefined): ChatBackground | null {
  const raw = useSyncExternalStore(subscribe, () =>
    userId === undefined ? null : localStorage.getItem(storageKey(userId)),
  );
  return parseStored(raw);
}
