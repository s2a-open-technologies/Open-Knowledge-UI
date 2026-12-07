"""Kindprozess: laedt die Datei, schaltet Beschraenkungen scharf und fuehrt den Code aus.

Laeuft mit ``python -I``. Ergebnis als eine JSON-Zeile auf dem echten stdout.
"""

import contextlib
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_REAL_STDOUT = sys.__stdout__

READ_ALLOWED = (
    "/proc/cpuinfo",
    "/proc/meminfo",
    "/proc/self/",
    "/sys/devices/system/cpu",
    "/etc/localtime",
    "/usr/share/zoneinfo",
    "/dev/urandom",
    "/dev/null",
    "/etc/mime.types",
)
DENY_PREFIXES = (
    "socket.",
    "ctypes.",
    "subprocess.",
    "os.exec",
    "os.spawn",
    "os.posix_spawn",
    "os.fork",
)
DENY_EVENTS = {
    "os.system",
    "os.remove",
    "os.rename",
    "os.mkdir",
    "os.rmdir",
    "os.chmod",
    "os.chown",
    "os.symlink",
    "os.link",
    "os.truncate",
    "os.putenv",
    "os.kill",
    "pickle.find_class",
    "shutil.copyfile",
    "shutil.rmtree",
    "shutil.move",
}
WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC


def _roots() -> list[str]:
    import sysconfig

    roots = {sys.prefix, sys.base_prefix, sys.exec_prefix, sys.base_exec_prefix}
    roots.update(v for v in sysconfig.get_paths().values() if v)
    roots.update(p for p in sys.path if p)
    return [os.path.realpath(r) for r in roots if r and os.path.isdir(r)]


def _install_hook(roots: list[str]) -> None:
    def under(path: str) -> bool:
        real = os.path.realpath(path)
        if any(real == r or real.startswith(r + os.sep) for r in roots):
            return True
        return any(real.startswith(a) for a in READ_ALLOWED)

    def hook(event: str, args: tuple) -> None:
        if event == "open":
            path, mode, flags = args[0], args[1], args[2]
            if isinstance(path, int):
                return
            if isinstance(path, bytes):
                path = os.fsdecode(path)
            writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
                isinstance(flags, int) and flags & WRITE_FLAGS
            )
            if writing or not under(str(path)):
                raise PermissionError("Dateizugriff blockiert")
        elif event in ("os.listdir", "os.scandir"):
            p = args[0]
            if p is not None and not under(
                os.fsdecode(p) if not isinstance(p, int) else "/"
            ):
                raise PermissionError("Dateizugriff blockiert")
        elif event in DENY_EVENTS or event.startswith(DENY_PREFIXES):
            raise PermissionError("Aktion blockiert")

    sys.addaudithook(hook)


def _limits(memory_mb: int, cpu_s: int) -> None:
    import resource

    mem = int(memory_mb) * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))


SAFE_BUILTINS = {
    n: __builtins__[n] if isinstance(__builtins__, dict) else getattr(__builtins__, n)
    for n in (
        "range",
        "len",
        "sum",
        "min",
        "max",
        "abs",
        "round",
        "sorted",
        "enumerate",
        "zip",
        "map",
        "filter",
        "list",
        "dict",
        "set",
        "tuple",
        "str",
        "int",
        "float",
        "bool",
        "print",
        "isinstance",
        "all",
        "any",
        "reversed",
        "divmod",
        "pow",
        "repr",
        "Exception",
        "ValueError",
        "KeyError",
        "TypeError",
        "RuntimeError",
        "IndexError",
        "AttributeError",
        "ZeroDivisionError",
    )
}
SAFE_BUILTINS.update({"True": True, "False": False, "None": None})

# Bibliotheken (z. B. ``Timestamp.strftime``) importieren zur Laufzeit selbst und nutzen dafuer die
# Builtins des aufrufenden Codes. Der Code des Modells erreicht ``__import__`` nie (der Namens-Check
# blockiert ``__``); hier nur die Module, die das Standardrechnen mit Datum und Zahlen braucht.
_RUNTIME_IMPORTS = frozenset({"time", "datetime", "calendar", "locale", "decimal", "math", "_strptime"})


def _runtime_import(name, globals=None, locals=None, fromlist=(), level=0):
    if level != 0 or name.split(".")[0] not in _RUNTIME_IMPORTS:
        raise ImportError(f"Import von '{name}' ist nicht erlaubt.")
    return __import__(name, globals, locals, fromlist, level)


SAFE_BUILTINS["__import__"] = _runtime_import


def _is_figure(obj) -> bool:
    return type(obj).__module__.startswith("plotly.") and hasattr(obj, "to_plotly_json")


