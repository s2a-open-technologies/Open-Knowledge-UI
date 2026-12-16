# Data Mapping

Technische Bestandsaufnahme der Datenflüsse (Stand 2026-12-08, Version 0.3.1 plus unveröffentlichte Änderungen); Ausgangspunkt für Art. 30 (VVT) und Art. 35 (DSFA) DSGVO. Keine Rechtsberatung. Die Einstufung (Auftragsverarbeiter, Drittland) hängt davon ab, **welche LLM-Endpunkte, Suchdienste und externen Quellen der Betreiber einträgt**.

## Systemübersicht

```mermaid
flowchart TB
  Browser["Browser (React-App)"] -->|"HTTP, WebSocket"| App["FastAPI-App"]
  App --> DB[("Postgres / SQLite: Konten, Chats, Einstellungen")]
  App --> Qdrant[("Qdrant: Vektoren der Dokumente")]
  App --> Files[("Dateisystem: Uploads, Markdown, Ablagen")]
  App -->|"Chat, Zusammenfassung, Bildbeschreibung"| LLM["LLM-Endpunkte (vom Admin eingetragen)"]
  App -->|"optional"| PII["PII-Filter"]
  App -->|"optional"| Search["SearXNG (Websuche)"]
  App -->|"optional, Mikrofon"| STT["Spracherkennung (Parakeet)"]
  App -->|"Redis: nur Stopp-Signale, keine Inhalte"| Redis[("Redis")]
  App -->|"Code, SQL, Umwandlung"| Workers["Tool-Worker (pandas, sql, fetch)"]
  Workers -.->|"nur sql-Rolle"| ExtDB["Fremde SQL-Datenbanken"]
  Workers -.->|"nur fetch-Rolle, öffentliche Adressen"| Web["Webseiten"]
  App -.->|"einmalig beim ersten Gebrauch"| HF["Modell-Download (Hugging Face)"]
  App -->|"optional, nur lesen"| Ext["Fremde Qdrant-Quellen"]
  App -->|"optional"| IdP["LDAP/AD, OIDC-Anbieter"]
```

## Datenkategorien

| Kategorie | Beispiele | Wo im System |
|---|---|---|
| Nutzerkonten | Benutzername, Anzeigename, Rolle, Anmeldequelle, bei LDAP/OIDC die gemeldeten Gruppennamen | Tabelle `users` (`app/core/models.py`), `group_members` |
| Zugangsdaten | Passwort-Hash (lokal), API-Keys der Verbindungen, LDAP-Bind-Passwort, OIDC-Secret, Quellen-Keys, Zugangsdaten der SQL-Quellen | `users.password_hash`, `connections`, `settings` (sensibel markiert), `knowledge.source_config`; **mit Fernet verschlüsselt** (`app/core/crypto.py`) |
| Chatinhalte | Fragen, Antworten, Quellenangaben, Diagramme (Plotly-JSON), Zusammenfassung des Verlaufs, Titel | `messages`, `sessions.summary`, `sessions.title` (je Nutzer verschlüsselt, `app/core/content_crypto.py`) |
| Dokumente | Hochgeladene Dateien, daraus erzeugtes Markdown, Chunks, Embeddings, Bildbeschreibungen | Dateisystem (`DATA_DIR`), Qdrant, `user_documents`, `chat_attachments` |
| Ablagen ("Meine Ablagen") | Vom Nutzer abgelegte Markdown-Dateien pro Nutzer | `user_summary_files` |
| Prompts | Vom Nutzer gespeicherte Textvorlagen (Name, Beschreibung, Text), privat oder freigegeben; werden nur im Browser in das Eingabefeld eingefügt und gehen erst mit der Nachricht an das Modell | `prompts`, Freigaben in `resource_grants` (Typ `prompt`) |
| Skills | Vom Nutzer gespeicherte Arbeitsanleitungen mit Textdateien und optionalen Python-Skripten, privat oder freigegeben; Anleitung und gewählte Dateien gehen mit der Nachricht an das Modell (durch den PII-Filter), Skripte laufen im Pandas-Worker ohne Netz, Ergebnisdateien landen unter „Meine Ablagen“ | `skills`, `skill_files`, Freigaben in `resource_grants` (Typ `skill`) |
| MCP-Server | Vom Nutzer hinterlegte externe Werkzeug-Server (Name, Beschreibung, Adresse oder npx/uvx-Paket, Anmeldeart) mit verschlüsseltem Token des Besitzers oder je Nutzer eigenem Token, privat oder freigegeben; beim Aufruf gehen der Werkzeugname, die vom Modell gesehenen (maskierten) Argumente und das Token an den Zielserver (bei Programmen in der Umgebung des Prozesses im Netz-Worker, der das Paket aus npm/PyPI lädt), dessen Antwort vor dem Modell durch den PII-Filter läuft | `mcp_servers`, `mcp_credentials` (verschlüsselt), Freigaben in `resource_grants` (Typ `mcp`), Aufrufe im Protokoll (`mcp_call`) |
| Audio | Mikrofon-Stream für Diktat | nur durchgereicht an den STT-Dienst; im Code keine Speicherung gefunden (`app/chat/stt_stream.py`); abschaltbar (`STT_ENABLED`) |
| Einstellungen im Browser | Chat-Hintergrund (Bild, Deckkraft), Theme, Entwürfe | nur im Browser des Nutzers (`localStorage`), nie auf dem Server |
| Recherche-Seiten (DeepResearch) | Haupttext abgerufener Webseiten und PDFs samt Herkunft | neues Knowledge des Nutzers: Markdown (Dateisystem), Qdrant, `user_documents.source_meta` |
| Protokoll | Anmeldung, Kontenverwaltung, Freigaben, Konfigurationsänderungen, Datenexport; keine Inhalte | Tabelle `audit_log` (`app/auth/audit.py`) |
| SQL-Wertverzeichnis | Verschiedene Werte ausgewählter Textspalten mit Häufigkeit (Klartext, keine Zeilen) | Tabelle `sql_values` (`app/knowledge/sql/valueindex.py`); gelöscht mit der SQL-Quelle |
| SQL-Quellen | Zugangsdaten (Host, Benutzer, Passwort), Tabellen-/Spaltenfreigaben; Abfrageergebnisse nur im laufenden Request | `knowledge.source_config` (verschlüsselt, nie in API-Antworten); Ergebnisse werden nicht gespeichert, nur als Teil der Chatantwort (bei einem Diagramm als Plotly-JSON im Verlauf) |
| Inhalte können alles enthalten | Die Dokumente und Fragen der Nutzer können personenbezogene oder besondere Kategorien (Art. 9) enthalten; das System unterscheidet sie nicht | alle obigen |

