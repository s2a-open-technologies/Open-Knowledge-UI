# Tool-Worker

Der Tool-Worker führt Code, fremde Programme und Abrufe aus dem Internet getrennt von der App aus. Er hat drei Rollen im selben Image:

- **`pandas`** (Dienst `tool-worker`): Auswertungen auf CSV/Excel (`run_pandas`) mit Pandas, NumPy, SciPy, statsmodels, DuckDB und Plotly-Diagrammen sowie die Office-Umwandlung (LibreOffice) für die Seitenvorschau und den PDF-Download. Ohne Netz.
- **`sql`** (Dienst `tool-worker-sql`): nur lesende Abfragen an fremde Datenbanken (siehe unten und `docs/sql-knowledge.md`).
- **`fetch`** (Dienst `tool-worker-fetch`, der „Netz-Worker“): holt Webseiten für DeepResearch und startet MCP-Server als Prozess (`npx`/`uvx`, siehe unten).

Die App (Rechte, Chat, Schlüssel, Datenbank) und der Worker teilen nichts außer einem Token und einem lesenden Datenordner.

## Image

`tool_worker/Dockerfile`: `python:3.14-slim-bookworm`, rund 1 GB. Enthalten sind pandas, numpy, openpyxl, **duckdb, scipy, statsmodels, plotly**, **httpx und trafilatura** (Abruf), FastAPI/Uvicorn, die SQL-Treiber (psycopg, pymysql, pymssql, sqlalchemy, sqlglot) und **LibreOffice Writer** mit metrikgleichen Schriften (Liberation, Carlito, Caladea, DejaVu). Entfernt sind die `tests`-Ordner der Pakete sowie Galerie und Vorlagen von LibreOffice. Alpine ist nicht möglich (musl: für NumPy/SciPy/DuckDB/psycopg-binary/pymssql gibt es unter Python 3.14 keine fertigen Wheels), vorkompilierte `.pyc` würden das Image nur vergrößern. Wheels liegen für amd64 und arm64 vor. Nach jedem Update dieser Pakete oder des Dockerfiles: `docker compose build tool-worker`.

## Sicherheitsmodell

Zwei Schichten, die jede für sich halten sollen:

1. **Prüfung (AST)** vor dem Start: keine Importe, keine Namen oder Attribute mit `__`, keine Zeichenketten mit `__` (verhindert `"{0.__class__}".format(...)`), kein `open`, `eval`, `exec`, `compile`, `getattr`, `type` u. a., keine `read_*`-Funktionen und keine schreibenden `to_*`-Funktionen. Erlaubt sind `df`, `dfs`, `pd`, `np`, `stats` (SciPy), `sm` (statsmodels), `duckdb_sql`, `px`/`go` (Plotly) und `result`. Die Module sind als Variablen vorgeladen (nur wenn der Code den Namen nennt, immer vor dem Audit-Hook), Importe bleiben gesperrt.
2. **Kapselung:** ein eigener Kindprozess je Aufruf mit Speicher-, CPU- und Dateigrößenlimit, Wall-Clock-Zeitlimit (Kill der Prozessgruppe), Audit-Hook (kein Lesen außerhalb des Python-Verzeichnisbaums, kein Schreiben, keine Sockets, keine Unterprozesse) und gekürzter Ausgabe. Der Container läuft nicht als root, mit `read_only`, `cap_drop: ALL`, `no-new-privileges`, Speicher-/PID-Limits, einem Netz ohne Ausgang (`internal: true`) und den Daten nur lesend.

Der Worker kennt weder die App-Datenbank noch Qdrant, LLM-Schlüssel, Sitzungen oder den PII-Filter. Er bekommt je Aufruf einen Dateinamen relativ zu seinem Datenordner (optional bis zu vier weitere in `extra_files`), den Code und Limits.

### Grenzen (ehrlich)

