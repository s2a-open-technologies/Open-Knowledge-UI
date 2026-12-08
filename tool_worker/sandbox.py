"""Pruefung und Start von Pandas-Code. Die Pruefung ist eine Schicht; die andere ist der Kindprozess
(Ressourcenlimits, Audit-Hook) im Container ohne Schluessel."""

import ast
import json
import os
import signal
import subprocess
import sys
import tempfile

BLOCKED_NAMES = {
    "__import__",
    "eval",
    "exec",
    "compile",
    "open",
    "getattr",
    "setattr",
    "delattr",
    "globals",
    "locals",
    "vars",
    "input",
    "breakpoint",
    "memoryview",
    "type",
    "help",
    "dir",
    "exit",
    "quit",
}
# Attribute, die Dateien lesen/schreiben oder Code ausfuehren (ausser den erlaubten to_*-Formen)
BLOCKED_ATTRS = {
    "get_field",
    "get_value",
    "vformat",
    "format_map",
    "Formatter",
    "convert_field",
    "load",
    "loads",
    "loadtxt",
    "genfromtxt",
    "fromfile",
    "fromregex",
    "memmap",
    "save",
    "savez",
    "savez_compressed",
    "savetxt",
    "eval",
    "system",
    "popen",
    "DataSource",
    "open_memmap",
}
ALLOWED_TO = {
    "to_string",
    "to_dict",
    "to_list",
    "to_numpy",
    "to_frame",
    "to_markdown",
    "to_datetime",
    "to_numeric",
    "to_timedelta",
    "to_period",
    "to_timestamp",
    "to_series",
    "to_records",
}


def check_code(code: str, skill: bool = False) -> str | None:
    """Fehlertext, wenn der Code nicht ausgefuehrt werden darf, sonst ``None``.

    ``skill=True`` (Skill-Skripte): Importe der Allowlist ``SKILL_IMPORTS`` sind erlaubt und ``json.loads`` auch;
    alles andere gilt wie bei Pandas-Code."""
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return f"FEHLER: Syntaxfehler in Zeile {e.lineno}: {e.msg}"
    for node in ast.walk(tree):
        bad = None
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if not skill:
                bad = "import"
            else:
                names = (
                    [a.name for a in node.names]
                    if isinstance(node, ast.Import)
                    else [node.module or ""] if node.level == 0 else [".relativ"]
                )
                wrong = next((n for n in names if n.split(".")[0] not in SKILL_IMPORTS), None)
                if wrong:
                    return (
                        f"FEHLER: Import von '{wrong}' ist nicht erlaubt. "
                        f"Erlaubt: {', '.join(sorted(SKILL_IMPORTS))}; pd und np sind schon geladen."
                    )
        elif isinstance(node, ast.Name) and (
            node.id in BLOCKED_NAMES or node.id.startswith("__")
        ):
            bad = node.id
        elif isinstance(node, ast.Attribute):
            a = node.attr
            if (
                a.startswith(("__", "read_"))
                or (a in BLOCKED_ATTRS and not (skill and a in SKILL_ALLOWED_ATTRS))
                or a.startswith("to_")
                and a not in ALLOWED_TO
            ):
                bad = a
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and "__" in node.value
        ):
            bad = "__"  # verhindert "{0.__class__}".format(...)
        if bad:
            hint = (
                " Es gibt keine import-Zeilen: pd, np, px, go, stats, sm und duckdb_sql sind schon geladen."
                if bad == "import"
                else ""
            )
            return f"FEHLER: '{bad}' ist aus Sicherheitsgründen blockiert.{hint}"
    return None


# Module, die Skill-Skripte importieren duerfen (reine Rechen- und Textmodule, kein Datei-, Netz- oder Prozesszugriff);
# pd und np sind schon geladen
SKILL_IMPORTS = frozenset(
    {
        "json", "re", "math", "statistics", "datetime", "csv", "textwrap", "collections", "itertools",
        "unicodedata", "difflib", "html", "base64", "hashlib", "functools", "decimal", "fractions",
    }
)  # fmt: skip
# Wie bei Pandas-Code, aber ``json.loads`` ist erlaubt (Skripte lesen JSON-Text)
SKILL_ALLOWED_ATTRS = frozenset({"loads"})


