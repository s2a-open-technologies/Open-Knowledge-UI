---
subtitle: "Benutzerhandbuch"
---

# Über dieses Handbuch

Open Knowledge UI beantwortet Fragen zu Ihren eigenen Dokumenten und
Datenbanken. Die Antworten stammen aus den Inhalten, die Sie auswählen, und
nennen ihre Quellen. Dieses Handbuch richtet sich an alle, die im Chat
arbeiten und eigene Dokumente verwalten. Die Einrichtung beschreibt das
Administrationshandbuch.

Bezeichnungen aus der Oberfläche stehen **fett**.

> Die Beispiele in diesem Handbuch verwenden erfundene Demo-Daten
> (ein Beispiel-Mietvertrag und eine Hausordnung).

# Erste Schritte

## Anmelden

1. Öffnen Sie die Adresse der Anwendung im Browser.
2. Geben Sie **Benutzername** und **Passwort** ein und klicken Sie auf **Anmelden**.

![Anmeldeseite](bilder/benutzer/01-anmeldung.png)

Je nach Einrichtung melden Sie sich mit einem lokalen Konto, mit Ihrem
Firmenverzeichnis (LDAP) oder per Single Sign-on an. Ändern Sie ein
Startpasswort sofort über das Kontomenü (**Passwort ändern**).

## Die Oberfläche

Links finden Sie die Navigation, rechts den Arbeitsbereich.

![Startseite mit Navigation und Eingabefeld](bilder/benutzer/02-startseite.png)

| Bereich | Bedeutung |
|---|---|
| **Neuer Chat** | Beginnt ein neues Gespräch |
| **Meine Uploads** | Dateien, die Sie im Chat angehängt haben |
| **Knowledge** | Wissensbereiche mit Ihren Dokumenten |
| **Deine Chats** | Ihre bisherigen Gespräche, nach Datum gruppiert |
| Konto unten links | Kontomenü mit Einstellungen und **Abmelden** |

Das Kontomenü bietet außerdem **Meine Ablagen**, **Passwort ändern**,
**Chat-Hintergrund** und die **Darstellung** (**Hell**, **Dunkel**, **System**).
Der Eintrag **Administration** erscheint nur für Administratoren.

![Kontomenü](bilder/benutzer/12-menue.png)

# Im Chat arbeiten

## Eine Frage stellen

1. Wählen Sie unter dem Eingabefeld das **Knowledge**, in dem gesucht werden soll.
2. Tippen Sie Ihre Frage in das Feld **Frag etwas zu deinem Wissen…**.
3. Senden Sie mit der Eingabetaste oder mit dem Pfeil-Knopf.

![Knowledge für die Antwort wählen](bilder/benutzer/03-knowledge-auswahl.png)

Ist kein Knowledge gewählt, antwortet das Modell ohne Ihre Dokumente.
Sie können jederzeit wechseln. Die Auswahl gilt für die nächste Antwort.

![Frage im Eingabefeld](bilder/benutzer/04-frage-eingeben.png)

## Antworten und Quellen lesen

Das Modell durchsucht Ihr Knowledge, formuliert die Antwort und kennzeichnet
jede Aussage mit einer hochgestellten Zahl. Ein Klick auf die Zahl springt
zur Quelle.

![Antwort mit Quellenverweisen](bilder/benutzer/05-antwort.png)

Unter der Antwort öffnet **Quellen** die Liste der verwendeten Textstellen
mit Dateiname, Seite, Abschnitt und Trefferwert.

![Aufgeklappte Quellenliste](bilder/benutzer/06-quellen.png)

Mit **Seite ansehen** sehen Sie die Originalseite, aus der die Aussage
stammt. So prüfen Sie die Antwort, ohne das Dokument zu suchen.

![Seitenvorschau einer Quelle](bilder/benutzer/07-seitenvorschau.png)

> Prüfen Sie wichtige Aussagen immer an der Quelle. Das Modell kann sich irren.

Unter der Antwort stehen außerdem **Antwort kopieren** und **Neu erzeugen**.

## Denkstufe

Unten rechts neben dem Senden-Knopf steht die **Denkstufe** in grüner Schrift
(„Denken: …“). Jeder Klick schaltet weiter: **Modellstandard** (übernimmt die
Einstellung des Modells), **Niedrig**, **Hoch**, **Sehr hoch**, **Aus**. Höhere
Stufen brauchen mehr Zeit und liefern bei schwierigen Fragen und bei
DeepResearch bessere Ergebnisse.

## Dateien anhängen

Mit der Büroklammer hängen Sie PDF, DOCX, DOC, ODT, MD, PNG, JPG oder WebP an
eine Nachricht an. Das Modell liest die Anhänge für dieses Gespräch. Sie
erscheinen unter **Meine Uploads**. Wenn Sie einen Anhang löschen, verschwindet
auch sein Inhalt aus der Suche.