- Audit-Hooks und AST-Prüfung sind keine vollständige Sandbox. Die Isolation trägt der Container, nicht die Prüfung allein.
- `internal: true` in Compose verhindert den Weg nach außen für Container in diesem Netz, ist aber keine Firewall. Strenges Filtern des Ausgangs braucht die Firewall des Hosts.
- Die Dateien im Datenvolume müssen für den Benutzer 10001 lesbar sein.
- `duckdb_sql` führt SQL-Text aus, den die AST-Prüfung nicht sieht. Der Schutz sind die DuckDB-Einstellungen: `enable_external_access=false` (kein `read_csv`, `COPY`, `ATTACH`, `INSTALL`, `LOAD`), gesperrte Konfiguration, ein Thread, Speicherlimit. Es kennt nur die geladenen Tabellen `t1`, `t2`, …
- Diagramme: Die Antwort von `/v1/pandas` enthält bei Plotly-Figuren zusätzlich `figures` (Liste von `{data, layout}`, bereinigt und auf 4 MB begrenzt; nur Diagrammtypen des plotly.js-Bundles „cartesian“). Der Text in `output` beschreibt sie nur. Der Worker erzeugt keine Bilder.
- `MALLOC_ARENA_MAX=1` im Kindprozess: ohne diese Einstellung reservieren DuckDB-Threads Adressraum und scheitern sporadisch am Adressraum-Limit (`RLIMIT_AS`).
- `preview_data` liest Dateien weiterhin in der App (es führt keinen Code aus).

## Betrieb

| Variable | Wo | Bedeutung |
|---|---|---|
| `TOOL_WORKER_TOKEN` (oder `_FILE`) | App und Worker | gemeinsames Geheimnis, Pflicht (ohne startet der Worker nicht; Compose bricht ab) |
| `TOOL_WORKER_DATA_DIR` | Worker | Datenordner im Container, Standard `/data` |
| `TOOL_WORKER_MAX_TIMEOUT_S`, `TOOL_WORKER_MAX_MEMORY_MB` | Worker | Obergrenzen, die die App nicht überschreiben kann |

In der Datenbank (Administration › Tools › Tool-Worker): `TOOL_WORKER_URL` (Standard `http://tool-worker:8090`), `PANDAS_TIMEOUT_S` (30), `PANDAS_MAX_MEMORY_MB` (1024), `PANDAS_MAX_OUTPUT_CHARS` (20000).

Ist ein Worker nicht erreichbar, läuft der Chat weiter, und die Funktionen dieses Workers werden dem Modell gar nicht erst angeboten (`run_pandas`, `sql_chart` ohne Pandas- oder SQL-Worker, SQL-Werkzeuge ohne SQL-Worker, DeepResearch ohne Abruf-Worker); fällt er mitten im Aufruf aus, meldet das Werkzeug „nicht verfügbar“. Der PDF-Download einer Ablage „PDF-Erzeugung gerade nicht möglich“, und beim Einlesen von Word/ODT entfallen die Seitenbilder (das Dokument wird trotzdem eingelesen, die Warnung steht im Log). Es gibt keine Ausführung in der App als Rückfall.

Ressourcen: DuckDB bekommt höchstens ein Viertel von `PANDAS_MAX_MEMORY_MB` und einen Thread; LibreOffice läuft im selben Container mit denselben Beschränkungen (`read_only`, `cap_drop: ALL`, `no-new-privileges`, tmpfs `/tmp` mit `noexec`, 128 PIDs) und braucht dafür nichts außer `/tmp`. Geprüft mit der Compose-Konfiguration: eine docx wird in etwa einer Sekunde umgewandelt.

## Schnittstelle (JSON über HTTP, nur im internen Netz)

Alle `/v1/*`-Aufrufe brauchen `Authorization: Bearer <TOOL_WORKER_TOKEN>`.

### `GET /health`

Ohne Anmeldung. `200 {"status": "ok", "version": "0.1.0"}`

### `POST /v1/pandas`