## Verarbeitungsschritte im Detail

| # | Schritt | Daten | Ziel/Empfänger | Code-Referenz |
|---|---|---|---|---|
| 1 | Anmeldung lokal | Benutzername, Passwort | App/DB | `app/auth/users.py:authenticate` |
| 2 | Anmeldung LDAP | Benutzername, Passwort | LDAP-Server des Betreibers | `app/auth/ldap.py` |
| 3 | Anmeldung OIDC | ID-Token-Claims (Name, Gruppen) | OIDC-Anbieter | `app/auth/oidc.py`, `app/auth/external.py` |
| 4 | Dokument hochladen und einlesen | Datei, Text, Bilder | Dateisystem, Qdrant; Bildbeschreibung und Kontext-Anreicherung ggf. LLM | `app/ingest/`, `app/ingest/pipeline.py` |
| 5 | Chatfrage | Frage, Anhangsnamen | optional PII-Filter, danach Embedding, Qdrant, LLM; Transport per WebSocket `/ws/chat` | `app/api/chat.py`, `app/chat/service.py`, `app/chat/pii_client.py` |
| 6 | Websuche (pro Modell zuschaltbar) | Suchanfrage, mit PII-Filter maskiert; ohne Filter nur nach ausdrücklicher Freigabe (`SEARCH_ALLOW_UNMASKED`) unmaskiert | SearXNG, und von dort Suchmaschinen | `app/agent/tools/web_search.py`, `app/agent/tools/web_access.py` |
| 7 | Compaction | älterer Verlauf | LLM des Chat-Modells; Ergebnis in `sessions.summary` | `app/chat/compaction.py` |
| 8 | Externe Quelle | Frage-Embedding, Filter (Benutzer/Gruppen) | Fremder Qdrant | `app/knowledge/external.py` |
| 9 | Diktat | Audio | STT-Dienst | `app/chat/stt_stream.py` |
| 10 | SQL-Datenbank als Knowledge | SELECT-Abfragen des Modells, Ergebnistabellen (begrenzt), Schema; mit PII-Filter maskiert, sonst unverändert. Bei `sql_chart` gehen die Ergebniszeilen zusätzlich an den Pandas-Worker (ohne Netz, nur für die Dauer des Aufrufs) und kommen als Diagramm zurück; das Modell sieht sie nicht | Fremde Datenbank über den SQL-Worker (`tool-worker-sql`); Ergebnis an das LLM | `app/knowledge/sql/`, `tool_worker/sqlengine.py` |
| 11 | Dokument-Vorschau (Seitenbilder) | Bild jeder Seite eines eingelesenen PDF/Word/ODT/Bilds, **verschlüsselt** (AES-256-GCM, Schlüssel des Knowledge) in `document_pages`; das Original wird nicht aufbewahrt | Datenbank; Auslieferung nur über die API mit Leserecht; Word/ODT geht zur Umwandlung (nicht gespeichert) an den Tool-Worker | `app/ingest/page_images.py`, `app/api/documents.py`, `tool_worker/office.py` |
| 12 | Datenauswertung und Diagramme | Modell-Code, Tabellen aus dem Datenordner (nur lesend), Ergebnis und Diagrammdaten (Plotly-JSON, höchstens 4 MB) | Tool-Worker `tool-worker` (ohne Netz); Diagrammdaten gehen an den Browser des Nutzers und stehen im Verlauf (Block `<figures>`, mit den Chat-Inhalten verschlüsselt); das Modell bekommt nur Text ohne Diagrammwerte | `app/agent/tools/custom_tools.py`, `tool_worker/`, `app/chat/service.py` |
| 13 | Ablage als PDF | Inhalt einer Ablage (Markdown, als Word) | Tool-Worker (LibreOffice, ohne Netz), danach Download; nichts wird gespeichert | `app/api/summaries.py` |
| 14 | DeepResearch (Seitenabruf) | Adressen aus der Websuche (und vom Nutzer genannte); der Abruf selbst übermittelt nur die Anfrage an die Zielseite (IP des Abruf-Workers, User-Agent `OpenKnowledgeUI-Research`), keine Nutzerdaten. Abgelegt werden Haupttext als Markdown (bei PDFs: die Datei wird wie ein Upload eingelesen, das Original verworfen) und Herkunft je Seite (`web_url`, `web_title`, `web_domain`, `web_author`, `web_published`, `web_fetched_at`, `web_content_hash`, `web_search_query`, `research_session`, `fetched_by`) | Fremde Webserver (nur lesend); Ablage in einem **neuen Knowledge des Nutzers** (privat, `user_documents.source_meta`, Qdrant-Payload); der Auszug an das LLM wird bei aktivem PII-Filter maskiert | `tool_worker/fetch.py`, `app/agent/tools/research.py` |
| 15 | Modelle laden | Beim ersten Gebrauch lädt die App Embedding-, Reranking-, Docling- und BM25-Modelle aus dem Internet (Hugging Face / fastembed) in die Volumes `hf-cache` und `fastembed-cache`; keine Nutzerdaten, nur die Modellanfrage. Entfällt bei TEI/Infinity (außer BM25) oder mit gebackenen Modellen (`PRELOAD_MODELS=true` beim Bauen) | Hugging Face | `app/rag/models_runtime.py`, `Dockerfile` |
| 16 | Chat-Stopp über mehrere Prozesse | nur die Stream-Kennung | Redis (ohne Persistenz) | `app/core/redis_bus.py` |

