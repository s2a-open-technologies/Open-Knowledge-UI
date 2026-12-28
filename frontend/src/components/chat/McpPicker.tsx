import { ChevronDown, Plug } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import type { McpItem } from "@/lib/mcp";

interface McpPickerProps {
  servers: McpItem[];
  selectedIds: number[];
  onChange: (ids: number[]) => void;
}

/** Externe MCP-Server für die nächsten Fragen; nichts gewählt = keine externen Werkzeuge. */
export function McpPicker({ servers, selectedIds, onChange }: McpPickerProps) {
  const chosen = selectedIds.filter((id) => servers.some((s) => s.id === id));
  const label = chosen.length === 0 ? "MCP" : chosen.length === 1 ? (servers.find((s) => s.id === chosen[0])?.name ?? "MCP") : `${chosen.length} MCP`;

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className={`h-8 gap-1.5 rounded-full px-3 ${chosen.length ? "text-primary" : "text-muted-foreground"}`}
          title="Externe MCP-Server für diese Antwort wählen"
        >
          <Plug className="size-4" />
          <span className="max-w-40 truncate">{label}</span>
          <ChevronDown className="size-3.5" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-72">
        <DropdownMenuLabel>MCP-Server für diese Antwort</DropdownMenuLabel>
        <DropdownMenuSeparator />
        {servers.map((s) => (
          <DropdownMenuCheckboxItem
            key={s.id}
            checked={chosen.includes(s.id)}
            disabled={!s.usable}
            onCheckedChange={(c) => onChange(c ? [...new Set([...chosen, s.id])] : chosen.filter((x) => x !== s.id))}
            onSelect={(e) => e.preventDefault()}
            title={s.usable ? s.description : "Dir fehlt die eigene Anmeldung (Seite MCP-Server)"}
          >
            <span className="truncate">{s.name}</span>
            {!s.usable ? <span className="ml-2 shrink-0 text-xs text-muted-foreground">Anmeldung fehlt</span> : null}
          </DropdownMenuCheckboxItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