```bash
curl -s -H "Authorization: Bearer $TOOL_WORKER_TOKEN" -H "Content-Type: application/json" \
  -d '{"file":"knowledge_2/umsatz.csv","code":"result = df[\"betrag\"].sum()",
       "limits":{"timeout_s":30,"memory_mb":1024,"max_output_chars":20000}}' \
  http://tool-worker:8090/v1/pandas
```

Im Code stehen als Variablen bereit (Importe sind gesperrt):

| Name | Inhalt |
|---|---|
| `df` | die Tabelle aus `file` (CSV, XLSX, XLS) |
| `dfs` | Dict Dateiname → DataFrame (alle Dateien der Anfrage) |
| `pd`, `np` | Pandas, NumPy |
| `stats` | `scipy.stats` (Tests, Verteilungen, `linregress`) |
| `sm` | `statsmodels.api` (OLS, Zeitreihen) |
| `duckdb_sql("SELECT …")` | SQL über die Tabellen `t1` (= `file`), `t2`, … (= `extra_files`), liefert einen DataFrame; kein Dateizugriff |
| `px`, `go` | `plotly.express`, `plotly.graph_objects`: die Figur `result` oder `fig` zuweisen |

Die Module werden nur geladen, wenn der Code den Namen nennt.

Beispiel Diagramm: `result = px.line(df.groupby(["monat","region"], as_index=False)["umsatz"].sum(), x="monat", y="umsatz", color="region", title="Umsatz je Region")`. Die Antwort enthält dann `"figures": [{"data": [...], "layout": {...}}]`, und `output` einen Satz wie „Diagramm 1 „Umsatz je Region“ (scatter, 24 Datenpunkte) wurde dem Nutzer angezeigt. …“. Zulässig sind die Typen bar, box, contour, heatmap, histogram, histogram2d, histogram2dcontour, pie, scatter (und `scattergl`, das zu `scatter` wird) sowie violin; höchstens 20 Datenreihen, 4 MB je Diagramm, 3 Diagramme je Aufruf. Bild-URLs, Animationen und Vorlagen werden entfernt. Fehler (3D, zu groß, …) kommen als `ok: false` mit Hinweis, damit das Modell den Code anpassen kann.
| Status | Bedeutung |
|---|---|
| 200 `{"ok": true, "output": "...", "figures": [...]}` | Ausgeführt; `output` enthält Konsole und `result`, `figures` nur bei Diagrammen |
| 200 `{"ok": false, "error": "FEHLER: ..."}` | Code blockiert, Fehler im Code, Zeit- oder Speicherlimit |
| 400 | Ungültige Anfrage |
| 401 | Token fehlt oder falsch |
| 400 | auch: mehr als 4 `extra_files` |
| 404 | Datei nicht verfügbar (außerhalb des Datenordners, falscher Typ, nicht vorhanden), auch für `extra_files` |
| 413 | Code länger als 20 000 Zeichen |
| 500 | Interner Fehler (ohne Details in der Antwort) |

Statt `file` kann der Aufruf `table` mitschicken (`{"columns": [...], "rows": [[...], ...]}`, höchstens 100 Spalten und 5000 Zeilen): die App nutzt das für `sql_chart`, das Ergebnis einer SQL-Abfrage direkt auswertet und zeichnet. Genau eines von `file` und `table` ist Pflicht, `table` und `extra_files` schließen sich aus (sonst 400). Der Worker legt die Tabelle nur für die Dauer des Laufs als CSV in ein Wegwerf-Verzeichnis; sie liegt nie im Datenordner.

`extra_files` (optional, bis zu 4) sind weitere Tabellen: `df` und `t1` = `file`, `t2`, `t3`, … = `extra_files` in der angegebenen Reihenfolge, `dfs` = Dict Dateiname → DataFrame. `file` ist relativ zum Datenordner (`umsatz.csv`, `knowledge_2/tabelle.csv`). Die App entscheidet, welche Dateien eine Anfrage nutzen darf; der Worker lehnt jeden Pfad außerhalb seines Mounts ab. Die Limits werden vom Worker auf seine eigenen Obergrenzen gekappt.

