"""Kindprozess fuer Skill-Skripte: Limits, Audit-Hook, Import-Allowlist, kein Dateizugriff.

Laeuft mit ``python -I``. Das Skript bekommt nur ``args`` (JSON-Werte), ``skill_files`` (Textdateien des Skills,
nur lesend) und schreibt Ergebnisse in ``outputs`` (Dateiname -> Markdown) oder ``result``. Es gibt kein ``open``,
keine Sockets, keine Unterprozesse und nur die Module der Allowlist (``sandbox.SKILL_IMPORTS``).
Ergebnis als eine JSON-Zeile auf dem echten stdout.
"""

import contextlib
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tool_worker import child  # noqa: E402  (Limits und Audit-Hook sind dieselben wie bei run_pandas)
from tool_worker.sandbox import SKILL_IMPORTS, format_report  # noqa: E402

_EXTRA_BUILTINS = (
    "hasattr", "iter", "next", "chr", "ord", "bytes", "format", "frozenset", "callable",
    "NotImplementedError", "StopIteration", "OverflowError", "UnicodeError", "AssertionError", "NameError",
    "OSError", "ArithmeticError", "LookupError", "BaseException", "staticmethod", "classmethod", "property",
    "super", "slice", "hash", "complex",
)  # fmt: skip


def _builtins() -> dict:
    import builtins

    names = dict(child.SAFE_BUILTINS)
    for n in _EXTRA_BUILTINS:
        names[n] = getattr(builtins, n)
    names["__build_class__"] = builtins.__build_class__  # fuer "class"
    names["__import__"] = _allowed_import
    return names


def _allowed_import(name, globals=None, locals=None, fromlist=(), level=0):
    top = name.split(".")[0]
    if level != 0 or (top not in SKILL_IMPORTS and top not in child._RUNTIME_IMPORTS):
        raise ImportError(f"Import von '{name}' ist nicht erlaubt.")
    return __import__(name, globals, locals, fromlist, level)


def main() -> None:
    job = json.loads(sys.stdin.read())
    out: dict
    try:
        child._limits(job["memory_mb"], job["cpu_s"])
        import numpy as np
        import pandas as pd

        code = compile(job["code"], "<skill>", "exec")
        # Erlaubte Module vor dem Audit-Hook laden: danach duerfen sie nichts mehr nachladen
        for mod in sorted(SKILL_IMPORTS):
            if re.search(rf"\b{mod}\b", job["code"]):
                __import__(mod)
        child._install_hook(child._roots())
        outputs: dict = {}
        scope = {
            "__builtins__": _builtins(),
            "__name__": "skill",
            "args": job.get("args") or {},
            "skill_files": dict(job.get("files") or {}),
            "outputs": outputs,
            "pd": pd,
            "np": np,
            "result": None,
        }
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            exec(code, scope)  # noqa: S102 - bewusst: geprueft, begrenzt, isoliert
        shown = scope.get("result")
        out = {
            "ok": True,
            "output": format_report(buf.getvalue().strip(), shown)
            if (buf.getvalue().strip() or shown is not None or not outputs)
            else "",
            "files": [{"name": str(k), "content": str(v)} for k, v in outputs.items()],
        }
    except SystemExit:
        raise
    except MemoryError:
        out = {"ok": False, "error": "FEHLER: Speicherlimit erreicht."}
    except BaseException as e:  # noqa: BLE001 - alles dem Modell als Text melden
        out = {"ok": False, "error": f"FEHLER im Skript: {type(e).__name__}: {e}"}
    child._emit(out)


if __name__ == "__main__":
    main()
