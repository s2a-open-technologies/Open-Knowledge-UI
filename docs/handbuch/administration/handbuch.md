---
subtitle: "Administrationshandbuch"
---

# Über dieses Handbuch

Dieses Handbuch richtet sich an Administratoren. Es beschreibt die
Einstellungen unter **Administration**, die Sie über das Kontomenü unten links
öffnen. Die Installation beschreibt das Installationshandbuch, die tägliche
Arbeit das Benutzerhandbuch.

> Einstellungen liegen in der Datenbank und werden in der Oberfläche
> gepflegt. Ein dort gespeicherter Wert gewinnt dauerhaft gegen die `.env`-Datei.
> Nur Infrastruktur wie Qdrant-Adresse und Datenverzeichnis steht ausschließlich in der Umgebung.

# Überblick

Die Administration ist ein Fenster mit Seitenleiste.

![Administration, Bereich Modelle](bilder/administration/02-admin-start.png)

| Gruppe | Bereich | Zweck |
|---|---|---|
| Modelle & Wissen | **Modelle** | Standardmodell, Anweisungen, Freigaben |
| | **Verbindungen** | Anbindung der Sprachmodell-Dienste |
| | **Einlesen & Modelle** | Embedding, Reranking, Bildbeschreibung |
| | **Retrieval** | Suchprofile |
| Werkzeuge | **Tools** | Spracheingabe, Websuche, PII-Filter, Worker |
| Zugang | **Benutzer & Gruppen** | Konten, Rollen, Gruppen |
| | **Authentifizierung** | LDAP und OIDC |
| Betrieb | **Protokoll** | Aufbewahrung und Audit-Log |

# Modelle und Verbindungen

## Verbindungen

Eine Verbindung ist ein Dienst mit OpenAI-kompatibler Schnittstelle, zum
Beispiel vLLM oder Ollama. Mit **Neue Connection** tragen Sie Name,
Base-URL und optional einen API-Key ein. Die Modelle der Verbindung erscheinen
danach unter **Modelle**.

![Verbindungen](bilder/administration/03-verbindungen.png)

Der **Typ** der Verbindung bestimmt, welche Pfade die Anwendung aufruft:

| Typ | Für | Aufgerufene Pfade |
|---|---|---|
| `openai` | Sprachmodelle sowie Embedding und Reranking über die OpenAI-Schnittstelle (vLLM, Ollama, **llama.cpp**) | `/embeddings`, `/rerank` |
| `infinity` | Infinity-Server für Embedding und Reranking | `/embeddings`, `/rerank`, `/models` |
| `tei` | HuggingFace Text Embeddings Inference | `/embed`, `/rerank`, `/info` |

Tragen Sie die Adresse mit `/v1` am Ende ein, zum Beispiel
`http://host.docker.internal:12000/v1`. Läuft das Embedding-Modell in
llama.cpp, wählen Sie `openai`; `tei` passt nicht, weil llama.cpp `/embed`
und `/info` nicht kennt (Fehler „Pfad /embed nicht gefunden“). Ein
Reranker-Server kann keine Embeddings liefern: Embedding und Reranking
brauchen je eine eigene Verbindung auf dem jeweiligen Port.

Änderungen an einer Verbindung (Typ, Adresse, API-Key) gelten sofort,
ein Neustart ist nicht nötig.

## Modelle

Unter **Modelle** legen Sie das **Standardmodell** fest. Pro Modell können Sie:

- den Namen, die Anweisungen und die Parameter anpassen (**Konfigurieren**),
- es ein- oder ausschalten (**Aktiv**; ein abgeschaltetes Modell ist überall gesperrt, nicht nur im Chat ausgeblendet),
- es für Gruppen freigeben (**Freigaben**),
- es **Klonen** oder die **Anpassung zurücksetzen**.

Die **Standard-Anweisungen für alle Modelle** legen Rolle, Sprache und Stil
fest. Die Regeln für Werkzeuge und Quellenangaben sind fest eingebaut.

Die **Denkstufe** ist pro Modell einstellbar. Benutzer können sie im Chat für
eine Anfrage überschreiben. Die Stufen sind `none`, `low`, `medium`, `high` und
`xhigh` (so erwarten sie OpenAI-kompatible Server).

# Einlesen und Suche

## Einlesen und Modelle

Hier wählen Sie das Embedding-Modell, das Reranking-Modell sowie die Modelle
für Bildbeschreibung, Kontextanreicherung und Tabellen. Sind für die
Aufgaben keine eigenen Modelle gewählt, nutzt die Anwendung das
Standardmodell.

![Einlesen und Modelle](bilder/administration/04-einlesen.png)

> Ein Wechsel des Embedding-Modells erfordert ein neues Einlesen der
> betroffenen Knowledge-Bereiche. Die Oberfläche weist darauf hin und bietet
> **Alle neu indexieren** an. Bis dahin funktioniert die Suche mit dem
> bisherigen Index weiter.