## Verschlüsselung

- **At rest:** auf Anwendungsebene verschlüsselt sind Zugangsdaten inkl. der Passwörter von SQL-Quellen (Fernet, `app/core/crypto.py`, Rotation über eine Schlüsselliste in `ENCRYPTION_KEY`), Chat-Titel, Verlaufs-Zusammenfassung und Nachrichten samt Diagrammen (je Nutzer, `app/core/content_crypto.py`) und die Seitenbilder der Dokument-Vorschau (je Knowledge, `app/core/keys.py`; AES-256-GCM, Schlüssel mit dem Master-Schlüssel `ENCRYPTION_KEY` verpackt, Löschen des Knowledge-Schlüssels macht die Bilder unlesbar). Dateien im Datenordner (z. B. CSV/Excel für die Auswertung) und Qdrant liegen im Klartext. Plattenverschlüsselung (LUKS, Volume-Verschlüsselung) liegt beim Betreiber.
- **In transit:** App selbst spricht HTTP; TLS über den Reverse Proxy des Betreibers (`SECURITY.md`). Ausgehende URLs (LLM, Qdrant, Suche, STT, LDAP) sind frei wählbar, `http://` ist erlaubt. LDAP prüft Zertifikate (`app/auth/ldap.py`), Adressen im Link-Local-Bereich sind gesperrt (`app/llm/registry.py:_reject_link_local`).
- **Fehlerverhalten:** Ein kaputter oder fehlender Schlüssel bricht den Start ab (`SecretKeyError`), statt mit leeren Zugangsdaten weiterzulaufen. Geht `ENCRYPTION_KEY` verloren, sind die verschlüsselten Werte nicht wiederherstellbar.

## Aufbewahrung und Löschung

