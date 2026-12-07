"""Plotly-Diagramme aus der Sandbox: pruefen, bereinigen, fuer die Anzeige zusammenfassen.

Der Worker liefert nur Daten (``data`` und ``layout``), keine Bilder. Gezeichnet wird im Browser
(plotly.js, Bundle ``cartesian``). Darum sind nur dessen Diagrammtypen erlaubt, und alles, was der Browser
nachladen oder abspielen koennte (Bild-URLs, Animationen), wird entfernt.
"""

import base64
import json

import numpy as np

ALLOWED_TRACES = (
    "bar",
    "box",
    "contour",
    "heatmap",
    "histogram",
    "histogram2d",
    "histogram2dcontour",
    "pie",
    "scatter",
    "violin",
)
RENAMED_TRACES = {"scattergl": "scatter"}  # px.scatter wechselt ab 1000 Punkten auf WebGL
MAX_FIGURE_BYTES = 4 * 1024 * 1024
MAX_TRACES = 20
MAX_FIGURES = 3
# Schluessel, die der Browser sonst abspielen oder nachladen koennte
DROPPED_LAYOUT = ("template", "images", "updatemenus", "sliders", "newshape", "activeshape")


class FigureError(Exception):
    """Diagramm nicht darstellbar (Text ist fuer das Modell gedacht, damit es den Code anpasst)."""


def _title(layout: dict) -> str:
    title = layout.get("title")
    if isinstance(title, dict):
        title = title.get("text")
    return str(title).strip()[:120] if isinstance(title, str) else ""


def _length(value) -> int:
    """Laenge eines Datenfelds: Liste oder Plotly-Binaerfeld ``{"dtype", "bdata"[, "shape"]}``."""
    if isinstance(value, list):
        return len(value)
    if isinstance(value, dict) and isinstance(value.get("bdata"), str):
        try:
            count = len(base64.b64decode(value["bdata"])) // np.dtype(value["dtype"]).itemsize
        except (ValueError, TypeError):
            return 0
        shape = value.get("shape")
        if isinstance(shape, str):  # "rows, cols": die Zeilen zaehlen als Punkte
            first = shape.split(",")[0].strip()
            return int(first) if first.isdigit() else count
        return count
    return 0


def _points(trace: dict) -> int:
    for key in ("y", "x", "values", "z"):
        points = _length(trace.get(key))
        if points:
            return points
    return 0


def clean(spec: dict) -> dict:
    """Bereinigte Figur ``{"data": [...], "layout": {...}}``; ``FigureError`` bei Unzulaessigem."""
    if not isinstance(spec, dict) or not isinstance(spec.get("data"), list) or not spec["data"]:
        raise FigureError("Das Diagramm enthält keine Daten.")
    if len(spec["data"]) > MAX_TRACES:
        raise FigureError(f"Zu viele Datenreihen ({len(spec['data'])}, erlaubt {MAX_TRACES}).")
    data = []
    for trace in spec["data"]:
        if not isinstance(trace, dict):
            raise FigureError("Ungültige Datenreihe im Diagramm.")
        kind = RENAMED_TRACES.get(trace.get("type", "scatter"), trace.get("type", "scatter"))
        if kind not in ALLOWED_TRACES:
            raise FigureError(
                f"Diagrammtyp '{kind}' wird nicht unterstützt. Erlaubt: {', '.join(ALLOWED_TRACES)}."
            )
        data.append({**trace, "type": kind})
    layout = {k: v for k, v in (spec.get("layout") or {}).items() if k not in DROPPED_LAYOUT}
    out = {"data": data, "layout": layout}
    size = len(json.dumps(out, ensure_ascii=False))
    if size > MAX_FIGURE_BYTES:
        raise FigureError(
            f"Das Diagramm ist zu groß ({size // 1024} KB, erlaubt {MAX_FIGURE_BYTES // 1024} KB): "
            "aggregiere die Daten vorher (z. B. groupby) oder zeige weniger Punkte."
        )
    return out


def summary(number: int, spec: dict) -> str:
    """Satz fuer das Modell: es sieht nie die Werte, nur Art, Titel und Umfang."""
    kinds = ", ".join(dict.fromkeys(t["type"] for t in spec["data"]))
    points = sum(_points(t) for t in spec["data"])
    title = _title(spec["layout"])
    named = f" „{title}“" if title else ""
    return f"Diagramm {number}{named} ({kinds}, {points} Datenpunkte) wurde dem Nutzer angezeigt. Er sieht es bereits: erzeuge es nicht noch einmal, sondern erkläre die Aussage im Text."