**Docling.** Das Lesen von PDF, Word und ODT übernimmt Docling. Seine Modelle
(Layout, Tabellen, OCR) werden einmal geladen und von allen Verarbeitungen
geteilt. Zwei Einstellungen steuern es:

- **Gleichzeitig gelesene Dokumente** (Standard 1): Wie viele Dokumente
  zugleich gelesen werden. Bildbeschreibung, Einbettung und Speichern laufen
  unabhängig davon parallel. Höhere Werte brauchen deutlich mehr
  Arbeitsspeicher; prüfen Sie ihn vorher mit `docker stats`.
- **Modelle freigeben nach … Minuten Leerlauf** (Standard 10, 0 = nie): Danach
  lädt die Anwendung die Modelle beim nächsten Dokument neu.

## Verarbeitung mehrerer Knowledge-Bereiche

Mit **Jetzt verarbeiten** liest die Anwendung hochgeladene Dateien ein. Je
Knowledge läuft eine Verarbeitung, bis zu drei Knowledge-Bereiche gleichzeitig,
auch von verschiedenen Benutzern. Ein zweiter Start im selben Knowledge und
ein vierter gleichzeitiger Lauf werden abgelehnt („Ingestion läuft bereits“,
„Es laufen bereits 3 Verarbeitungen“). **Neu indexieren** und Löschen sperren
nur das betroffene Knowledge. Hochladen ist immer möglich. Der Hinweis
„Dokumentenverarbeitung läuft“ unten links sehen alle angemeldeten Benutzer,
sobald irgendwo verarbeitet wird; der Knopf **Jetzt verarbeiten** ist nur im
Knowledge grau, das gerade läuft.

Modelle laden erst bei Gebrauch. Bei Embedding- und Reranking-Diensten
(TEI, Infinity) lädt die Anwendung lokal nur das BM25-Modell für die
Stichwortsuche.

## Retrieval-Profile

Ein Profil bestimmt, wie Textstellen gesucht werden.

![Retrieval-Profile](bilder/administration/05-retrieval.png)

| Profil | Eigenschaft |
|---|---|
| **Standard** | Hybridsuche aus Stichwort- und Bedeutungssuche, mit Reranking |
| **Gründlich** | Formuliert die Frage mehrfach um, langsamer, für vage Fragen |
| **Schnell** | Ohne Neusortierung, am schnellsten |

Mit **Neues Profil** legen Sie eigene Profile an. Ein Knowledge ist einem
Profil zugeordnet; mit der Profilprüfung am Knowledge testen Sie Fragen und
sehen die Zwischenschritte der Suche.

# Tools

Unter **Tools** richten Sie Zusatzdienste ein: **Spracheingabe**
(Sprache-zu-Text), **Websuche**, den **PII-Filter** und die
Tool-Worker.

![Tools](bilder/administration/06-tools.png)

## PII-Filter

Der Filter maskiert personenbezogene Daten, bevor Text die Anwendung Richtung
Sprachmodell verlässt. Er arbeitet fail-closed: Ist er aktiv, aber nicht
erreichbar, wird die Nachricht nicht gesendet. Der Test in diesem Bereich
prüft auch einen langen Text.

## Websuche

Unter **Anbieter** wählen Sie, wer sucht; aktiv ist immer genau einer.

| Anbieter | Sie tragen ein | Hinweis |
|---|---|---|
| SearXNG (Standard) | Adresse und Kategorien | selbst betrieben, wird mit Compose mitgeliefert; öffentliche Suchmaschinen können sie drosseln |
| Brave Search | API-Key | Anfragen gehen an Brave; bevorzugt Treffer aus Deutschland |
| Tavily | API-Key | Anfragen gehen an Tavily |

Keys werden verschlüsselt gespeichert, nie angezeigt und bleiben beim Umschalten erhalten; **Entfernen** und
**Speichern** löschen sie. **Testen** prüft die eingetragenen Werte. Bei Brave und Tavily gelten deren
Datenschutzbedingungen und Preise; klären Sie das vor dem Einsatz (Auftragsverarbeitung). Ist der PII-Filter aktiv, werden
Suchanfragen und Ergebnisse maskiert, außer Sie erlauben ausdrücklich
unmaskierte Suchen.

## Prompts

Der Schalter **Prompts anbieten** schaltet die gespeicherten Prompts für alle
Nutzer ab: Die Seite **Prompts** und das „/“-Menü im Chat verschwinden, die
Schnittstelle antwortet nicht mehr. Bereits gespeicherte Prompts bleiben
erhalten. Das Recht, Prompts anzulegen und freizugeben, steuern die Rollen
(Rolle `user` darf anlegen, `editor` zusätzlich freigeben).

## MCP-Server

Der Schalter **MCP-Server anbieten** (Standard: aus) schaltet den Bereich
**MCP-Server** und die Auswahl im Chat ein. Die Administration verwaltet keine
Server; jeder Nutzer mit dem Recht **Eigene MCP-Server anlegen** (Rollen `editor`
und `admin`) verbindet seine eigenen und gibt sie mit dem Recht **MCP-Server
freigeben** an Personen oder Gruppen frei. Bedenken Sie vor dem Einschalten:

