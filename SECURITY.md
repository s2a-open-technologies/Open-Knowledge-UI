# Security Policy

## Supported Versions

| Version | Supported |
|---------|-----------|
| latest  | yes       |
| older   | no        |

## Reporting a Vulnerability

Wenn du eine Sicherheitslücke findest, **öffne kein öffentliches Issue**.

Bitte melde sie privat an: erstelle ein [GitHub Security Advisory](https://github.com/s2a-open-technologies/Open-Knowledge-UI/security/advisories/new) (Draft) oder kontaktiere den Maintainer direkt.

Du erhältst innerhalb von 72 Stunden eine Bestätigung. Nach der Bestätigung arbeiten wir an einem Fix und veröffentlichen ihn mit einem entsprechenden Advisory.

## Security Measures

- **`run_pandas` Guardrails:** Der Code läuft im Tool-Worker (eigener Container, ohne Netz), nicht in der App. Das Pandas-Tool blockt gefährliche Operationen (alle Importe, Namen mit `__`, `open(`, `eval(`, `exec(`, `getattr`, `read_*` und write-Methoden wie `to_csv`/`to_sql`/`to_json`). `duckdb_sql` ist über DuckDB gesperrt (`enable_external_access=false`, gesperrte Konfiguration), Plotly-Diagramme werden vor der Anzeige bereinigt (nur erlaubte Typen, keine Bild-URLs). Diese Schutzmaßnahmen dürfen nicht gelockert werden; Details in `docs/tool-worker-api.md`.
- **DeepResearch (Seitenabruf):** Die App ruft nie selbst fremde Adressen ab. Das macht der Abruf-Worker in einem eigenen Netz ohne Zugriff auf Datenbanken und interne Dienste. Er löst Ziele selbst auf, lässt nur öffentliche Adressen zu, verbindet auf die geprüfte Adresse (kein DNS-Rebinding), prüft jede Weiterleitung neu und begrenzt Zeit und Größe (`docs/tool-worker-api.md`, Tests `tests/test_tool_worker_fetch.py`). Abgerufen werden nur Adressen aus der Websuche dieses Chats oder vom Nutzer genannte. Diese Schutzmaßnahmen dürfen nicht gelockert werden (insbesondere nicht für private Netze, auch nicht „für das LAN“).
- **Path Validation:** Dateioperationen validieren, dass Pfade unter `DATA_DIR`/`SUMMARIES_DIR` bleiben.
- **Session-based Auth:** Admin- und User-Rollen mit Flask-Session.
- **Default Passwords:** `admin`/`admin` — **müssen nach Installation geändert werden** (via `.env` `ADMIN_PASSWORD` oder Admin-Panel).

## Known Limitations

- SQLite ist nicht für hoch-concurrent Workloads ausgelegt (WAL-Mode empfohlen).
- Die App läuft standardmäßig auf `localhost` — für Network-Deployment eigene Sicherheitsmaßnahmen treffen (Reverse Proxy, TLS, etc.).