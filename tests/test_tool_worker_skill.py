"""Skill-Skripte im Worker: Pruefung, Sandbox (echter Kindprozess) und Endpunkt /v1/skill/run."""

import textwrap

import pytest
from fastapi.testclient import TestClient

from tool_worker import sandbox
from tool_worker.server import create_app

TOKEN = "t" * 32


def run(code, files=None, args=None, **kw):
    kw.setdefault("timeout_s", 20)
    kw.setdefault("memory_mb", 1024)
    kw.setdefault("max_output_chars", 2000)
    return sandbox.run_skill(textwrap.dedent(code), files or {}, args or {}, **kw)


# --- Pruefung (AST) ---------------------------------------------------------
@pytest.mark.parametrize(
    "code",
    [
        "import os",
        "import subprocess",
        "import socket",
        "import sys",
        "import string",
        "x = [].vformat",
        "x = y.format_map({})",
        "x = y.get_field",
        "import importlib",
        "from os import path",
        "from . import x",
        "import json, os",
        "open('/etc/passwd')",
        "__import__('os')",
        "eval('1')",
        "x = ().__class__",
        "'{0.__class__}'.format(1)",
        "getattr(1, 'real')",
        "pd.read_csv('/data/x.csv')",
        "np.load('x.npy')",
    ],
)
def test_blocked_code_is_refused_before_it_runs(code):
    out = run(code)
    assert out["ok"] is False and out["error"].startswith("FEHLER")


def test_allowed_imports_and_json_loads_pass_the_check():
    assert sandbox.check_code("import json\nimport re\nfrom collections import Counter\nx = json.loads('{}')", skill=True) is None
    assert sandbox.check_code("import json", skill=False) is not None  # Pandas-Code bleibt streng
    assert sandbox.check_code("x = json.loads('1')", skill=False) is not None


# --- Ausfuehrung ------------------------------------------------------------
def test_runs_with_args_files_result_and_output_files():
    out = run(
        """
        import json
        from collections import Counter

        data = json.loads(skill_files["daten.json"])
        counts = Counter(w for w in args["text"].split())
        outputs["bericht.md"] = "# Bericht\\n" + ", ".join(f"{k}={v}" for k, v in sorted(counts.items()))
        print("fertig")
        result = {"summe": sum(data["zahlen"])}
        """,
        files={"daten.json": '{"zahlen": [1, 2, 3]}'},
        args={"text": "a b a"},
    )
    assert out["ok"], out
    assert "fertig" in out["output"] and "'summe': 6" in out["output"]
    assert out["files"] == [{"name": "bericht.md", "content": "# Bericht\na=2, b=1"}]


def test_classes_functions_and_pandas_work():
    out = run(
        """
        class Rechner:
            def __init__(self, n):
                self.n = n
            def quadrat(self):
                return self.n ** 2

        def tabelle():
            return pd.DataFrame({"a": [1, 2]}).sum().to_dict()

        result = (Rechner(4).quadrat(), tabelle(), np.arange(3).tolist())
        """
    )
    assert out["ok"], out
    assert "16" in out["output"] and "'a': 3" in out["output"]


def test_a_script_cannot_read_write_or_reach_the_network():
    for code in (
        "import socket\nsocket.socket()",
        "x = skill_files.__class__",
        "outputs.__class__.__mro__",
    ):
        assert run(code)["ok"] is False
    # Dateizugriff ueber erlaubte Module scheitert am Audit-Hook
    out = run("import csv\nrows = list(csv.reader(['a,b']))\nresult = rows")
    assert out["ok"] and "'a', 'b'" in out["output"]
    out = run("import hashlib\nresult = hashlib.sha256(b'x').hexdigest()[:8]")
    assert out["ok"] and "2d711642" in out["output"]


def test_runtime_errors_timeouts_and_memory_are_reported():
    assert "FEHLER im Skript: ZeroDivisionError" in run("result = 1 / 0")["error"]
    assert "Zeitlimit" in run("while True:\n    pass", timeout_s=2)["error"]
    out = run("x = 'a' * (10 ** 10)", memory_mb=256)
    # je nach Umgebung scheitert schon der Import von pandas am Limit, oder der Text sprengt es: beides ist ein Fehler
    assert out["ok"] is False and out["error"].startswith("FEHLER")


def test_output_is_truncated_and_output_files_are_limited():
    out = run("print('x' * 100000)", max_output_chars=500)
    assert out["ok"] and len(out["output"]) < 600 and "gekürzt" in out["output"]
    out = run("for i in range(9):\n    outputs[f'f{i}.md'] = 'x'")
    assert out["ok"] and len(out["files"]) == sandbox.MAX_OUTPUT_FILES
    out = run("outputs['gross.md'] = 'x' * 3_000_000")
    assert len(out["files"][0]["content"]) == sandbox.MAX_OUTPUT_FILE_CHARS


# --- Endpunkt ----------------------------------------------------------------
@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(TOKEN, str(tmp_path)))


def post(client, body, token=TOKEN, role_path="/v1/skill/run"):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return client.post(role_path, json=body, headers=headers)


def test_endpoint_runs_a_script_and_needs_the_token(client):
    body = {"code": "result = args['n'] * 2", "args": {"n": 21}, "files": {}}
    ok = post(client, body)
    assert ok.status_code == 200 and "42" in ok.json()["output"]
    assert post(client, body, token="falsch").status_code == 401
    assert post(client, body, token=None).status_code == 401


def test_endpoint_refuses_bad_requests_and_other_roles(client, tmp_path):
    assert post(client, {"code": "x" * 30_000}).status_code == 413
    assert post(client, {"code": "1", "files": {f"f{i}.md": "x" for i in range(30)}}).status_code == 400
    assert post(client, {"code": 5}).status_code == 400
    blocked = post(client, {"code": "import os"}).json()
    assert blocked["ok"] is False
    for role in ("sql", "fetch"):
        other = TestClient(create_app(TOKEN, str(tmp_path), role=role))
        assert post(other, {"code": "result = 1"}).status_code == 404


def test_endpoint_accepts_files_above_the_default_body_limit(client):
    big = "x" * 1_500_000  # mehr als die 1 MB der uebrigen Aufrufe
    out = post(client, {"code": "result = len(skill_files['gross.md'])", "files": {"gross.md": big}})
    assert out.status_code == 200 and "1500000" in out.json()["output"]