def _collect_figures(scope: dict, shown) -> tuple[list, list]:
    """Diagramme aus ``fig`` bzw. ``result`` (Figur oder Liste von Figuren): ``(Figuren, Zeilen fuer das Modell)``."""
    from tool_worker import figures as fig_mod

    candidates = []
    for value in (shown, scope.get("fig")):
        items = value if isinstance(value, (list, tuple)) else [value]
        candidates += [v for v in items if _is_figure(v)]
    unique = list({id(v): v for v in candidates}.values())[: fig_mod.MAX_FIGURES]
    specs, lines = [], []
    for number, figure in enumerate(unique, start=1):
        try:
            spec = fig_mod.clean(json.loads(figure.to_json()))
        except fig_mod.FigureError as e:
            raise RuntimeError(f"Diagramm {number} nicht darstellbar: {e}") from None
        specs.append(spec)
        lines.append(fig_mod.summary(number, spec))
    return specs, lines


def _duckdb_helper(frames: list, memory_mb: int):
    """``duckdb_sql(abfrage)``: SQL nur ueber die geladenen Tabellen ``t1``, ``t2``, ... (kein Dateizugriff).

    Der AST-Check sieht den SQL-Text nicht. Darum ist der externe Zugriff in DuckDB selbst aus
    (``read_csv``, ``COPY``, ``ATTACH``, ``INSTALL``, ``LOAD`` scheitern) und die Konfiguration gesperrt.
    """
    import duckdb

    con = duckdb.connect(
        ":memory:",
        config={
            "enable_external_access": False,
            "autoinstall_known_extensions": False,
            "autoload_known_extensions": False,
            "threads": 1,
            "memory_limit": f"{max(64, memory_mb // 4)}MB",
        },
    )
    for number, frame in enumerate(frames, start=1):
        con.register(f"t{number}", frame)
    con.execute("SET lock_configuration = true")

    def duckdb_sql(query):
        if not isinstance(query, str):
            raise TypeError("duckdb_sql erwartet einen SQL-Text")
        return con.execute(query).df()

    return duckdb_sql


def main() -> None:
    job = json.loads(sys.stdin.read())
    out: dict
    try:
        _limits(job["memory_mb"], job["cpu_s"])
        import numpy as np
        import pandas as pd

        from tool_worker.frames import FrameError, load_frame
        from tool_worker.sandbox import format_report

        paths = job.get("paths") or [job["path"]]
        names = job.get("names") or list(paths)
        frames = []
        for path, name in zip(paths, names):
            try:
                frames.append(load_frame(path))
            except FrameError as e:
                raise SystemExit(_emit({"ok": False, "error": f"FEHLER: {name}: {e}"}))
        df = frames[0]
        if df.empty:
            raise SystemExit(
                _emit(
                    {
                        "ok": True,
                        "output": "Die Datei ist leer oder enthält keine Daten.",
                    }
                )
            )
        code = compile(job["code"], "<analyse>", "exec")
        # Nur laden, was der Code nennt (Import kostet Zeit) und vor dem Audit-Hook (spaeter kein Nachladen)
        extra: dict = {}
        wanted = {n for n in ("stats", "sm", "duckdb_sql", "px", "go") if re.search(rf"\b{n}\b", job["code"])}
        if "stats" in wanted:
            from scipy import stats

            extra["stats"] = stats
        if "sm" in wanted:
            import statsmodels.api as sm

            extra["sm"] = sm
        if "duckdb_sql" in wanted:
            extra["duckdb_sql"] = _duckdb_helper(frames, job["memory_mb"])
        if wanted & {"px", "go"}:
            import plotly.express as px
            import plotly.graph_objects as go

            extra["px"], extra["go"] = px, go
        _install_hook(_roots())
        scope = {
            "__builtins__": SAFE_BUILTINS,
            "df": df,
            "dfs": dict(zip(names, frames)),
            "pd": pd,
            "np": np,
            "result": None,
            **extra,
        }
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            exec(code, scope)  # noqa: S102 - bewusst: geprueft, begrenzt, isoliert
        shown = scope.get("result")
        figures, lines = _collect_figures(scope, shown)
        if figures and (shown is not None and _is_figure(shown) or isinstance(shown, (list, tuple))):
            shown = None  # das Diagramm steht nicht als Text im Ergebnis
        printed = buf.getvalue().strip()
        # Nur ein Diagramm, kein Text: der Tipp „result zuweisen“ waere hier irrefuehrend
        text = "" if figures and shown is None and not printed else format_report(printed, shown)
        if lines:
            text = (text + "\n\n" if text else "") + "\n".join(lines)
        out = {"ok": True, "output": text}
        if figures:
            out["figures"] = figures
    except SystemExit:
        raise
    except MemoryError:
        out = {"ok": False, "error": "FEHLER: Speicherlimit erreicht."}
    except BaseException as e:  # noqa: BLE001 - alles dem Modell als Text melden
        out = {
            "ok": False,
            "error": f"FEHLER bei der Ausführung: {type(e).__name__}: {e}\n\nKorrigiere den Code und versuche erneut.",
        }
    _emit(out)


def _emit(obj: dict) -> int:
    _REAL_STDOUT.write(json.dumps(obj))
    _REAL_STDOUT.flush()
    return 0


if __name__ == "__main__":
    main()
