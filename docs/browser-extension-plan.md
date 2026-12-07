# Chrome-Plugin: EntityGuard vor öffentlichen Browser-Chats

## Kontext
Die App maskiert personenbezogene Daten über EntityGuard fail-closed (`docs/sanitizer-api.md`, `app/chat/pii_client.py`). Der gleiche Schutz soll für Browser-Chats (ChatGPT, Claude.ai, Gemini …) gelten, ohne dass der Nutzer etwas vergessen kann.

Entscheidung: mehrere öffentliche Chats, Ansatz **A (DOM-basiert, fail-closed)**.

## Ansatz
Manifest-V3-Erweiterung mit gemeinsamem Kern und kleinen Adaptern pro Seite.

1. **Senden abfangen** (Content-Script, Capture-Phase): Enter und Klick auf den Senden-Button stoppen (`preventDefault`, `stopImmediatePropagation`).
2. **Maskieren**: Text an den Background-Service-Worker geben. Dieser ruft `POST <EntityGuard-URL>` mit `{"text", "reuse_placeholders": true}` und `Authorization: Bearer <Key>` auf. Content-Scripts können das wegen CORS und Mixed Content nicht selbst.
3. **Feld ersetzen** durch `filtered`, so dass das Framework der Seite es annimmt (`beforeinput`/`input`-Events bzw. `execCommand('insertText')` bei contenteditable). Danach Senden auslösen.
4. **Fail-closed**: Bei Fehler, Timeout oder 401 wird nichts gesendet. Ein Hinweis erscheint im Seitenkontext.
5. **Demaskieren**: Ein MutationObserver auf dem Antwort-Container ersetzt Platzhalter (`[NAME_1]`) in Textknoten per Mapping (Logik wie `PIIFilterClient.demask` und `mapping_pairs`). Streaming-tauglich: Platzhalter können über Chunks gesplittet sein, daher erst ersetzen, wenn das schließende `]` da ist.
6. **Mapping pro Konversation** (Schlüssel: URL bzw. Chat-ID) in `chrome.storage.session`, nicht `local`. Das Mapping enthält Klartext und darf nicht dauerhaft liegen (Regel 5 der Sanitizer-API).
7. **Folgenachrichten**: Bekannte Werte werden vorab lokal aus dem Mapping ersetzt, nur der Rest geht an EntityGuard. Neue Platzhalter-Nummern werden fortgeführt. Mapping zusammenführen wie `merge_masked` in `app/chat/pii_session.py`.
8. **Anhänge und Bilder** gehen am Textfilter vorbei. Bis die Dokument-API geklärt ist, blockiert oder warnt das Plugin bei Uploads.
   **Offen:** EntityGuard kann Dokumente (`/api/v1/sanitize/documents`). Formate, Anfrage und Antwort (maskierte Datei oder Text, Mapping) sind noch nicht dokumentiert und müssen aus dem EntityGuard-Repo oder `openapi.json` gelesen werden. Danach tauscht das Plugin Uploads gegen die maskierte Version aus und übernimmt das Mapping.

## Adapter-Schnittstelle (pro Seite ca. 30 Zeilen)
`{ matches, inputSelector, sendButtonSelector, responseSelector, attachmentSelector }`

Start mit **ChatGPT**, danach Claude.ai und Gemini nur noch als neue Adapter.

## Entscheidungen (Vorschläge, bitte prüfen)
- Ort: neues Verzeichnis `browser-extension/` im Repo (TypeScript + Vite), nicht in `frontend/`.
- Optionsseite: EntityGuard-URL, API-Key (`chrome.storage.local`), Testknopf (Beispieltext wie *Administration › Tools › PII-Filter › Testen*).
- Erreichbarkeit: Im Compose ist EntityGuard über `localhost:8082` erreichbar (`8082:9500`). Außerhalb des eigenen Rechners eine HTTPS-Adresse nutzen. `host_permissions` nur auf diese Adresse plus die Chat-Domains.
- Keine Telemetrie, keine Texte loggen.
- Verteilung zunächst als entpackte Erweiterung, Web Store oder Policy-Installation später.
- UI-Texte und Docs auf Deutsch, `CHANGELOG.md` unter `[Unreleased]` ergänzen.

## Nicht-Ziele
- Netzwerk-Interception (`fetch` patchen, SSE-Stream demaskieren)
- Dateiinhalte maskieren
- Firefox und Safari

## Kritische Dateien
- Neu: `browser-extension/manifest.json`, `src/background.ts` (Aufruf von EntityGuard), `src/content/core.ts` (Abfangen, Maskieren, Demaskieren), `src/content/adapters/chatgpt.ts`, `src/options/`
- Referenz: `docs/sanitizer-api.md`, `docs/sanitizer-openapi.yaml`, `app/chat/pii_client.py`, `app/chat/pii_session.py`
- Ggf. anpassen: `docker-compose.yml` (Host-Port), `CHANGELOG.md`

## Verifikation
- Unit-Tests (vitest) für Demaskierung inkl. gesplitteter Platzhalter und Mapping-Merge.
- Gegen laufenden EntityGuard per `curl` prüfen (siehe `docs/sanitizer-api.md`), dann die Erweiterung in Chrome laden. Einen Satz mit „Max Mustermann (max@example.com)“ senden, im Netzwerk-Tab prüfen, dass nur Platzhalter rausgehen, und dass die Antwort demaskiert erscheint.
- Fail-closed: EntityGuard stoppen, das Senden muss blockiert werden und der Hinweis erscheinen.
- Playwright-Smoke gegen eine lokale Mock-Chatseite statt der echten Seiten.