| Daten | Dauer | Wer löscht | Automatisch? |
|---|---|---|---|
| Chats und Nachrichten | unbegrenzt, oder nach `CHAT_RETENTION_DAYS` Tagen ohne Nutzung (Standard 0 = aus; *Administration › Protokoll*) | Nutzer (`delete_session_route`), Admin beim Löschen des Benutzers (`app/auth/user_admin.py:delete_user`), sonst `app/chat/retention.py` | nur mit gesetzter Frist (täglicher Lauf) |
| Chat-Anhänge | mit dem Chat; das Original wird schon nach dem Einlesen verworfen, es bleiben Markdown und bei Bildern eine verkleinerte Kopie | `app/chat/attachments.py:cleanup_session_attachments` | beim Löschen des Chats |
| Eigene Dokumente | unbegrenzt | Nutzer (`app/api/documents.py:delete_document`: Uploader oder mit Schreibrecht), Chat-Anhänge unter *Meine Uploads* | nein |
| Seitenbilder der Vorschau | mit dem Dokument bzw. Knowledge | wie „Eigene Dokumente“ (`delete_pages`, Löschen des Knowledge) und Chat-Anhänge unter *Meine Uploads* | beim Löschen |
| Zusammenfassung des Verlaufs | mit dem Chat | gelöscht mit der Session | beim Löschen |
| Konten | unbegrenzt | Admin | nein |
| Protokoll (`audit_log`) | unbegrenzt, keine Rotation | Betreiber | nein |
| Recherche-Knowledge | wie jedes Knowledge | Nutzer (Knowledge löschen) | nein |
| Backups | betreiberabhängig | Betreiber | - |

## Betroffenenrechte

| Recht | Weg im Produkt |
|---|---|
| Auskunft / Übertragbarkeit | `GET /api/me/export` (*Mein Konto › Daten exportieren*; `app/chat/data_export.py`): JSON mit Profil, eigenen Chats samt Nachrichten, eigenen Ablagen (mit Inhalt) und Referenzen eigener Dokumente/Anhänge |
| Berichtigung | Anzeigename und Passwort in den Kontoeinstellungen; Admin über die Benutzerverwaltung |
| Löschung | siehe Tabelle oben; Backups und LLM-/Suchdienst-Protokolle des Betreibers gesondert |
| Widerspruch | Betreiberprozess (Konto deaktivieren oder löschen) |

## Externe Stellen

Nur die vom Betreiber konfigurierten: LLM-Verbindungen (*Administration › Verbindungen*), PII-Filter, SearXNG, STT, LDAP/OIDC, fremde Qdrant-Quellen, fremde SQL-Datenbanken, die Webseiten, die DeepResearch abruft (aus den Suchergebnissen), und der Modell-Download (Hugging Face) (*Tools*, *Authentifizierung*, *Knowledge › Externe Quelle*). Keine Annahmen über Drittländer: wer einen Cloud-Endpunkt einträgt, überträgt Frage und Fundstellen dorthin und braucht dafür einen Vertrag nach Art. 28 und ggf. eine Drittlandgrundlage.

## Bekannte Lücken

1. Aufbewahrung ist opt-in: Chats bleiben ohne `CHAT_RETENTION_DAYS` bis zur manuellen Löschung, Ablagen und Dokumente immer; das Audit-Log (Migration `0036`, `app/auth/audit.py`) wächst ohne Rotation/Anonymisierung. Fristen legt der Betreiber fest.
2. Der PII-Filter maskiert nur Nutzereingaben; Dokumentinhalte, die per Suche ins LLM gelangen, werden nicht maskiert. Bei einem Fehler des Filters bricht der **Chat** mit einer Fehlermeldung ab (`app/api/chat.py`, `mask_or_fail`) und die **Websuche** ebenso (`app/agent/tools/web_search.py`); es geht nichts unmaskiert hinaus. Der Chat maskiert den **ganzen Kontext** (Zusammenfassung, Verlauf, neue Frage) in einem Aufruf (`app/chat/pii_session.py`); auch das Zusammenfassungs-Modell der Compaction sieht nur maskierten Text. Gespeichert wird weiterhin Klartext. **Bleibende Lücken:** Dokument-Treffer (Ergebnisse der Dokumentsuche) und Inhalte des Wissens gehen unmaskiert an das Modell; Suchanfragen des Modells enthalten Platzhalter statt Namen. Mit der Freigabe "ohne PII-Filter" verlassen Suchanfragen das System unmaskiert.
3. `delete_user` (`app/auth/user_admin.py`) entfernt Chats, Nachrichten, Gruppenmitgliedschaften, Freigaben, Chat-Anhänge, Ablagen, Prompts und das Konto (Dateien und Vektoren der Anhänge räumt die Route danach auf). **Dokumente in gemeinsamen Knowledge bleiben bestehen**, nur ohne Uploader; Audit-Einträge bleiben mit dem Namen des Handelnden. Das ist gewollt, gehört aber in die Löschkonzepte des Betreibers.
4. Das Wertverzeichnis von SQL-Quellen (`sql_values`) und DeepResearch-Seiten liegen im Klartext in der App-Datenbank bzw. in Qdrant (siehe Verschlüsselung).
