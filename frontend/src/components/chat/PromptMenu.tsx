import { useEffect, useRef } from "react";
import { BookText, Sparkles } from "lucide-react";
import { cn } from "@/lib/utils";
import type { SlashItem } from "@/lib/prompts";

/** Auswahl der gespeicherten Prompts über dem Eingabefeld (öffnet mit "/"). */
export function PromptMenu({
  items,
  active,
  onPick,
  onHover,
}: {
  items: SlashItem[];
  active: number;
  onPick: (item: SlashItem) => void;
  onHover: (index: number) => void;
}) {
  const activeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    activeRef.current?.scrollIntoView({ block: "nearest" });
  }, [active]);

  return (
    <div
      role="listbox"
      aria-label="Prompts und Skills"
      className="mb-2 max-h-64 overflow-y-auto rounded-2xl border border-border-base bg-surface p-1 shadow-material-1"
    >
      {items.map((p, i) => (
        <button
          key={`${p.kind}-${p.id}`}
          ref={i === active ? activeRef : undefined}
          type="button"
          role="option"
          aria-selected={i === active}
          onMouseDown={(e) => {
            e.preventDefault();
            onPick(p);
          }}
          onMouseEnter={() => onHover(i)}
          className={cn(
            "flex w-full items-start gap-2 rounded-xl px-3 py-2 text-left text-sm",
            i === active ? "bg-hover" : "hover:bg-hover",
          )}
        >
          {p.kind === "skill" ? (
            <Sparkles className="mt-0.5 size-4 shrink-0 text-primary" />
          ) : (
            <BookText className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
          )}
          <span className="min-w-0 flex-1">
            <span className="font-medium">/{p.name}</span>
            {p.kind === "skill" ? <span className="ml-2 rounded bg-primary/10 px-1.5 py-0.5 text-[10px] font-medium text-primary">Skill</span> : null}
            {!p.mine && p.owner ? <span className="ml-2 text-xs text-muted-foreground">von {p.owner}</span> : null}
            <span className="block truncate text-xs text-muted-foreground">
              {p.description || p.preview}
            </span>
          </span>
        </button>
      ))}
    </div>
  );
}
