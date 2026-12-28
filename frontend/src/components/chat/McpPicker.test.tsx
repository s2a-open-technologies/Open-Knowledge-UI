// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { McpPicker } from "@/components/chat/McpPicker";
import type { McpItem } from "@/lib/mcp";

const server = (id: number, name: string): McpItem => ({
  id,
  name,
  description: "",
  url: null,
  transport: "http",
  command: null,
  args: null,
  token_env: null,
  auth_mode: "per_user",
  auth_scheme: "bearer",
  has_owner_token: null,
  has_my_token: true,
  usable: true,
  is_public: false,
  owner_id: 1,
  owner: "eva",
  mine: false,
  disabled_tools: [],
  last_error: null,
  updated_at: null,
});

afterEach(cleanup);

describe("McpPicker", () => {
  const servers = [server(1, "ShuttleCode"), server(2, "Wetter")];

  it("zeigt MCP, solange nichts gewählt ist", () => {
    render(<McpPicker servers={servers} selectedIds={[]} onChange={vi.fn()} />);
    expect(screen.getByRole("button").textContent).toContain("MCP");
  });

  it("zeigt den Namen bei einem, die Anzahl bei mehreren gewählten Servern", () => {
    const { rerender } = render(<McpPicker servers={servers} selectedIds={[1]} onChange={vi.fn()} />);
    expect(screen.getByRole("button").textContent).toContain("ShuttleCode");
    rerender(<McpPicker servers={servers} selectedIds={[1, 2]} onChange={vi.fn()} />);
    expect(screen.getByRole("button").textContent).toContain("2 MCP");
  });

  it("ignoriert gewählte Server, die es nicht mehr gibt", () => {
    render(<McpPicker servers={servers} selectedIds={[99]} onChange={vi.fn()} />);
    expect(screen.getByRole("button").textContent).toContain("MCP");
  });
});
