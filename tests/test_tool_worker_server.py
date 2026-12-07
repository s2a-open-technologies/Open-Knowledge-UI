import os
import sqlite3

import pytest
from fastapi.testclient import TestClient

from tool_worker.server import create_app

TOKEN = "t" * 32


@pytest.fixture
def data(tmp_path):
    d = tmp_path / "data"
    (d / "knowledge_2").mkdir(parents=True)
    (d / "umsatz.csv").write_text("monat,betrag\njan,100\nfeb,250\n")
    (d / "knowledge_2" / "x.csv").write_text("a\n1\n")
    (d / "notiz.txt").write_text("hallo")
    (tmp_path / "ausserhalb.csv").write_text("x\n1\n")
    return d


@pytest.fixture
def client(data):
    return TestClient(create_app(TOKEN, str(data)))


def call(client, body, token=TOKEN):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return client.post("/v1/pandas", json=body, headers=headers)


def body(file="umsatz.csv", code="result = df['betrag'].sum()", **limits):
    return {
        "file": file,
        "code": code,
        "limits": {
            "timeout_s": 20,
            "memory_mb": 1024,
            "max_output_chars": 2000,
            **limits,
        },
    }


def test_empty_token_refuses_to_start(data):
    with pytest.raises(ValueError):
        create_app("", str(data))


def test_health_needs_no_token(client):
    assert client.get("/health").json()["status"] == "ok"


@pytest.mark.parametrize("token", [None, "falsch", "t" * 31])
def test_wrong_or_missing_token_is_401(client, token):
    assert call(client, body(), token).status_code == 401


def test_runs_code_on_an_allowed_file(client):
    r = call(client, body())
    assert (
        r.status_code == 200 and r.json()["ok"] is True and "350" in r.json()["output"]
    )


def test_subfolder_files_are_reachable_by_relative_path(client):
    assert (
        call(client, body("knowledge_2/x.csv", "result = df['a'].sum()")).status_code
        == 200
    )


@pytest.mark.parametrize(
    "file",
    [
        "../ausserhalb.csv",
        "/etc/passwd",
        "knowledge_2/../../ausserhalb.csv",
        "nicht_da.csv",
        "notiz.txt",
        "",
        "a\x00b.csv",
    ],
)
def test_paths_outside_or_unsupported_are_refused(client, file):
    assert call(client, body(file)).status_code in (400, 404)


def test_symlink_out_of_the_mount_is_refused(client, data, tmp_path):
    os.symlink(tmp_path / "ausserhalb.csv", data / "link.csv")
    assert call(client, body("link.csv")).status_code == 404


def test_blocked_code_returns_ok_false_with_message(client):
    j = call(client, body(code="import os")).json()
    assert j["ok"] is False and "blockiert" in j["error"]


def test_oversized_code_is_413(client):
    assert call(client, body(code="x=1\n" * 10000)).status_code == 413


@pytest.mark.parametrize(
    "bad",
    [{}, {"file": 1, "code": "x"}, {"file": "a.csv"}, {"file": "a.csv", "code": 3}],
)
def test_invalid_bodies_are_400(client, bad):
    assert call(client, bad).status_code == 400


def test_limits_are_capped_by_the_worker(data):
    seen = {}

    def fake(path, code, **kw):
        seen.update(kw)
        return {"ok": True, "output": "x"}

    c = TestClient(
        create_app(
            TOKEN,
            str(data),
            runner=fake,
            max_timeout_s=30,
            max_memory_mb=2048,
            max_output_chars=5000,
        )
    )
    call(c, body(timeout_s=9999, memory_mb=99999, max_output_chars=10**9))
    assert seen == {"timeout_s": 30, "memory_mb": 2048, "max_output_chars": 5000}


def test_errors_do_not_leak_internals(data):
    def boom(*a, **k):
        raise RuntimeError("/geheimer/pfad")

    c = TestClient(create_app(TOKEN, str(data), runner=boom))
    r = call(c, body())
    assert r.status_code == 500 and "geheimer" not in r.text


# --- Rolle sql -----------------------------------------------------------------


@pytest.fixture
def sqldir(tmp_path):
    d = tmp_path / "sqlite"
    d.mkdir()
    con = sqlite3.connect(d / "shop.db")
    con.executescript(
        "create table items (id integer primary key, name text, salary integer); insert into items (name, salary) values ('Stuhl', 5), ('Tisch', 7);"
    )
    con.commit()
    con.close()
    return d


@pytest.fixture
def sqlc(data, sqldir):
    return TestClient(create_app(TOKEN, str(data), role="sql", sqlite_dir=str(sqldir)))


def sql_call(client, action, body, token=TOKEN):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return client.post(f"/v1/sql/{action}", json=body, headers=headers)


