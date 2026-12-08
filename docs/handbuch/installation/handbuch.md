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