- Die App ruft die hinterlegten Adressen selbst auf (Streamable HTTP, keine
  Weiterleitungen, Adressen im lokalen Netz sind erlaubt, Link-Local- und
  Metadaten-Adressen gesperrt). Vergeben Sie das Recht deshalb nur an
  vertrauenswürdige Rollen.
- Alternativ starten Nutzer MCP-Server als Programm (`npx` oder `uvx`). Das
  läuft nie in der App, sondern im **Netz-Worker** (Dienst `tool-worker-fetch`,
  derselbe, der für DeepResearch Seiten abruft): ein Prozess je Aufruf, nur
  diese beiden Befehle, ohne Zugriff auf Daten, Datenbank und Schlüssel der App.
  Die Pakete lädt der Worker aus npm und PyPI und legt sie im Volume `mcp-cache`
  ab. Nach dem Update das Image neu bauen (`docker compose build tool-worker`).
  Ein fremdes Paket läuft dort mit dem Netzzugang des Workers; vergeben Sie das
  Recht entsprechend.
- Tokens liegen verschlüsselt in der Datenbank und werden nie angezeigt.
  Bei Servern mit „eigenem Token“ sieht der Zielserver den echten Nutzer und
  prüft dessen Rechte selbst.
- Antworten der Server gehen durch die Maskierung des PII-Filters. Die
  Argumente, die das Modell an den Server schickt, enthalten nur, was das
  Modell selbst gesehen hat (also maskierte Werte).
- Jeder Aufruf steht im Protokoll (`mcp_call`), ebenso das Anlegen, Ändern und
  Löschen eines Servers (`mcp_server_change`).
- Zeitlimit und Antwortlänge sind in den Einstellungen `MCP_TIMEOUT_S` und
  `MCP_MAX_RESULT_CHARS` einstellbar.

## Tool-Worker

Alles, was Code, Datenbanken oder fremde Webseiten berührt, läuft in
getrennten Containern:

| Rolle | Aufgabe |
|---|---|
| `pandas` | Tabellenauswertung, Diagramme, Word/ODT zu PDF |
| `sql` | Nur lesende Abfragen von SQL-Knowledge |
| `fetch` | Seitenabruf für DeepResearch, nur öffentliche Adressen |

Tragen Sie die Adresse jedes Workers ein. Das Token (`TOOL_WORKER_TOKEN`)
steht in der `.env`. Ohne erreichbaren Worker wird die zugehörige Funktion
nicht angeboten; es gibt keinen Ersatz innerhalb der Anwendung. Limits für
Zeit, Speicher und Ausgabe stellen Sie hier ein.

# Benutzer und Zugang

## Benutzer, Gruppen und Rollen

![Benutzer und Gruppen](bilder/administration/07-benutzer.png)

| Rolle | Rechte |
|---|---|
| `admin` | Alles, einschließlich Administration |
| `editor` | Eigenes Knowledge und alles, was einer eigenen Gruppe freigegeben ist |
| `user` | Chat und eigenes Arbeiten, Freigeben nur nach Einstellung |

Gruppen steuern, wer ein Knowledge oder Modell sehen darf. Legen Sie
Gruppen an und weisen Sie Benutzer zu.

## Authentifizierung

Die lokale Anmeldung bleibt immer erhalten. Zusätzlich binden Sie LDAP oder
OIDC an.

![Authentifizierung](bilder/administration/08-authentifizierung.png)

- Mit **Rolle neuer externer Konten** legen Sie die Standardrolle fest.
- Gruppen werden nicht importiert. Eine Gruppe mit demselben Namen wie im
  Verzeichnis nimmt Mitglieder beim Login automatisch auf.
- Die **Öffentliche Adresse der App** wird für den OIDC-Rückruf benötigt.

# Betrieb

## Protokoll und Aufbewahrung

Unter **Protokoll** stellen Sie ein, nach wie vielen Tagen Chats archiviert
und gelöscht werden (0 = nie). Darunter listet das Audit-Log Zeit, Konto,
Aktion, Objekt und IP-Adresse jeder Konfigurationsänderung und Anmeldung.

![Protokoll](bilder/administration/09-protokoll.png)

## Sicherung

Sichern Sie die Postgres-Datenbank (`pg_dump`), das Daten-Volume und die
Qdrant-Daten. Das Volume `pgdata` darf nicht gelöscht werden.

## Fehlersuche

| Symptom | Ursache und Abhilfe |
|---|---|
| Einstellungen nach Neustart weg | Volume `pgdata` wurde gelöscht |
| Word/ODT ohne Vorschau | Pandas-Worker fehlt oder Image ohne LibreOffice: `docker compose build tool-worker` |
| DeepResearch ausgegraut | Websuche am Modell, Recht zum Anlegen und `tool-worker-fetch` prüfen |
| Chat meldet PII-Filter nicht erreichbar | Adresse und Test unter **Tools** prüfen |