def sql_body(**over):
    body = {
        "connection": {"dialect": "sqlite", "database": "shop.db"},
        "sql": "select name from items order by id",
        "allowed_tables": None,
        "blocked_columns": {},
        "limits": {"row_limit": 10, "timeout_s": 5, "max_cell_chars": 100},
    }
    body.update(over)
    return body


def test_roles_only_serve_their_own_endpoints(client, sqlc):
    assert (
        sql_call(client, "query", sql_body()).status_code == 404
    )  # pandas-Rolle kennt kein SQL
    assert call(sqlc, body()).status_code == 404  # sql-Rolle kennt kein pandas
    assert sqlc.get("/health").json()["role"] == "sql"


def test_sql_endpoints_need_the_token(sqlc):
    for token in (None, "falsch"):
        assert sql_call(sqlc, "query", sql_body(), token).status_code == 401


def test_sql_query_returns_rows(sqlc):
    j = sql_call(sqlc, "query", sql_body()).json()
    assert j == {
        "ok": True,
        "columns": ["name"],
        "rows": [["Stuhl"], ["Tisch"]],
        "truncated": False,
    }


def test_sql_rejections_and_db_errors_are_ok_false_with_text(sqlc):
    j = sql_call(sqlc, "query", sql_body(sql="delete from items")).json()
    assert j["ok"] is False and "SELECT" in j["error"]
    j = sql_call(sqlc, "query", sql_body(sql="select nope from items")).json()
    assert j["ok"] is False and "nope" in j["error"]


def test_blocked_columns_reach_the_engine(sqlc):
    j = sql_call(
        sqlc,
        "query",
        sql_body(sql="select salary from items", blocked_columns={"items": ["salary"]}),
    ).json()
    assert j["ok"] is False and "gesperrt" in j["error"]


def test_sql_schema_and_test(sqlc):
    s = sql_call(
        sqlc,
        "schema",
        {
            "connection": sql_body()["connection"],
            "allowed_tables": None,
            "blocked_columns": {"items": ["salary"]},
        },
    ).json()
    assert [c["name"] for c in s["tables"][0]["columns"]] == ["id", "name"]
    t = sql_call(sqlc, "test", {"connection": sql_body()["connection"]}).json()
    assert (
        t["ok"] is True
        and t["write_privilege"] is False
        and t["tables"][0]["name"] == "items"
    )


def test_sql_limits_are_capped_by_the_worker(data, sqldir):
    c = TestClient(
        create_app(TOKEN, str(data), role="sql", sqlite_dir=str(sqldir), max_rows=1)
    )
    j = sql_call(
        c,
        "query",
        sql_body(limits={"row_limit": 9999, "timeout_s": 5, "max_cell_chars": 100}),
    ).json()
    assert len(j["rows"]) == 1 and j["truncated"] is True


@pytest.mark.parametrize("bad", [{}, {"connection": "x"}, {"connection": {}, "sql": 3}])
def test_sql_invalid_bodies_are_400(sqlc, bad):
    assert sql_call(sqlc, "query", bad).status_code == 400


def test_sql_errors_never_contain_the_password(sqlc):
    body = sql_body(
        connection={
            "dialect": "postgresql",
            "host": "127.0.0.1",
            "port": 1,
            "database": "d",
            "user": "u",
            "password": "geheim123",
        }
    )
    text = sql_call(sqlc, "query", body).text
    assert "geheim123" not in text and "127.0.0.1" not in text


# --- Wertverzeichnis: distinct und profile --------------------------------------------------------
@pytest.fixture
def sqlc_goods(data, sqldir):
    con = sqlite3.connect(sqldir / "goods.db")
    con.executescript(
        "create table items (id integer primary key, name text, salary integer);"
    )
    con.executemany(
        "insert into items (name, salary) values (?, ?)",
        [("Stuhl", 1), ("Stuhl", 2), ("Tisch", 3)],
    )
    con.commit()
    con.close()
    return TestClient(
        create_app(TOKEN, str(data), role="sql", sqlite_dir=str(sqldir), max_distinct=2)
    )


def goods_body(**over):
    body = {
        "connection": {"dialect": "sqlite", "database": "goods.db"},
        "table": "items",
        "column": "name",
        "allowed_tables": None,
        "blocked_columns": {},
        "max_distinct": 100,
        "limits": {"timeout_s": 5, "max_cell_chars": 100},
    }
    body.update(over)
    return body


def test_distinct_endpoint_returns_values_and_caps_max_distinct(sqlc_goods):
    j = sql_call(sqlc_goods, "distinct", goods_body()).json()
    assert j["ok"] and j["values"][0] == ["Stuhl", 2] and j["too_many"] is False
    capped = sql_call(
        sqlc_goods, "distinct", goods_body(column="id", max_distinct=99999)
    ).json()
    assert (
        capped["too_many"] is True
    )  # Obergrenze des Workers (2) gilt, nicht die der Anfrage


