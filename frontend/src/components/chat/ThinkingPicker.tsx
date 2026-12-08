import { Brain } from "lucide-react";
import { cn } from "@/lib/utils";
import { THINKING_LEVELS, defaultThinkingText } from "@/lib/thinking";

/** Denkstufe nur für die nächsten Fragen; leer = Einstellung des Modells. */
export function ThinkingPicker({
  value,
  modelDefault,
  onChange,
}: {
  value: string;
  modelDefault?: string;
  onChange: (value: string) => void;
}) {
  return (
    <label
      className={cn(
        "flex h-7 items-center gap-1 rounded-full border px-2 text-xs transition-colors",
        value ? "border-primary bg-primary/10 text-primary" : "border-border text-muted-foreground hover:bg-hover",
      )}
      title="Denkstufe des Modells für diesen Chat. Ohne Auswahl gilt die Einstellung des Modells. Mehr Denken dauert länger, hilft aber bei DeepResearch und schwierigen Fragen."
    >
      <Brain className="size-3.5" />
      <span className="sr-only">Denkstufe</span>
      <select
        aria-label="Denkstufe"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="cursor-pointer bg-transparent text-xs outline-none"
      >
        <option value="">{defaultThinkingText(modelDefault)}</option>
        {THINKING_LEVELS.map((l) => (
          <option key={l.value} value={l.value}>
            {l.label}
          </option>
        ))}
      </select>
    </label>
  );
}
