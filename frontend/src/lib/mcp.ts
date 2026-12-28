export type McpAuthMode = "none" | "shared" | "per_user";

export type McpAuthScheme = "bearer" | "basic";

export type McpTransport = "http" | "stdio";

export interface McpItem {
  id: number;
  name: string;
  description: string;
  /** nur für den Besitzer */
  url: string | null;
  /** http: laufender Server; stdio: Prozess (npx/uvx) im Netz-Worker */
  transport: McpTransport;
  /** nur für den Besitzer (stdio) */
  command: string | null;
  args: string | null;
  token_env: string | null;
  auth_mode: McpAuthMode;
  auth_scheme: McpAuthScheme;
  has_owner_token: boolean | null;
  has_my_token: boolean;
  /** false: Modus „eigenes Token“ und der Nutzer hat noch keins hinterlegt */
  usable: boolean;
  is_public: boolean;
  owner_id: number;
  owner: string | null;
  mine: boolean;
  disabled_tools: string[];
  last_error: string | null;
  updated_at: string | null;
}

export interface McpResponse {
  enabled: boolean;
  can_create: boolean;
  can_share: boolean;
  servers: McpItem[];
}

export interface McpTool {
  name: string;
  description: string;
  enabled: boolean;
}

export interface McpTestResult {
  success: boolean;
  error: string | null;
  tools: McpTool[];
}

export const MCP_AUTH_LABELS: Record<McpAuthMode, string> = {
  none: "Ohne Token",
  shared: "Gemeinsames Token (deins)",
  per_user: "Jeder mit eigenem Token",
};

export const MCP_SCHEME_LABELS: Record<McpAuthScheme, string> = {
  bearer: "Token",
  basic: "Benutzername und Passwort",
};

export const MCP_TRANSPORT_LABELS: Record<McpTransport, string> = {
  http: "Laufender Server (Adresse)",
  stdio: "Programm starten (npx / uvx)",
};