## Websuche und DeepResearch

Hat Ihr Administrator die Websuche für das Modell aktiviert, kann es im
Internet nachschlagen. Mit **DeepResearch** recherchiert das Modell
mehrstufig, übernimmt geeignete Webseiten und PDFs in ein neues, privates
Knowledge und fasst das Ergebnis mit nummerierten Quellen zusammen. Pro Chat
entsteht nur ein Recherche-Knowledge; Folgefragen ergänzen es.

> Ist der Schalter ausgegraut, fehlt eine Voraussetzung: Websuche am Modell,
> Recht zum Anlegen von Knowledge oder der Abruf-Dienst. Fragen Sie in diesem
> Fall Ihre Administration.

## Prompts einfügen

Wiederkehrende Eingaben speichern Sie als **Prompt**. Tippen Sie im
Eingabefeld **/** und den Anfang des Namens, wählen Sie den Prompt mit den
Pfeiltasten und der Eingabetaste aus. Der Text erscheint im Feld, Sie können
ihn ändern und dann senden. Enthält der Prompt Platzhalter wie `{{thema}}`,
markiert die Oberfläche den ersten; mit der Tabulatortaste springen Sie zum
nächsten.

Prompts legen Sie unter **Prompts** in der Seitenleiste an. Mit **Freigeben**
(nur mit entsprechendem Recht) machen Sie einen Prompt für Gruppen, Personen
oder alle sichtbar; andere können ihn nutzen, aber nicht ändern.

> Fehlt der Eintrag **Prompts**, hat Ihre Administration die Funktion abgeschaltet.

## MCP-Server

Ein **MCP-Server** gibt dem Modell zusätzliche Werkzeuge, zum Beispiel um in
einem anderen System etwas nachzuschlagen oder anzulegen. Die Seite
**MCP-Server** in der Seitenleiste zeigt Ihre eigenen und die mit Ihnen
geteilten Server. Mit dem entsprechenden Recht legen Sie mit **Neuer Server**
einen an. Entweder verbinden Sie einen laufenden Server über seine Adresse, oder
Sie lassen ein Programm starten (**npx** oder **uvx**, z. B. `-y
@modelcontextprotocol/server-github`). Das Programm läuft im Netz-Worker, nicht
in der App; der erste Start lädt das Paket und dauert etwas. Dazu wählen Sie die
Art der Anmeldung (bei Programmen nennen Sie zusätzlich die Umgebungsvariable,
in der das Programm sein Token erwartet, z. B. `GITHUB_TOKEN`):

- **Ohne Token:** Der Server braucht keine Anmeldung.
- **Gemeinsames Token (deins):** Alle, die den Server nutzen, arbeiten mit
  Ihrem Token und damit mit Ihren Rechten am Server.
- **Jeder mit eigenem Token:** Wer den Server nutzen will, trägt über das
  Schlüssel-Symbol (**Mein Token**) sein eigenes ein. Der Server erkennt die Person und entscheidet selbst,
  was sie darf. Ohne eigenes Token ist der Server für sie gesperrt.

Bei einem Server mit Adresse wählen Sie außerdem das **Verfahren**: **Token**
oder **Benutzername und Passwort**. Letzteres verlangt zum Beispiel die
MCP-App von Nextcloud (Adresse `https://<Ihre-Cloud>/apps/mcp/`); als Passwort
legen Sie dort unter *Einstellungen › Sicherheit* ein **App-Passwort** an. Bei
**Jeder mit eigenem Token** gibt dann jede Person über das Schlüssel-Symbol (**Meine Anmeldung**) ihr
eigenes Konto ein. Ändern Sie das Verfahren, müssen alle ihre Zugangsdaten neu
eingeben.

Mit **Testen** prüfen Sie die Verbindung und sehen die Werkzeuge; einzelne
können Sie abschalten. Mit **Freigeben** machen Sie den Server für Personen,
Gruppen oder alle nutzbar. Die Adresse und Ihr Token sehen andere nie.

Im Chat wählen Sie neben dem Modell unter **MCP**, welche Server für die
nächsten Fragen gelten. Die Antworten der Server laufen wie alles andere durch
den PII-Filter. Das Modell darf Werkzeuge, die etwas verändern, nur auf Ihren
ausdrücklichen Wunsch aufrufen.

> Fehlt der Eintrag **MCP-Server**, hat Ihre Administration die Funktion
> abgeschaltet oder Sie dürfen keine eigenen Server anlegen.

## Diagramme und Auswertungen

Für Tabellen (CSV, XLSX) und SQL-Datenbanken kann das Modell rechnen und
Diagramme zeichnen. Beschreiben Sie, was Sie sehen möchten, zum Beispiel
„Zeige den Umsatz pro Monat als Balkendiagramm“. Das Diagramm erscheint
direkt im Chat.

## Gespräche verwalten

Ihre Chats sind privat. In der Seitenleiste öffnen Sie ein früheres
Gespräch mit einem Klick und setzen es fort.

# Wissen verwalten

## Knowledge

Ein **Knowledge** ist ein Wissensbereich, in dem Ihre Dokumente durchsuchbar
gemacht werden. Unter **Knowledge** sehen Sie alle Bereiche, auf die Sie
Zugriff haben.

![Übersicht der Knowledge-Bereiche](bilder/benutzer/09-knowledge.png)

| Art | Bedeutung |
|---|---|
| Lokales Knowledge | Ihre hochgeladenen Dokumente, vollständig in der Anwendung |
| **Externe Quelle** | Eine fremde Wissensdatenbank, nur lesend |
| **SQL-Datenbank** | Eine Datenbank, die live und nur lesend abgefragt wird |

Mit **Neues Knowledge** legen Sie einen eigenen Bereich an.

## Dokumente hochladen

1. Öffnen Sie das Knowledge.
2. Ziehen Sie Dateien in den Bereich **Dateien hierher ziehen oder klicken zum Auswählen**.
3. Klicken Sie **Jetzt verarbeiten** und warten Sie, bis das Einlesen
   abgeschlossen ist.

![Knowledge mit Dokumenten und Inhaltsverzeichnis](bilder/benutzer/10-knowledge-detail.png)

Mehrere Knowledge-Bereiche lassen sich gleichzeitig verarbeiten (zum Beispiel
in mehreren Browser-Tabs), auch wenn andere Benutzer gerade etwas verarbeiten.
Im selben Knowledge läuft immer nur eine Verarbeitung. Der Hinweis
„Dokumentenverarbeitung läuft“ unten links erscheint für alle, sobald irgendwo
verarbeitet wird; der Knopf **Jetzt verarbeiten** ist nur im Knowledge grau,
das gerade läuft.

Unterstützt werden PDF, DOCX, DOC, ODT und MD zum Durchsuchen sowie XLSX,
XLS und CSV für Auswertungen. Die Anwendung erzeugt zusätzlich ein
**Inhaltsverzeichnis**, das Sie mit **Neu erzeugen** aktualisieren.

## Freigeben

Mit **Freigaben** geben Sie ein Knowledge an Gruppen oder einzelne Personen
frei. Wer es sehen darf, kann im Chat darin suchen. Ob Sie freigeben dürfen,
hängt von Ihrer Rolle ab.

## Meine Ablagen

Bitten Sie das Modell, etwas festzuhalten, zum Beispiel eine Zusammenfassung
des Gesprächs, legt es eine Markdown-Datei an. Sie finden sie unter
**Meine Ablagen** und können sie bearbeiten oder als PDF laden.

![Meine Ablagen](bilder/benutzer/11-zusammenfassungen.png)

## Meine Uploads

Hier erscheinen alle Dateien, die Sie im Chat angehängt haben.

![Meine Uploads](bilder/benutzer/08-uploads.png)

# Datenschutz und Hinweise

- Ihre Chats sind nur für Sie sichtbar.
- Ist der PII-Filter aktiv, werden personenbezogene Daten maskiert, bevor
  Text an das Sprachmodell geht. Ist der Filter nicht erreichbar, wird die
  Nachricht aus Sicherheitsgründen nicht gesendet.
- Wo Ihre Fragen verarbeitet werden, hängt vom eingerichteten Modell ab.
  Fragen Sie Ihre Administration.

# Häufige Fragen

| Problem | Lösung |
|---|---|
| „Die Antwort ist fehlgeschlagen: Der PII-Filter ist nicht erreichbar“ | Administration informieren. Die Nachricht wurde nicht gesendet. |
| Keine Treffer in meinem Dokument | Prüfen, ob das richtige Knowledge gewählt ist und das Einlesen abgeschlossen ist. |
| Vorschau zeigt „Dokument nicht gefunden“ | Das Dokument wurde gelöscht oder vor einem Update eingelesen. Laden Sie es erneut hoch. |
| „Ingestion läuft bereits“ | In diesem Knowledge wird gerade verarbeitet. Warten Sie, bis der Lauf fertig ist. |
| „Es laufen bereits 3 Verarbeitungen“ | Es sind drei Knowledge-Bereiche gleichzeitig in Arbeit. Versuchen Sie es später erneut. |
| DeepResearch ausgegraut | Siehe Abschnitt „Websuche und DeepResearch“. |