def format_report(printed: str, result) -> str:
    report = []
    if printed:
        report.append(f"Konsolenausgabe:\n{printed}")
    if result is not None:
        report.append(f"Ergebnis:\n{result}")
    if not report:
        return (
            "Code wurde ausgeführt, aber kein Ergebnis zurückgegeben.\n"
            "Tipp: Weise das Ergebnis der Variable 'result' zu, z. B.: result = df['Spalte'].sum()"
        )
    return "\n\n".join(report)


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n… (gekürzt auf {limit} Zeichen)"


def run_job(
    path: str,
    code: str,
    *,
    timeout_s: float,
    memory_mb: int,
    max_output_chars: int,
    extra_paths: tuple[str, ...] = (),
    names: tuple[str, ...] = (),
) -> dict:
    blocked = check_code(code)
    if blocked:
        return {"ok": False, "error": blocked}
    job = json.dumps(
        {
            "path": path,
            "paths": [path, *extra_paths],
            "names": list(names),
            "code": code,
            "memory_mb": memory_mb,
            "cpu_s": int(timeout_s) + 5,
        }
    )
    with tempfile.TemporaryDirectory() as tmp:
        env = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": tmp,
            "TMPDIR": tmp,
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "MALLOC_ARENA_MAX": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        child = os.path.join(os.path.dirname(__file__), "child.py")
        proc = subprocess.Popen(
            [sys.executable, "-I", child],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=tmp,
            env=env,
            close_fds=True,
            start_new_session=True,
        )
        try:
            out, _ = proc.communicate(job.encode(), timeout=timeout_s)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.communicate()
            return {
                "ok": False,
                "error": f"FEHLER: Zeitlimit von {timeout_s:g} s überschritten.",
            }
    try:
        data = json.loads(out.decode("utf-8", "replace"))
    except ValueError:
        return {
            "ok": False,
            "error": "FEHLER: Ausführung abgebrochen (Speicher- oder Rechenlimit erreicht).",
        }
    if data.get("ok"):
        done = {
            "ok": True,
            "output": _truncate(data.get("output", ""), max_output_chars),
        }
        if data.get("figures"):
            done["figures"] = data["figures"]
        return done
    return {
        "ok": False,
        "error": _truncate(data.get("error", "FEHLER: unbekannt"), max_output_chars),
    }


MAX_SKILL_FILES = 25
MAX_SKILL_BYTES = 2_500_000
MAX_OUTPUT_FILES = 5
MAX_OUTPUT_FILE_CHARS = 1_000_000


def run_skill(
    code: str,
    files: dict,
    args: dict,
    *,
    timeout_s: float,
    memory_mb: int,
    max_output_chars: int,
) -> dict:
    """Skill-Skript im Kindprozess ausfuehren (kein Dateizugriff, Import-Allowlist, Ergebnis nur als Text)."""
    blocked = check_code(code, skill=True)
    if blocked:
        return {"ok": False, "error": blocked}
    job = json.dumps(
        {
            "code": code,
            "files": files,
            "args": args,
            "memory_mb": memory_mb,
            "cpu_s": int(timeout_s) + 5,
        }
    )
    with tempfile.TemporaryDirectory() as tmp:
        env = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": tmp,
            "TMPDIR": tmp,
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "MALLOC_ARENA_MAX": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        child = os.path.join(os.path.dirname(__file__), "skill_child.py")
        proc = subprocess.Popen(
            [sys.executable, "-I", child],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=tmp,
            env=env,
            close_fds=True,
            start_new_session=True,
        )
        try:
            out, _ = proc.communicate(job.encode(), timeout=timeout_s)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.communicate()
            return {"ok": False, "error": f"FEHLER: Zeitlimit von {timeout_s:g} s überschritten."}
    try:
        data = json.loads(out.decode("utf-8", "replace"))
    except ValueError:
        return {"ok": False, "error": "FEHLER: Ausführung abgebrochen (Speicher- oder Rechenlimit erreicht)."}
    if not data.get("ok"):
        return {"ok": False, "error": _truncate(data.get("error", "FEHLER: unbekannt"), max_output_chars)}
    files_out = [
        {"name": f["name"], "content": f["content"][:MAX_OUTPUT_FILE_CHARS]}
        for f in (data.get("files") or [])[:MAX_OUTPUT_FILES]
        if isinstance(f, dict) and isinstance(f.get("name"), str) and isinstance(f.get("content"), str)
    ]
    return {"ok": True, "output": _truncate(data.get("output", ""), max_output_chars), "files": files_out}
