"""MCP-Server als lokaler Prozess (stdio): ``npx`` oder ``uvx`` starten, Werkzeuge auflisten oder eines aufrufen.

Laeuft nur in der Rolle ``fetch`` (Netz nach aussen, keine Daten, keine Geheimnisse der App). Pro Anfrage ein Prozess:
gestartet, benutzt, beendet. Erlaubt sind nur die Befehle in ``COMMANDS``; das Token des Nutzers kommt als
Umgebungsvariable (``env``), alles andere erbt der Prozess nicht.
"""

import asyncio
import os
import re

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

COMMANDS = ("npx", "uvx")
MAX_ARGS = 30
MAX_ARG_CHARS = 500
MAX_ENV = 10
_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,99}$")
# Dem Prozess nie erlaubt: er koennte damit Suchpfade, Cache oder Registry umbiegen
# Steuert, was npx/uvx/Node/Python laden oder wohin sie Pakete holen: nie vom Nutzer setzbar (Name beginnt so)
_RESERVED_PREFIXES = ("NPM_", "UV_", "NODE", "PYTHON", "BASH", "LD_", "DYLD_", "SSL_", "REQUESTS_", "HTTP", "PIP_")
_RESERVED_ENV = frozenset({"PATH", "HOME", "USER", "SHELL", "TMPDIR", "XDG_CACHE_HOME", "XDG_DATA_HOME", "ALL_PROXY", "NO_PROXY"})


class McpStdioError(Exception):
    """Meldung steht im Klartext fuer den Nutzer (feste Texte, nie rohe Ausnahmen)."""


def check(command: str, args: list[str], env: dict[str, str]) -> None:
    if command not in COMMANDS:
        raise McpStdioError("Nur npx und uvx sind als Befehl erlaubt.")
    if len(args) > MAX_ARGS or any(not isinstance(a, str) or len(a) > MAX_ARG_CHARS or "\x00" in a for a in args):
        raise McpStdioError("Die Argumente sind ungültig oder zu lang.")
    if len(env) > MAX_ENV:
        raise McpStdioError("Zu viele Umgebungsvariablen.")
    for key, value in env.items():
        if not _ENV_NAME.match(key) or key.upper() in _RESERVED_ENV or key.upper().startswith(_RESERVED_PREFIXES) or len(value) > 4000 or "\x00" in value:
            raise McpStdioError("Ungültige Umgebungsvariable.")


def _environment(env: dict[str, str]) -> dict[str, str]:
    cache = os.environ.get("MCP_CACHE_DIR", "/cache")
    base = {
        "npm_config_cache": os.path.join(cache, "npm"),
        "UV_CACHE_DIR": os.path.join(cache, "uv"),
        "UV_TOOL_DIR": os.path.join(cache, "uv-tools"),
        "npm_config_update_notifier": "false",
        "npm_config_fund": "false",
    }
    return {**base, **env}


async def _run(command, args, env, tool, arguments, timeout_s: float, max_chars: int) -> dict:
    params = StdioServerParameters(command=command, args=list(args), env=_environment(env))
    async with asyncio.timeout(timeout_s):
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                if tool is None:
                    found = await session.list_tools()
                    return {
                        "ok": True,
                        "tools": [
                            {"name": t.name, "description": (t.description or "")[:2000], "schema": t.input_schema}
                            for t in found.tools[:200]
                        ],
                    }
                result = await session.call_tool(tool, arguments or {})
    parts = []
    for block in result.content or []:
        text = getattr(block, "text", None)
        parts.append(text if isinstance(text, str) else f"[{getattr(block, 'type', 'Inhalt')} nicht übergeben]")
    text = "\n".join(parts).strip()
    if not text and getattr(result, "structured_content", None):
        text = str(result.structured_content)
    return {"ok": True, "text": text[:max_chars], "is_error": bool(result.is_error)}


def run(
    command: str,
    args: list[str],
    env: dict[str, str],
    *,
    tool: str | None,
    arguments: dict | None,
    timeout_s: float,
    max_chars: int,
) -> dict:
    """Ergebnis: ``{"ok": True, "tools": [...]}`` oder ``{"ok": True, "text", "is_error"}``, sonst ``{"ok": False, "error"}``."""
    try:
        check(command, args, env)
    except McpStdioError as e:
        return {"ok": False, "error": str(e)}
    try:
        return asyncio.run(_run(command, args, env, tool, arguments, timeout_s, max_chars))
    except (TimeoutError, asyncio.TimeoutError):
        return {"ok": False, "error": "Zeitüberschreitung (beim ersten Start lädt npx/uvx das Paket nach)."}
    except FileNotFoundError:
        return {"ok": False, "error": "Der Befehl ist im Worker nicht installiert."}
    except BaseException as e:  # noqa: BLE001 - nie rohe Texte nach aussen (koennen Pfade oder Tokens enthalten)
        if isinstance(e, (KeyboardInterrupt, SystemExit)):
            raise
        return {"ok": False, "error": "Der Prozess ließ sich nicht starten oder antwortet nicht wie ein MCP-Server."}
