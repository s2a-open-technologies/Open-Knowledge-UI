import { ChevronDown, Download } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

const FORMATS = [
  { key: "md", label: "Markdown (.md)" },
  { key: "docx", label: "Word (.docx)" },
  { key: "pdf", label: "PDF (.pdf)" },
] as const;

/** Download einer Ablage als Menü: Markdown, Word oder PDF. */
export function SummaryDownloadMenu({
  filename,
  iconOnly = false,
}: {
  filename: string;
  iconOnly?: boolean;
}) {
  const encoded = encodeURIComponent(filename);
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        {iconOnly ? (
          <Button variant="ghost" size="icon-sm" title="Herunterladen" aria-label="Herunterladen">
            <Download className="size-4" />
          </Button>
        ) : (
          <Button variant="secondary" size="sm">
            <Download className="size-4" />
            Download
            <ChevronDown className="size-3.5" />
          </Button>
        )}
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {FORMATS.map((f) => (
          <DropdownMenuItem key={f.key} asChild>
            <a href={`/api/summaries/${encoded}/download-${f.key}`}>{f.label}</a>
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