### `POST /v1/skill/run` (Skill-Skripte)

Führt das Python-Skript eines Skills aus (Pandas-Rolle, kein Netz). Body: `code`, `files` (Textdateien des Skills, Pfad → Inhalt, höchstens 25 Dateien und 2,5 MB), `args` (JSON-Objekt), `limits`. Antwort: `{"ok": true, "output": "...", "files": [{"name", "content"}]}` oder `{"ok": false, "error": "..."}`. Der Worker bekommt alles inline und liest nichts vom Datenordner.

Im Skript stehen `args`, `skill_files` (nur lesend), `outputs` (Dateiname → Markdown, höchstens 5 Dateien à 1 MB), `result`, `pd` und `np`. Importiert werden dürfen nur `json, re, math, statistics, datetime, csv, textwrap, collections, itertools, unicodedata, difflib, html, base64, hashlib, functools, decimal, fractions`; `open`, `os`, `sys`, `subprocess`, `socket`, `eval`/`exec` und `__`-Zugriffe sind gesperrt (AST-Prüfung, dazu Audit-Hook und Ressourcenlimits wie bei `/v1/pandas`). Grenze, ehrlich: AST-Prüfung und Audit-Hook sind keine vollständige Sandbox, die Isolation trägt der Container (`read_only`, `cap_drop: ALL`, internes Netz). Die App ruft das nur auf, wenn die Administration Skripte erlaubt (`SKILL_SCRIPTS_ENABLED`).

### `POST /v1/office/to-pdf` (Seitenvorschau)

Wandelt Word/ODT mit LibreOffice in ein PDF um. Die App nutzt das für die Seitenbilder der Dokument-Vorschau beim Einlesen und für den PDF-Download von Ablagen (`GET /api/summaries/<datei>/download-pdf`, Word → PDF). LibreOffice liegt im Worker-Image, nicht im App-Image. Läuft in der Pandas-Rolle: ohne Netz, nicht als root. Die Datei wird nicht gespeichert, der Arbeitsordner liegt in `/tmp` und wird nach der Umwandlung gelöscht.

```bash
curl -s -H "Authorization: Bearer $TOOL_WORKER_TOKEN" -H "Content-Type: application/json" \
  -d '{"suffix":".docx","data":"<Base64 der Datei>"}' http://tool-worker:8090/v1/office/to-pdf
```

| Status | Bedeutung |
|---|---|
| 200 `{"ok": true, "pdf": "<Base64>"}` | Umgewandelt |
| 200 `{"ok": false, "error": "..."}` | Typ nicht unterstützt (`.docx`, `.doc`, `.odt`), LibreOffice fehlt, Datei nicht umwandelbar oder Zeitlimit (120 s) |
| 400 / 401 | Ungültige Anfrage / Token fehlt oder falsch |
| 413 | Anfrage größer als 64 MiB (Base64) |

## Rolle `sql` (SQL-Knowledge)

Dasselbe Image läuft mit `TOOL_WORKER_ROLE=sql` als zweiter Dienst `tool-worker-sql`. Er bedient nur `/v1/sql/*` (die Pandas-Rolle nur `/v1/pandas` und `/v1/office/*`; die jeweils andere antwortet 404). Er hängt im Netz `sql-worker-net` (mit Ausgang zu den Datenbanken), der Pandas-Worker bleibt ohne Ausgang.

| Endpunkt | Zweck | Antwort |
|---|---|---|
| `POST /v1/sql/test` | Verbindung, Version, Tabellen, Schreibrecht-Warnung | `{"ok": true, "version", "tables": [{name, columns}], "write_privilege"}` |
| `POST /v1/sql/schema` | Schema (gefiltert nach Freigaben) | `{"ok": true, "tables": [...]}` |
| `POST /v1/sql/query` | eine SELECT-Abfrage | `{"ok": true, "columns", "rows", "truncated"}` |