def test_distinct_endpoint_validates_and_enforces_filters(sqlc_goods):
    assert (
        sql_call(
            sqlc_goods, "distinct", {"connection": goods_body()["connection"]}
        ).status_code
        == 400
    )
    j = sql_call(
        sqlc_goods,
        "distinct",
        goods_body(column="salary", blocked_columns={"items": ["salary"]}),
    ).json()
    assert j["ok"] is False and "gesperrt" in j["error"]


def test_profile_endpoint_lists_text_columns(sqlc_goods):
    j = sql_call(
        sqlc_goods,
        "profile",
        {
            "connection": goods_body()["connection"],
            "allowed_tables": None,
            "blocked_columns": {},
        },
    ).json()
    assert j["ok"] and [(c["table"], c["column"]) for c in j["columns"]] == [
        ("items", "name")
    ]


# --- Office-Umwandlung (Seitenvorschau von Word/ODT) ----------------------------------------
def office_call(client, payload, token=TOKEN):
    return client.post("/v1/office/to-pdf", json=payload, headers={"Authorization": f"Bearer {token}"})


def test_office_endpoint_converts_through_libreoffice_and_returns_base64(client, monkeypatch):
    import base64

    from tool_worker import office

    monkeypatch.setattr(office, "to_pdf", lambda raw, suffix, timeout_s=120: b"%PDF-" + raw + suffix.encode())
    r = office_call(client, {"suffix": ".DOCX", "data": base64.b64encode(b"abc").decode()})
    assert r.status_code == 200 and r.json()["ok"] is True
    assert base64.b64decode(r.json()["pdf"]) == b"%PDF-abc.docx"


def test_office_endpoint_reports_errors_and_validates_input(client, monkeypatch):
    import base64

    from tool_worker import office

    def fail(raw, suffix, timeout_s=120):
        raise office.OfficeError("Die Datei ließ sich nicht umwandeln")

    monkeypatch.setattr(office, "to_pdf", fail)
    ok = office_call(client, {"suffix": ".docx", "data": base64.b64encode(b"x").decode()})
    assert ok.json() == {"ok": False, "error": "Die Datei ließ sich nicht umwandeln"}
    assert office_call(client, {"suffix": ".docx", "data": "kein base64!"}).status_code == 400
    assert office_call(client, {"suffix": ".docx"}).status_code == 400
    assert office_call(client, {"suffix": ".docx", "data": "eA=="}, token="falsch").status_code == 401


def test_office_rejects_unknown_suffixes_and_missing_libreoffice(monkeypatch):
    import pytest as _pytest

    from tool_worker import office

    with _pytest.raises(office.OfficeError):
        office.to_pdf(b"x", ".exe")
    monkeypatch.setattr(office.shutil, "which", lambda name: None)
    with _pytest.raises(office.OfficeError, match="nicht installiert"):
        office.to_pdf(b"x", ".docx")


def test_the_sql_role_has_no_office_route_and_the_pandas_role_has_no_sql_route(data):
    import base64

    pandas = TestClient(create_app(TOKEN, str(data)))
    sql = TestClient(create_app(TOKEN, str(data), role="sql"))
    payload = {"suffix": ".docx", "data": base64.b64encode(b"x").decode()}
    assert office_call(sql, payload).status_code == 404
    assert pandas.post("/v1/sql/test", json={"connection": {}}, headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 404


def test_office_bodies_may_be_large_but_other_routes_stay_small(client):
    big = "A" * (2 * 1024 * 1024)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    assert client.post("/v1/pandas", json={"file": "x.csv", "code": big}, headers=headers).status_code == 413
    assert office_call(client, {"suffix": ".docx", "data": big}).status_code != 413


# --- extra_files (mehrere Tabellen) -----------------------------------------------------------
def test_extra_files_are_resolved_like_the_main_file_and_limited(client, data):
    ok = client.post(
        "/v1/pandas",
        json={
            "file": "umsatz.csv",
            "extra_files": ["knowledge_2/x.csv"],
            "code": "result = [df.shape, dfs['knowledge_2/x.csv'].shape]",
        },
        headers={"Authorization": f"Bearer {TOKEN}"},
    )
    assert ok.status_code == 200 and ok.json()["ok"] is True and "(2, 2), (1, 1)" in ok.json()["output"]
    for extra in (["../ausserhalb.csv"], ["/etc/passwd"], ["fehlt.csv"], ["notiz.txt"]):
        r = client.post(
            "/v1/pandas",
            json={"file": "umsatz.csv", "extra_files": extra, "code": "result = 1"},
            headers={"Authorization": f"Bearer {TOKEN}"},
        )
        assert r.status_code == 404, extra
    too_many = client.post(
        "/v1/pandas",
        json={"file": "umsatz.csv", "extra_files": ["umsatz.csv"] * 5, "code": "result = 1"},
        headers={"Authorization": f"Bearer {TOKEN}"},
    )
    assert too_many.status_code == 400
