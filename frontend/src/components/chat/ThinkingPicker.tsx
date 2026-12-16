import { cn } from "@/lib/utils";
import { nextThinking, thinkingLabel } from "@/lib/thinking";

/** Denkstufe nur für die nächsten Fragen; Klick schaltet weiter, leer = Einstellung des Modells. */
export function ThinkingPicker({
  value,
  modelDefault,
  onChange,
}: {
  value: string;
  modelDefault?: string;
  onChange: (value: string) => void;
}) {
  const shown = value || modelDefault || "none";
  return (
    <button
      type="button"
      onClick={() => onChange(nextThinking(value))}
      aria-label={`Denkstufe: ${thinkingLabel(shown)}${value ? "" : " (Modellstandard)"}`}
      className={cn(
        "rounded-full px-2 py-1 text-xs font-medium text-emerald-600 transition-colors hover:bg-hover dark:text-emerald-400",
        !value && "opacity-60",
      )}
      title="Denkstufe für diesen Chat, Klick schaltet weiter: Modellstandard → Niedrig → Hoch → Sehr hoch → Aus. Mehr Denken dauert länger, hilft aber bei DeepResearch und schwierigen Fragen."
    >
      Denken: {thinkingLabel(shown)}
    </button>
  );
}