Körper: `{"connection": {dialect, host, port, instance, database, user, password, schema}, "allowed_tables": [..]|null, "blocked_columns": {tabelle: [spalte]}, "sql": "...", "limits": {"row_limit", "timeout_s", "max_cell_chars"}}`. Prüfungs- und Datenbankfehler kommen als `200 {"ok": false, "error": "..."}`, ohne Adresse und Zugangsdaten.

Zusätzlich für das Wertverzeichnis: `POST /v1/sql/distinct` (`table`, `column`, `max_distinct`; liefert `{"values": [[wert, anzahl], ...], "too_many": bool}`, bei mehr als `max_distinct` verschiedenen Werten `too_many` ohne Werte) und `POST /v1/sql/profile` (Textspalten der freigegebenen Tabellen mit `rows`, `distinct`, `non_null`). Beide laufen durch dieselbe SQL-Prüfung; `max_distinct` wird auf `TOOL_WORKER_MAX_DISTINCT` (100000) gekappt.

Umgebung (Rolle sql): `TOOL_WORKER_ROLE=sql`, `TOOL_WORKER_SQLITE_DIR` (Standard `/sqlite`, lesend), `TOOL_WORKER_MAX_ROWS` (1000), `TOOL_WORKER_MAX_SQL_TIMEOUT_S` (60). Einstellungen der App (DB): `SQL_WORKER_URL`, `SQL_ROW_LIMIT`, `SQL_TIMEOUT_S`, `SQL_MAX_CELL_CHARS`, `SQL_PROMPT`. Siehe `docs/sql-knowledge.md`.

## Rolle `fetch` (DeepResearch)

Dritter Dienst `tool-worker-fetch` (`TOOL_WORKER_ROLE=fetch`). Er bedient nur `POST /v1/fetch` und `POST /v1/mcp`; die anderen Rollen antworten dort 404, er selbst auf `/v1/pandas`, `/v1/office/*` und `/v1/sql/*` ebenso. Er hängt als einziger Dienst im Netz `fetch-worker-net`: Ausgang ins Internet, aber kein Weg zu Postgres, Qdrant, Redis, den anderen Workern oder der App-Oberfläche. Die App ruft nie selbst fremde Adressen ab.

Körper: `{"url": "https://…", "limits": {"timeout_s": 15, "max_chars": 200000}}`. Antwort `200`:

```json
{"ok": true, "url": "…", "final_url": "…", "domain": "…", "title": "…", "author": null, "published": "2026-03-01",
 "language": "de", "http_status": 200, "content_type": "text/html", "markdown": "…", "truncated": false,
 "content_hash": "<sha256 des Markdowns>"}
```

Bei einem PDF (`Content-Type: application/pdf`, Inhalt beginnt mit `%PDF-`, höchstens 25 MB) ist `content_type` `application/pdf`, `markdown` leer und das Feld `pdf` enthält die Datei als Base64; `title` ist der Dateiname, `content_hash` der SHA-256 der Datei. Der Worker liest das PDF nicht selbst: die App liest es wie einen Upload ein.

Nicht abrufbare Seiten kommen als `200 {"ok": false, "error": "…"}` (Text für das Modell, ohne interne Adressen).

**Schutz (Quelle: `tool_worker/fetch.py`, Tests `tests/test_tool_worker_fetch.py`):**

