import pytest

from app.chat.compaction import clean_history_text
from tool_worker import figures, sandbox


def bar(**extra):
    return {"data": [{"type": "bar", "x": ["a", "b"], "y": [1, 2]}], "layout": {"title": {"text": "Umsatz"}, **extra}}


def test_clean_keeps_allowed_types_and_drops_unsafe_layout_parts():
    out = figures.clean(bar(images=[{"source": "https://x/y.png"}], updatemenus=[{}], template={"a": 1}, height=300))
    assert out["layout"]["height"] == 300
    for key in figures.DROPPED_LAYOUT:
        assert key not in out["layout"]


def test_scattergl_becomes_scatter():
    out = figures.clean({"data": [{"type": "scattergl", "x": [1], "y": [1]}]})
    assert out["data"][0]["type"] == "scatter"


@pytest.mark.parametrize(
    "spec",
    [
        {},
        {"data": []},
        {"data": [{"type": "scatter3d", "x": [1]}]},
        {"data": ["x"]},
        {"data": [{"type": "bar"}] * (figures.MAX_TRACES + 1)},
        {"data": [{"type": "bar", "y": ["x" * 100] * 50_000}]},
    ],
)
def test_clean_rejects_unusable_figures(spec):
    with pytest.raises(figures.FigureError):
        figures.clean(spec)


def test_summary_gives_the_model_no_values():
    text = figures.summary(1, figures.clean(bar()))
    assert "Umsatz" in text and "bar" in text and "2 Datenpunkte" in text
    assert "1" not in text.replace("Diagramm 1", "").replace("2 Datenpunkte", "")


@pytest.fixture
def csv(tmp_path):
    p = tmp_path / "u.csv"
    p.write_text("kunde,umsatz\nA,100\nB,250\nA,50\n", encoding="utf-8")
    return str(p)


def run(csv, code):
    return sandbox.run_job(csv, code, timeout_s=60, memory_mb=1024, max_output_chars=2000)


def test_plotly_figure_is_returned_as_data_and_the_text_only_describes_it(csv):
    out = run(csv, "result = px.bar(df, x='kunde', y='umsatz', title='Umsatz je Kunde')")
    assert out["ok"] is True and len(out["figures"]) == 1
    assert out["figures"][0]["data"][0]["type"] == "bar"
    assert "Diagramm 1" in out["output"] and "Umsatz je Kunde" in out["output"]
    assert "250" not in out["output"]  # keine Werte im Text fuers Modell


def test_fig_variable_and_print_output_work_too(csv):
    out = run(csv, "fig = go.Figure(go.Scatter(x=[1, 2], y=[3, 4]))\nprint('hallo')")
    assert out["ok"] is True and len(out["figures"]) == 1 and "hallo" in out["output"]


def test_unsupported_oversized_and_file_writing_figures_fail_with_a_hint(csv):
    out = run(csv, "result = go.Figure(go.Scatter3d(x=[1], y=[1], z=[1]))")
    assert out["ok"] is False and "scatter3d" in out["error"]
    out = run(csv, "result = px.scatter(x=['x' * 1000] * 5000, y=list(range(5000)))")
    assert out["ok"] is False and "zu groß" in out["error"]
    out = run(csv, "fig = px.line(df, x='kunde', y='umsatz')\nfig.write_html('/tmp/x.html')")
    assert out["ok"] is False
    assert "figures" not in run(csv, "result = 1")


def test_history_cleanup_removes_the_figure_block():
    text = 'Antwort\n\n<tools>[]</tools>\n\n<sources>[]</sources>\n\n<figures>[{"data": []}]</figures>'
    assert clean_history_text(text) == "Antwort"


def test_points_are_counted_for_plotly_binary_arrays_too(csv):
    out = run(csv, "result = px.line(df, x='kunde', y='umsatz')")
    assert out["ok"] is True and "0 Datenpunkte" not in out["output"]
    assert "3 Datenpunkte" in out["output"]
    assert "nicht noch einmal" in out["output"]
