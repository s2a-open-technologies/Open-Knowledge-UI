"""sql_chart: SELECT im SQL-Worker, Zeilen direkt an den Pandas-Worker, Plotly-Figur nur zur Anzeige."""

import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.agent import document_agent
from app.agent.toolworker import client as wc
from app.knowledge.sql.tools import SqlTools
from app.rag import retrieval
from app.rag.retrieval import RetrievalScope
from tests import worker_support
from tool_worker.server import create_app

SRC = {"dialect": "sqlite", "database": "shop.db", "tables": ["orders"]}
TOKEN = worker_support.TOKEN


@pytest.fixture
def setup(db, sql_worker, monkeypatch, tmp_path):
    con = sqlite3.connect(sql_worker / "shop.db")
    con.executescript(
        "create table orders (id integer primary key, jahr integer, kunde text);"
        "insert into orders (jahr, kunde) values (2023,'Anna'),(2023,'Bernd'),(2024,'Anna');"
    )
    con.commit()
    con.close()
    worker_support.install(monkeypatch)  # Pandas-Worker im selben Prozess
    scope = RetrievalScope(("kb",), None, sql_sources=((1, "Shop", json.dumps(SRC)),))
    token = retrieval.set_scope(scope)
    yield scope
    retrieval._scope.reset(token)
    wc.set_override(None)


def chart(**kw):
    tool = {t.name: t for t in SqlTools().get_tools()}["sql_chart"]
    return tool.invoke(
        {
            "query": "select jahr, count(*) as n from orders group by jahr order by jahr",
            "code": "result = px.bar(df, x='jahr', y='n', title='Bestellungen je Jahr')",
            **kw,
        }
    )


def test_chart_shows_a_figure_but_the_model_gets_only_a_sentence(setup):
    text = chart()
    assert "Diagramm 1" in text and "Anna" not in text and "2023" not in text
    assert len(setup.figures) == 1
    figure = setup.figures[0]  # Zahlenreihen kodiert Plotly binaer (bdata): hier nur Typ und Titel pruefen
    assert figure["data"][0]["type"] == "bar"
    assert figure["layout"]["title"]["text"] == "Bestellungen je Jahr"


def test_chart_errors_are_text_and_draw_nothing(setup):
    assert chart(query="delete from orders").startswith("FEHLER")
    assert "nope" in chart(query="select nope from orders")
    assert chart(code="result = nonsense(df)").startswith("FEHLER")
    assert "keine Zeilen" in chart(query="select jahr from orders where id < 0")
    assert setup.figures == []


def test_chart_with_a_down_pandas_worker_says_so_without_the_address(setup):
    def down(*a, **k):
        raise ConnectionError("http://tool-worker:8090")

    wc.set_override(wc.ToolWorkerClient("http://x", "t", down))
    text = chart()
    assert text.startswith("FEHLER: Diagramme sind gerade nicht möglich") and "tool-worker:8090" not in text
    assert setup.figures == []


def test_chart_tool_needs_both_workers():
    class T:
        def __init__(self, name):
            self.name = name

    tools = [T("sql_chart"), T("sql_query")]
    names = lambda down: {t.name for t in document_agent.select_tools(tools, has_knowledge=True, has_sql=True, workers_down=down)}  # noqa: E731
    assert names(()) == {"sql_chart", "sql_query"}
    assert names(("pandas",)) == {"sql_query"}
    assert names(("sql",)) == set()
    assert "sql_chart" not in {t.name for t in document_agent.select_tools(tools, has_knowledge=True, has_sql=False)}


# --- Worker: Tabelle statt Datei ---------------------------------------------------
@pytest.fixture
def pandas_worker(tmp_path):
    return TestClient(create_app(TOKEN, str(tmp_path)))


def post(client, body):
    return client.post("/v1/pandas", json=body, headers={"Authorization": f"Bearer {TOKEN}"})


CODE = "result = df['n'].sum()"


def test_worker_evaluates_a_posted_table(pandas_worker):
    r = post(pandas_worker, {"table": {"columns": ["jahr", "n"], "rows": [[2023, 2], [2024, 1]]}, "code": CODE})
    assert r.status_code == 200 and r.json()["ok"] and "3" in r.json()["output"]


@pytest.mark.parametrize(
    "extra",
    [
        {"file": "a.csv"},  # Datei und Tabelle zugleich
        {"extra_files": ["b.csv"]},
        {"table": {"columns": [], "rows": []}},
        {"table": {"columns": ["a"], "rows": [[1, 2]]}},  # Zeilenbreite passt nicht
        {"table": {"columns": ["a"], "rows": "x"}},
        {"table": {"columns": [1], "rows": []}},
        {"table": {"columns": ["a"], "rows": [[1]] * 5001}},
    ],
)
def test_worker_refuses_unusable_tables(pandas_worker, extra):
    body = {"table": {"columns": ["jahr", "n"], "rows": [[2023, 2]]}, "code": CODE, **extra}
    assert post(pandas_worker, body).status_code == 400


def test_worker_still_needs_a_file_or_a_table(pandas_worker):
    assert post(pandas_worker, {"code": CODE}).status_code == 400