- Das Ziel wird selbst aufgelöst; **jede** Adresse muss öffentlich sein (nicht Loopback, privat, Link-Local, CGNAT, Multicast, Metadaten wie `169.254.169.254`/`100.100.100.200`/`fd00:ec2::254`, auch nicht als IPv4-in-IPv6, NAT64 oder 6to4). Verbunden wird auf die geprüfte Adresse (Host-Header und SNI bleiben der Hostname, das Zertifikat wird dagegen geprüft): kein zweites DNS, also kein Rebinding.
- Nur `http`/`https` auf Port 80/443, keine Zugangsdaten in der Adresse.
- Weiterleitungen folgt der Code selbst (höchstens 3) und prüft jedes Ziel neu.
- Zeit (Gesamtfrist) und Größe (beim Lesen, Standard 5 MB, bei PDF 25 MB) sind begrenzt; nur Text, HTML und PDF (keine Bilder). `robots.txt` wird beachtet (nicht erreichbar oder fehlend = erlaubt). Ehrlicher User-Agent `OpenKnowledgeUI-Research`.
- Kein JavaScript: die Seite wird nicht ausgeführt, trafilatura holt nur den Haupttext (Menü, Fuß, Werbung entfallen) als Markdown samt Titel, Autor, Datum, Sprache.

**Was die App zusätzlich erzwingt** (`app/agent/tools/research.py`): abgerufen wird nur, was `web_search_tool` in diesem Request geliefert hat oder der Nutzer selbst in die Nachricht geschrieben hat; es wird ausschließlich in das Knowledge geschrieben, das dieser Chat für die Recherche angelegt hat (bei einer Folgefrage dasselbe, sonst ein neues; Besitzer: der Nutzer, nicht öffentlich); höchstens `FETCH_MAX_PAGES` Seiten je Recherche. Webtext gilt als nicht vertrauenswürdig (steht in den Werkzeugbeschreibungen), und der Auszug, den das Modell sieht, läuft bei aktivem PII-Filter durch die Maskierung.

Einstellungen der App (DB, *Administration › Tools*): `FETCH_WORKER_URL` (Standard `http://tool-worker-fetch:8090`), `FETCH_TIMEOUT_S` (15), `FETCH_MAX_PAGES` (15), `FETCH_MAX_CHARS` (200000). Umgebung des Workers: `TOOL_WORKER_ROLE=fetch`, `TOOL_WORKER_TOKEN`.

**Ohne erreichbaren Worker** gibt es DeepResearch nicht: der Schalter im Chat ist aus, und eine Anfrage mit `research: true` wird mit „DeepResearch ist nicht verfügbar“ abgelehnt. Dasselbe gilt für die anderen Rollen: sind `tool-worker` oder `tool-worker-sql` nicht erreichbar, bekommt der Agent `run_pandas` bzw. die SQL-Werkzeuge gar nicht erst angeboten (`app/agent/toolworker/availability.py`, kurzer Zwischenspeicher von 5 s), und beim SQL-Knowledge sagt der Chat, dass die Abfrage gerade nicht möglich ist.

### MCP-Server als Prozess (`POST /v1/mcp`, Rolle `fetch`)

Körper: `{"command": "npx"|"uvx", "args": ["-y", "paket"], "env": {"TOKEN_NAME": "…"}, "tool": null|"name", "arguments": {…}, "limits": {"timeout_s": 60, "max_chars": 20000}}`. Ohne `tool` listet der Worker die Werkzeuge (`{"ok": true, "tools": [{name, description, schema}]}`), mit `tool` ruft er eines auf (`{"ok": true, "text", "is_error"}`); Fehler kommen als `{"ok": false, "error": "…"}` mit festen deutschen Texten.

Pro Anfrage ein Prozess über stdio (Quelle: `tool_worker/mcp_stdio.py`, Tests `tests/test_tool_worker_mcp.py`): gestartet, benutzt, beendet. Erlaubt sind nur `npx` und `uvx`, höchstens 30 Argumente und 10 Umgebungsvariablen; `PATH`, `HOME`, `LD_*`, `NODE_*` und `PYTHONPATH` sind gesperrt. Der Prozess bekommt nur die übergebenen Variablen (das Token des Nutzers) und die Cache-Pfade, nicht die Umgebung des Workers. Pakete und Cache liegen im Volume `mcp-cache` (`/cache`); der erste Start lädt das Paket aus npm bzw. PyPI und braucht deshalb länger. Das Zeitlimit der App ist mindestens 60 Sekunden.
