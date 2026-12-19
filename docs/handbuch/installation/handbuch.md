---
subtitle: "Installationshandbuch"
---

# Über dieses Handbuch

Dieses Handbuch beschreibt die Installation von Open Knowledge UI mit Docker
und die ersten Schritte nach dem Start.

# Voraussetzungen

| Komponente | Hinweis |
|---|---|
| Docker mit Compose | Pflicht |
| Arbeitsspeicher | Mindestens 8 GB empfohlen |
| GPU | Optional (NVIDIA mit Container Toolkit); ohne GPU die CPU-Variante nutzen |
| Sprachmodell | Ein Dienst mit OpenAI-kompatibler Schnittstelle (vLLM, Ollama, …) |

# Installation

## Starten

1. Kopieren Sie `env.example` nach `.env`.
2. Setzen Sie ein Token für die Tool-Worker. Es ist Pflicht:

   ```
   echo "TOOL_WORKER_TOKEN=$(openssl rand -hex 32)" >> .env
   ```

3. Setzen Sie in der `.env` eigene Postgres-Zugangsdaten
   (`POSTGRES_PASSWORD`).
4. Starten Sie die Dienste:

   ```
   docker compose up -d --build
   ```

   Ohne GPU oder auf ARM-Servern:

   ```
   docker compose -f docker-compose.yml -f docker-compose.cpu.yml up -d --build
   ```

Die Datenbank wird beim Start automatisch migriert.

Optionale Einstellungen in der `.env` (Vorlage in `env.example`):

| Variable | Bedeutung | Standard |
|---|---|---|
| `OCR_ENGINE` | OCR für PDFs: `tesseract`, `rapidocr`, `ocrmac` (macOS) oder `off` | `tesseract` |
| `OCR_LANGUAGES` | Sprachcodes, kommagetrennt (je nach Engine z. B. `deu,eng` oder `de`) | `deu,eng` |
| `OCR_TESSERACT_CMD` | Pfad zur Tesseract-Datei, wenn nicht im `PATH` | – |
| `DOCLING_CONCURRENCY` | Wie viele Dokumente gleichzeitig mit Docling gelesen werden | `1` |
| `DOCLING_IDLE_UNLOAD_MINUTES` | Docling-Modelle nach so vielen Minuten Leerlauf freigeben (0 = nie) | `10` |

`OCR_*` lesen die Dienste immer aus der Umgebung. `DOCLING_*` sind Startwerte:
Sie gelten nur, solange die Einstellung noch nicht in der Datenbank steht;
danach gewinnt **Administration › Einlesen und Modelle**.

## Erster Start

Beim ersten Start gibt es den Benutzer **admin** mit dem Passwort **admin**
(bei neuer Datenbank über `ADMIN_PASSWORD` in der `.env` änderbar).

> Ändern Sie das Passwort sofort über das Kontomenü (**Passwort ändern**).

![Anmeldeseite](bilder/installation/01-anmeldung.png)

## Einrichten

1. Öffnen Sie **Administration › Verbindungen** und legen Sie Ihren
   Sprachmodell-Dienst an.
2. Wählen Sie unter **Modelle** das Standardmodell.
3. Prüfen Sie unter **Tools** die Adressen der Worker.
4. Legen Sie Benutzer und Gruppen an.

Das Administrationshandbuch beschreibt jeden dieser Schritte.

# Betrieb ohne Docker

Auf Linux und Windows ohne Docker laufen keine Tool-Worker. Auswertungen,
Diagramme, DeepResearch, SQL-Knowledge sowie die Vorschau von Word/ODT sind
dann nicht verfügbar. Alles andere funktioniert. Wer sie braucht, startet die
Worker per Docker (`docker compose up -d tool-worker tool-worker-sql`) und
trägt die Adressen unter **Administration › Tools** ein.

Auf macOS startet `python run_mac.py` die App nativ und Hilfsdienste in Docker.

# Aktualisieren

1. Neue Version holen.
2. `docker compose up -d --build` ausführen. Nach Änderungen am Worker einmal
   `docker compose build tool-worker`.
3. Die Datenbankmigration läuft beim Start.

# Sicherung

```
docker compose exec postgres pg_dump -U rag rag > backup.sql
```

Sichern Sie zusätzlich das Daten-Volume und die Qdrant-Daten. Löschen Sie das
Volume `pgdata` nie (`docker compose down -v` löscht es).
