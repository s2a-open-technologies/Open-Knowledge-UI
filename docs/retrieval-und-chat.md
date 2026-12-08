# Retrieval und Chat – Aufbau, Datenverträge und UI-Verhalten

Diese Datei beschreibt, **wie Retrieval und Chat in diesem Projekt gebaut sind** – so genau, dass ein
anderes Projekt (oder ein Modell) das gleiche Chatverhalten nachbauen kann: Quellen-Zitate im Text
zum Anklicken, aufklappbare Quellenliste, Abschnitts-/Seitenangaben, Tool-Indikatoren,
Tool-Ergebnisse, Denk-Block, Code-/Tabellenblöcke.

Die Beschreibung ist implementierungsorientiert. Dateipfade beziehen sich auf dieses Repo und
dienen als Referenz, die Verträge (Events, JSON, Markup) sind aber sprach- und frameworkunabhängig
formuliert.

---

## 0. Kurzfassung

1. Der **Retriever** durchsucht pro Chat-Request einen „Scope“ aus mehreren Qdrant-Collections
   (Wissensbereiche + Chat-Anhänge + externe Quellen). Die Suche läuft über eine Pipeline mit
   optionalem Query-Enhancement, Hybrid-Suche (dense + BM25-Sparse), RRF-Fusion, Reranking, MMR und
   Nachbar-Chunks.
2. Jeder Treffer bekommt im Request eine **stabile Quellennummer `n`** (1, 2, 3 …). Die Nummer wird
   dem LLM im Tool-Ergebnis als `[n] Quelle: …` mitgegeben; der Prompt verlangt, jede Aussage aus
   Dokumenten **im Satz** mit `[n]` zu belegen.
3. Der Chat streamt Events über einen **WebSocket**: `token`, `reasoning`, `reasoning_new`, `tool_start`,
   `tool_end`, `tool_result`, `tool_figure`, `knowledge_created`, `source_list`, `warning`,
   `compaction`, `done`, `error`.
   `source_list` kommt **nach jedem Tool-Ende** und enthält nur die seit dem letzten Mal neuen
   Quellen.
4. Gespeichert wird die Assistenten-Antwort als Markdown mit angehängten Blöcken:
   ` thinking…</think>` (optional, vorne), `<tools>[…]</tools>`, `<sources>[…]</sources>` und, wenn
   Diagramme entstanden sind, `<figures>[…]</figures>` (ganz hinten).
   Beim Laden der Historie parst das Frontend diese Blöcke wieder auseinander.
5. Das Frontend rendert die Antwort als Markdown und verwandelt **bekannte** `[n]`-Marker in
   klickbare Superscript-Chips. Ein Klick öffnet die Quellenliste, scrollt zur Quelle und hebt sie
   ~3 s hervor.
6. Die Quellenliste ist ein einklappbares Panel („Quellen (n)“) mit Dateiname, Wissensbereich,
   Seite, Abschnitt, Überschriftenpfad, Snippet und Score. Tool-Aufrufe erscheinen als Pillen
   („läuft…“ / „abgeschlossen“), die Tool-Ergebnisse hinter einem „Tool-Ergebnisse anzeigen“-Toggle.
7. Markdown wird **erst sanitisiert, dann gehighlightet**, damit die Highlight-Klassen nicht
   entfernt werden. Code- und Tabellenblöcke haben eigene Kopfzeilen (Kopieren, Umbrechen, Falten,
   CSV-Export).

---

## 1. Begriffe und Datenmodell

| Begriff | Bedeutung |
| --- | --- |
| **Knowledge** | Wissensbereich mit eigener Qdrant-Collection (`kb_<uuid>` für neue, `kb_<id>` für Bestand). Der Standardbereich nutzt `open_knowledge_ui`. |
| **Collection** | Qdrant-Collection mit einem Punkt pro Chunk. |
| **Chunk** | Textabschnitt einer Datei; pro Datei aufsteigend `chunk_index` (0-basiert), gesamt `chunk_total`. |
| **file_group_id** | Gemeinsame ID aller Chunks einer Datei; Basis für „Nachbar-Chunks“ und Datei-Operationen. |
| **Scope** | Die pro Request durchsuchten Collections + Konfiguration (Profil, Embedding-Modell, Sprache, Anhänge, externe Quellen, SQL). |
| **Quellennummer `n`** | Pro Request eindeutige, stabile Nummer einer Fundstelle (Datei + Abschnitt + Collection). |

### Chunk-Payload (relevante Felder)

```jsonc
{
  "page_content": "… eingebetteter Text (Überschriftenpfad + Inhalt) …",
  "original_content": "… Originaltext …",
  "filename": "mietvertrag.pdf",
  "source": "…",
  "title": "…",
  "headers": ["Mietvertrag", "§ 2 Miete"],   // Liste, von grob nach fein
  "type": "document",
  "file_group_id": "…",
  "chunk_index": 4,                           // 0-basiert
  "chunk_total": 17,
  "file_type": "pdf",
  "knowledge_id": "<uuid>",
  "page_start": 2,                            // nur PDF, nur wenn bekannt
  "page_end": 2,
  "parser_version": "…",
  "splitter_version": "…",
  // nur bei Seiten aus DeepResearch (source_type "web"):
  "web_url": "…", "web_title": "…", "web_domain": "…", "web_fetched_at": "…", "web_content_hash": "…",
  "research_session": "…"
}
```

Wichtig für die UI:

- **Abschnitt** = `chunk_index + 1` (Anzeige ist 1-basiert).
- Bei zusammengezogenen Nachbar-Chunks liefert die Pipeline `_chunks = [start, end]` und ggf. eine
  Seitenspanne `page_start`/`page_end` über die ganze Passage.
- **Überschriftenpfad** ist `headers`; die UI zeigt `headers.join(" › ")`.

---

## 2. Retrieval

### 2.1 Scope statt globaler Retriever

Der Retriever ist ein Singleton, aber welche Collections durchsucht werden, hängt vom Request ab.
Der Scope wird über eine **ContextVar** gesetzt (`app/rag/retrieval.py`) und von asyncio bzw. den
LangChain-Executors in die Tool-Aufrufe kopiert. Der Chat setzt ihn vor dem Agent-Lauf
(`app/chat/service.py:stream_chat` → `set_scope(ctx.scope)`).

`RetrievalScope` (gekürzt):

```python
@dataclass(frozen=True)
class RetrievalScope:
    collections: tuple[str, ...]              # Wissens-Collections
    session_id: str | None                    # zusätzlich Chat-Anhänge dieser Session
    profiles: tuple[tuple[str, dict], ...]    # Collection -> Profilkonfiguration
    helper: Callable | None                   # LLM für Query-Enhancement
    data_dirs: tuple[tuple[str, str], ...]    # CSV/Excel-Ordner für Pandas-Tools
    indexes: tuple[tuple[str, str], ...]      # Inhaltsverzeichnis je Knowledge
    knowledge_names: tuple[tuple[str, str], ...]  # Collection -> Anzeigename
    specs: tuple[tuple[str, str], ...]        # Collection -> Embedding-Modell
    sparse_langs: tuple[tuple[str, str], ...] # Collection -> BM25-Sprache
    sources: list                             # GESAMMELTE Quellen dieses Requests
    externals: tuple[tuple[str, str], ...]    # fremde Qdrant-Quellen
    identity: dict                            # Nutzer/Gruppen für Zugriffsfilter
    warnings: list                            # nicht erreichbare Quellen
    sql_sources: tuple[tuple[str, str, str], ...]  # Knowledge-UUID
```

- **Wissensauswahl:** `knowledge_ids = null` heißt „alle erlaubten“, eine Liste heißt „nur diese“
  (leer = keine). Wissensbereiche, die am gewählten Modell hängen, sind nur dann Basis, wenn der
  Nutzer sie lesen darf – die Modell-Zuordnung ist **keine** Freigabe. Zusätzliche Bereiche ebenfalls
  nur mit Leserecht.
- **Anhänge** werden über `session_id` in einer eigenen Collection gesucht und **zuerst** abgefragt
  (wer eine Datei anhängt, meint sie meistens).
- **Externe Quellen** laufen einzeln (eigener Client, eigenes Layout, optionaler Zugriffsfilter).
  Fehler werden zu `scope.warnings` (UI zeigt eine Warnung), nie zu einem Chat-Abbruch.

### 2.2 Retrieval-Profil (Standardwerte)

Ein Profil gehört zum **Knowledge**, nicht zum Modell. Fehlt eins, gilt das Standardprofil. Die
mitgelieferte empfohlene Konfiguration („Standard“):

```jsonc
{
  "search":  { "mode": "hybrid", "fusion": "rrf", "dense_weight": 1.0, "sparse_weight": 1.0,
               "candidates": 30, "dense_min_score": null },
  "rerank":  { "enabled": true, "model": "default", "candidates": 30, "min_score": null },
  "mmr":     { "enabled": false, "lambda_mult": 0.5 },
  "query_enhancement": { "mode": "off", "n_queries": 3, "include_original": true },
  "final_k": 5,
  "neighbors": 1
}
```

Varianten: „Gründlich“ (zusätzlich Multi-Query, `final_k 6`) und „Schnell“ (ohne Reranking).
Der Reranker ist global (*Administration › Einlesen & Modelle*, Standard `bge-reranker-base`, auch
per TEI/Infinity möglich), im Profil steht nur `"default"`.

> Diese Defaults wurden auf einem deutschen Testkorpus gemessen. Ohne Neumessung nicht ändern.

### 2.3 Pipeline (Stufen)

`app/rag/pipeline.py:run(question, collections, cfg, client, dense, sparse, …)`

```
1. Query-Enhancement (optional)
   Aus der Nutzerfrage werden n zusätzliche Suchfragen erzeugt (Helfer-LLM).
   include_original steuert, ob die Originalfrage mitgesucht wird.

2. Suche je Frage × Collection
   Modus dense   -> query_points(query=dense_vec, using=DENSE_VECTOR)
   Modus sparse  -> query_points(query=SparseVector(indices, values), using=SPARSE_VECTOR)
   Modus hybrid  -> Prefetch(dense) + Prefetch(sparse) + Fusion
                    - fusion "rrf"  -> RRF (bei ungleichen Gewichten gewichtetes RrfQuery,
                                        Fallback auf ungewichtetes RRF bei altem Server)
                    - fusion "dbsf" -> DBSF
   Jede Trefferliste ist absteigend sortiert (Qdrant-Score).

3. Fusion
   Reciprocal Rank Fusion über alle Trefferlisten:
       score(key) += 1 / (RRF_K + rang + 1)     mit RRF_K = 60
   Dedupliziert nach (collection, point_id), sortiert absteigend.
   Kandidatenpool = rerank.candidates (falls Reranking an) sonst search.candidates.

4. Reranking (optional, empfohlen)
   Cross-Encoder bewertet die Kandidaten gegen die ORIGINALFRAGE (nicht gegen die
   expandierten Fragen). Danach optional min_score-Filter. Fehler -> ohne Reranking weiter.

5. MMR (optional) und Top-k
   MMR auf den Dense-Vektoren der Kandidaten (Relevanz min-max-normalisiert,
   lambda_mult), danach die besten final_k.

6. Nachbar-Chunks (optional, neighbors > 0)
   Jeder Treffer wird durch eine Passage aus chunk_index ± n ersetzt.
   Fehlende Nachbarn werden per scroll(file_group_id, chunk_index in …) geholt,
   in zusammenhängende Läufe zerlegt und je Lauf als eine Passage zusammengefügt
   (page_content = "\n\n".join(...), _chunks = [start, end], Seitenspanne gemerged).
```

Jede optionale Stufe schreibt in einen `Trace` und **fällt bei Fehlern weich zurück**, statt die
Suche abzubrechen.

### 2.4 Mehrere Collections zusammenführen

`MultiCollectionRetriever` gruppiert Collections, die **gleiches Profil, gleiches Embedding-Modell
und gleiche BM25-Sprache** haben, zu einer Pipeline-Ausführung. Vektoren verschiedener Modelle sind
nicht vergleichbar, deshalb keine gemeinsame Suche.

Anschließend werden die Trefferlisten **round-robin** gemischt (Scores über Profile hinweg sind
nicht vergleichbar):

```
nimm Rang 0 aus Liste 1, Liste 2, …; dann Rang 1 aus Liste 1, Liste 2, … usw.
Limit = final_k, bei mehr als einer Liste final_k * 2.
```

Reihenfolge der Listen: **Anhänge zuerst**, dann Wissens-Collections, dann externe Quellen.

### 2.5 Treffer für das LLM formatieren

`app/rag/format.py:format_hits(docs, numbers)` erzeugt pro Treffer einen Block:

```
[n] Quelle: <filename> (Abschnitt <k>) (Seite <p>)
<Text>
```

Details:

- `Abschnitt k` = `chunk_index + 1`; bei Nachbar-Passagen `Abschnitte a–b`.
- `Seite p` bzw. `Seiten a–b` aus `page_start`/`page_end`; ohne Seitenangabe entfällt der Teil.
- Sind **mehrere Knowledge-Bereiche** im Scope, wird zusätzlich
  ` – Knowledge „<Name>“` angehängt.
- Blöcke werden mit `\n\n---\n\n` getrennt.
- Keine Treffer → `Keine passenden Textstellen gefunden.`

### 2.6 Stabile Quellennummern

`app/rag/format.py:record_sources(docs)`:

- Pro Treffer wird ein Eintrag mit `filename`, `score`, `section`, `headers`, `page`, `snippet`
  (max. 240 Zeichen), `collection`, `knowledge` erzeugt.
- Dedupliziert über `(collection, filename, section)`; derselbe Dateiname + Abschnitt in zwei
  Wissensbereichen sind **zwei** Quellen.
- Neue Einträge bekommen `n = len(scope.sources) + 1`. Dieselbe Stelle behält bei einer erneuten
  Suche im selben Request ihre Nummer.
- Die Nummern werden an `format_hits` übergeben, damit `[n]` im LLM-Kontext und `[n]` im Antworttext
  dieselbe Quelle meinen.

`source_entry` liefert genau dieses JSON (ohne `n`/`collection`/`knowledge`):

```jsonc
{
  "filename": "mietvertrag.pdf",
  "score": 0.7312,          // Score der Suche/Neusortierung; kann null sein
  "section": 3,             // Zahl oder "2–3" (1-basiert)
  "headers": ["Mietvertrag", "§ 2 Miete"],
  "page": "Seite 2",        // oder "Seiten 2–3" oder null
  "snippet": "Der Mieter zahlt eine Kaution von …"
}
```

---

## 3. Chat-Backend

### 3.1 Vorbereitung (`prepare_chat`, synchron im Threadpool)

1. Nachricht prüfen, Session laden/erstellen, ggf. letztes Frage-Antwort-Paar für „Neu erzeugen“
   entfernen.
2. Warten, bis die Grundausstattung der App bereit ist (`wait_for_resources`). Embedding- und
   Reranking-Modelle werden **nicht** vorab geladen, sondern beim ersten Gebrauch
   (`app/rag/models_runtime.py`); bei TEI oder Infinity nie.
3. Modell auflösen (`resolve_model`), Zugriff prüfen (`can_use_model`), Tools zusammenstellen.
4. Verlauf laden: gespeicherte Zusammenfassung + alle Nachrichten danach, neue Frage anhängen.
5. Scope bestimmen (Wissensauswahl ∩ Leserechte, lesbares Modell-Wissen als Basis, SQL separat).
   Im DeepResearch-Modus (`research: true`) kommen die Recherche-Werkzeuge dazu (`_start_research`);
   eine Folgefrage im selben Chat setzt das Knowledge dieses Chats fort, statt ein neues anzulegen.
6. Hinweise an die **letzte Nutzernachricht** anhängen (nicht in den Systemprompt, damit der
   Agent-Cache stabil bleibt): Anhänge, Inhaltsverzeichnis (nur wenn klein), SQL-Hinweise.
7. Compaction (falls Budget überschritten) und PII-Maskierung des **ganzen** Kontexts in einem
   Aufruf.
8. Bei Vision-Modell: angehängte Bilder als `image_url`-Blöcke an die letzte Nachricht.
9. Agent bauen (`get_agent`) mit den ausgewählten Tools.

Ohne Wissen und ohne Anhänge werden die Wissens-Tools entfernt und ein
`CONVERSATION_ONLY_HINT` ergänzt; der Agent antwortet dann nur aus dem Gespräch.

### 3.2 Agent und Prompt

- Agent: LangChain `create_agent` mit `recursion_limit = 500`.
- Prompt in drei Schichten:
  1. fester Basis-Prompt in Code (`DocumentAgent.SYSTEM_PROMPT`): Tool-Liste + Regeln, die
     Tool-Aufrufe und Quellenanzeige sicher machen;
  2. Standard-Anweisungen aus der DB (`AGENT_BEHAVIOR_PROMPT`);
  3. modellspezifischer Zusatz (Brand Voice).
- Die für die UI entscheidenden Prompt-Regeln:
  - Dokumentenfrage → `document_search_tool`, Datenanalyse → `list_files` → `preview_data` →
    `run_pandas` (auch Diagramme, Plotly); bei SQL-Knowledge `sql_schema` → `sql_query`, Diagramme
    dort mit `sql_chart`. Diagramme aus Zeichen (Balken, Sparklines) sind verboten.
  - Nur Tool-Ergebnisse verwenden (keine Halluzination).
  - **„Belege jede Aussage aus Dokumenten direkt im Satz mit der Nummer der Fundstelle in eckigen
    Klammern, genau wie in den Suchergebnissen (z. B. ‚Die Kaution beträgt drei Monatsmieten
    [2].‘). Keine eigene Quellenliste am Ende.“**

Genau diese Regel erzeugt die `[n]`-Marker, die das Frontend anklickbar macht.

### 3.3 WebSocket-Protokoll

Client → Server:

```jsonc
{"type":"message","stream_id":"<uuid>","message":"…","session_id":null,
 "knowledge_ids":["<uuid>", "…"] | null,"attachment_ids":["…"],"model":"clone:3","regenerate":false,
 "research":false}
{"type":"stop","stream_id":"<uuid>"}
```

Server → Client (jeder Frame trägt `stream_id`):

| Event | Payload | Bedeutung |
| --- | --- | --- |
| `{"type":"ready"}` | – | Socket bereit |
| `{"token":"…"}` | Textstück | Antworttext anhängen |
| `{"reasoning":"…"}` | Textstück | Denktext anhängen |
| `{"reasoning_new":true}` | – | neuer Denkblock (nach Tool/neuem Modellaufruf) |
| `{"reasoning_done":true}` | – | Denken beendet (Block zuklappen) |
| `{"tool_start":"name"}` | Toolname | Tool-Pille „läuft…“ |
| `{"tool_end":"name"}` | Toolname | Tool-Pille „abgeschlossen“ |
| `{"tool_result":{"name","output","input"}}` | Strings | Ergebnis für den Toggle (live unmaskiert) |
| `{"tool_figure":{data,layout}}` | Plotly-Figur | Diagramm aus `run_pandas`/`sql_chart`; das Modell sieht es nie |
| `{"knowledge_created":{id,name}}` | Objekt | DeepResearch hat ein Knowledge angelegt (Frontend wählt es aus) |
| `{"source_list":[{…}]}` | Quellenobjekte | **nur neue** Quellen seit dem letzten Event |
| `{"warning":"…"}` | Text | z. B. externe Quelle nicht erreichbar |
| `{"compaction":{…}}` | Objekt | Verlauf wurde zusammengefasst |
| `{"done":true,"session_id":"…"}` | – | fertig; jetzt wurde gespeichert |
| `{"error":"…"}` | Text | Fehler |
| `{"type":"cancelled"}` | – | vom Nutzer abgebrochen |

Wichtig: `source_list` wird in `_tool_end` aus `scope.sources[sources_sent:]` erzeugt. Die
Quellenliste wächst also **während** der Antwort mit, sobald ein Such-Tool fertig ist – nicht erst
am Ende.

### 3.4 Gespeichertes Format der Assistenten-Antwort

Nur nach `done` gespeichert. Aufbau:

```
<think>…Denktext…</think>
<Antwort-Markdown mit [n]-Zitaten>

<tools>[{"name":"document_search_tool","input":"…","output":"…"}]</tools>

<sources>[{"n":1,"filename":"…","knowledge":"…","collection":"…","score":0.73,
           "section":3,"headers":["…"],"page":"Seite 2","snippet":"…"}]</sources>

<figures>[{"data":[…],"layout":{…}}]</figures>      (nur bei Diagrammen)
```

Regeln:

- Jeder Denkblock wird vorne als eigener ` thinking…</think>`-Block gespeichert (durch `\n`
  getrennt), damit beim Neuladen mehrere Blöcke getrennt erscheinen. `reasoning_new` im Live-Stream
  markiert den Beginn eines neuen Blocks (neuer Modellaufruf/Tool).
- `<tools>` enthält **maximal 20 Aufrufe**, je **maximal 2000 Zeichen** für Input/Output.
  Gespeichert wird die **maskierte** Fassung (PII), nicht die live angezeigte.
  `</` wird zu `<\/` escaped.
- `<sources>` enthält die komplette Quellenliste mit `n`, `filename`, `knowledge`, `score`,
  `section`, `headers`, `page`, `snippet` (und `collection`).
- `<figures>` steht ganz am Ende (Plotly-JSON, je Figur höchstens 4 MB) und wird wie der Rest der
  Nachricht verschlüsselt gespeichert; das Modell bekommt es beim History-Laden nicht zu sehen.
- Im DeepResearch-Modus nimmt `research_add` jede übernommene Seite als Quelle in `scope.sources` auf und nennt dem Modell die Nummer („als Quelle [n]“); nur so sind die `[n]` im Text anklickbar.
- Quellen aus DeepResearch tragen zusätzlich `url`, `web_title`, `domain`, `fetched_at` (Link statt
  „Seite ansehen“). Quellen aus Chat-Anhängen haben nie `file_group_id` (keine Seitenvorschau, das
  Original wird nicht aufbewahrt).
- Beim History-Laden schneidet die Compaction diese Blöcke für das Modell wieder ab; das Frontend
  parst sie.

### 3.5 Live-Sicht vs. gespeicherte Sicht

- Live: `tool_result`-Event enthält unmaskierten Input/Output (nur Anzeige).
- Gespeichert: maskierter Tool-Block.
- Die UI zeigt live die Live-Ergebnisse, in der Historie die gespeicherten und blendet dann einen
  Hinweis ein, dass gespeicherte Tool-Aufrufe Platzhalter statt Klartext zeigen.

---

## 4. Frontend: Chatverhalten

Referenz: `frontend/src/pages/ChatPage.tsx`, `frontend/src/lib/chatStream.ts`,
`frontend/src/components/chat/Message.tsx`, `frontend/src/components/Markdown.tsx`,
`CodeBlock.tsx`, `TableBlock.tsx`.

### 4.1 Zustand einer Live-Antwort

`applyStreamEvent(last, event)` (immutable) mappt Events auf das Nachrichtenobjekt:

```ts
type LiveMessage = {
  role: "user" | "assistant";
  content: string;
  timeline?: ({ kind: "reasoning"; text: string } | { kind: "tool"; name: string; status: "running" | "done" })[];
  toolResults?: { name: string; output: string; input?: string }[];
  sources?: SourceInfo[];
  streaming?: boolean;
  attachments?: string[]; // Dateinamen der angehängten Dateien
  waiting?: string;       // „Warte, bis „x.pdf“ gelesen ist …“
  failed?: string;        // Fehler-/Abbruchtext → Retry-Leiste
};
```

- `token` → `content += token`
- `reasoning` → an den letzten Denkblock der `timeline` anhängen; `reasoning_new` beginnt einen neuen Block
- `tool_start` → neuen Tool-Eintrag `running` an die `timeline` anhängen (chronologisch)
- `tool_end` → den passenden `running`-Eintrag auf `done` setzen
- `tool_result` → an `toolResults` anhängen
- `source_list` → Quellen anhängen, **dedupliziert über `filename|section`**
- `done` → `streaming = false`

Vor dem Senden werden sofort eine Nutzer-Nachricht und eine leere Assistenten-Nachricht mit
`streaming: true` eingefügt. Bei Fehler wird `content` geleert und `failed` gesetzt; bei Abbruch
bleibt der bisherige Text (oder `*Antwort abgebrochen.*`) und `failed = "abgebrochen"`.

### 4.2 Persistierten Inhalt wieder zerlegen

Beim Laden der Historie besteht `content` aus dem gespeicherten Gesamtstring. `Message` zerlegt
**von hinten nach vorne**:

```ts
splitSources(content)  // letztes <sources>…</sources> am Ende
splitTools(body)       // letztes <tools>…</tools> am Ende
splitThink(body)       // führendes  thinking…</think> (auch ungeschlossen)
```

Eigenschaften, die erhalten bleiben müssen:

- Es wird jeweils das **letzte** Vorkommen gesucht (`lastIndexOf`), damit ein `<tools>` im Fließtext
  den Text nicht abschneidet.
- Der Block muss **am Ende** stehen (Regex `^…\s*$`), sonst bleibt der Text unverändert.
- Kaputtes JSON → Block wird entfernt, aber die App stürzt nicht ab (nur Body bleibt).
- Live haben `sources`/`toolResults` Vorrang; die geparsten Blöcke sind der Fallback für die
  Historie.

### 4.3 Zitate: `[n]` → Chip → Klick

**Vor dem Markdown-Rendern** werden bekannte Quellennummern in Links umgeschrieben
(`Markdown.tsx:linkCitations`):

```ts
// Nur außerhalb von ```-Codeblöcken.
content
  .split(/(```[\s\S]*?```)/g)
  .map((part, i) => i % 2 === 1 ? part : part.replace(
    /\[(\d{1,3})\](?![(:\[])/g,
    (m, d) => known.has(Number(d)) ? `[${d}](#src-${d})` : m
  ))
  .join("");
```

- `known` = Menge der `n` aus den vorhandenen Quellen.
- Unbekannte Nummern bleiben normaler Text.
- `[2](http…)` oder `[2][ref]` werden nicht umgeschrieben (Negative Lookahead).
- Inline-Code wird nicht gesondert geschützt, nur Fenced Code.

Der Markdown-Renderer überschreibt `a`:

- `href` passt auf `^#src-(\d+)$` → **Superscript-Chip**:
  - `<sup><a>` mit kleinem, abgerundetem Stil (`bg-surface-muted`, `text-primary`),
  - `title` = `Dateiname`, `, Seite …`, `, Abschnitt …`, ` · Score 0.731`,
  - Klick: `preventDefault()` und `onCite(n)`.
- Alle anderen Links öffnen in neuem Tab (`target="_blank" rel="noreferrer noopener"`).

`onCite(n)` in `Message` (`citeSource`):

1. `setSourcesOpen(true)` – Quellenliste aufklappen.
2. `setActiveSource(n)` – Quelle hervorheben.
3. Nach **zwei** `requestAnimationFrame`s
   `document.getElementById(`${uid}-source-${n}`)?.scrollIntoView({behavior:"smooth", block:"center"})`.
4. Nach 3 s wird die Hervorhebung (`activeSource`) zurückgesetzt.

`uid` kommt aus React `useId()`; dadurch sind die Anker pro Antwort eindeutig, weil jede Antwort
ihre eigenen Quellen ab `[1]` hat.

### 4.4 Quellenliste (einklappbar)

`SourcesBlock`:

- `Collapsible`-Panel, Rahmen, dezent (`border-border-base`, `bg-surface`).
- Trigger: Chevron (rotiert bei offen) + **`Quellen (n)`**.
- Standard: **zugeklappt**.
- Jede Quelle als Listenzeile mit eigener ID `${uid}-source-${n}`:
  - `[n]` grau,
  - **Dateiname** fett,
  - optional ` · Knowledge „Name“` **nur wenn mehr als ein Wissensbereich** in der Antwort ist,
  - optional ` · Seite 2` bzw. ` · Seiten 2–3`,
  - optional ` · Abschnitt 3` bzw. ` · Abschnitte 2–3`,
  - optional ` · Überschrift › Unterüberschrift` (aus `headers`),
  - optional Snippet, einzeilig abgeschnitten (`truncate`), voll im `title`-Tooltip,
  - rechts ein Score-Badge mit **3 Dezimalstellen** (`0.731`) oder `–`, Tooltip
    „Score aus Suche und Neusortierung (höher = relevanter)“.
- Aktive Quelle (nach Zitat-Klick): `bg-primary/10 ring-1 ring-primary/40`, 3 s lang.

Anzeige der Quelle hängt ausschließlich an den vom Server gelieferten Feldern – das Frontend
berechnet keine Abschnitte oder Seiten selbst.

### 4.5 Tool-Aufrufe und Tool-Ergebnisse

**Während des Streams** erscheint pro Tool eine Pille (`ToolIndicator`):

- Icon + deutsches Label je Toolname; unbekannte Tools: Werkzeug-Icon + Rohname.
- `running`: pulsierend, Primärrahmen, Text „<Label> läuft…“.
- `done`: grüner Rahmen, Häkchen, Text „<Label> abgeschlossen“.

Label-Mapping (muss gepflegt werden, sonst Rohname):

| Tool | Label | Icon |
| --- | --- | --- |
| `web_search_tool` | Internet-Suche | Globe |
| `document_search_tool` | Dokumentensuche | Search |
| `list_files` | Dateiauflistung | FileText |
| `preview_data` | Datenvorschau | FileSearch |
| `run_pandas` | Datenanalyse | BarChart3 |
| `sql_schema` | Datenbank-Schema | Database |
| `sql_query` | Datenbankabfrage | Database |
| `sql_find_values` | Wertesuche | Search |
| `sql_chart` | Datenbank-Diagramm | BarChart3 |
| `research_create` | Recherche anlegen | Database |
| `research_add` | Seite übernehmen | Globe |
| `list_summaries` | Ablagen auflisten | List |
| `read_summary` | Ablage lesen | Table |
| `write_summary` | Ablage speichern | FileText |
| `edit_summary` | Ablage bearbeiten | FileText |

**Tool-Ergebnisse** stehen unter einem Text-Toggle:

- Link „Tool-Ergebnisse anzeigen“ / „Tool-Ergebnisse ausblenden“ (standardmäßig aus).
- Pro Ergebnis ein `<pre>`:

  ```
  [<name>]
  Eingabe:
  <input>

  Ergebnis:
  <output>
  ```

  (Ohne `input` entfällt der Eingabe-Teil.)
- Stammen die Ergebnisse aus der gespeicherten Historie (keine Live-`toolResults`), erscheint der
  Hinweis: „Gespeicherte Werkzeug-Aufrufe zeigen Platzhalter statt Klartext (aus Datenschutzgründen
  wird nur die maskierte Fassung abgelegt).“
- Die Tool-Pillen (`tools`) erscheinen nur live, nicht aus der Historie; die Historie hat nur den
  `<tools>`-Block.

### 4.6 Denk-Block

- Quelle live: `reasoning`-/`reasoning_new`-Events (chronologische `timeline`); aus der Historie: alle
  führenden `thinking`-Blöcke.
- `ReasoningBlock` ist ein `Collapsible` mit Trigger „Denken“ (Chevron).
- `reasoning_new` trennt Denkblöcke nach Tool-Aufrufen/neuen Modellaufrufen; mehrere Blöcke
  erscheinen getrennt in der Reihenfolge.
- Darstellung: Absätze bleiben erhalten; innerhalb eines Absatzes wird nach Satzende vor
  Großbuchstaben umbrochen (Regex lässt `3.5`, `z. B.` heil), jeder Satz in eigener Zeile,
  `whitespace-pre-wrap`, kleinere Sans-Schrift.

### 4.7 Markdown, Code, Tabellen

Reihenfolge der rehype-Plugins ist **kritisch**:

```tsx
remarkPlugins={[remarkGfm]}
rehypePlugins={[rehypeSanitize, [rehypeHighlight, {
  detect: false,
  plainText: ["text", "txt", "plaintext"],
  languages: { ...common, dockerfile }
}]]}
```

- Erst sanitisieren, **dann** highlighten; sonst entfernt der Sanitizer die `hljs-*`-Klassen.
- Keine Spracherkennung; unbekannte Sprachen bleiben ohne Farben.
- `pre` → `CodeBlock`: Kopfzeile mit Sprache (Fallback `text`), Buttons „Zeilen umbrechen“,
  „Ein-/Ausklappen“ (nur > 25 Zeilen und nicht während des Streamens) und „Kopieren“ („Kopiert“).
  Eingeklappt: „<n> Zeilen eingeklappt“. Kopf bleibt bei langen Blöcken sticky.
- `table` → `TableBlock`: Scroll-Container, fixierter Kopf, beim Überfahren Aktionen „Kopieren“
  (als Markdown-Tabelle) und „CSV“ (Download mit BOM).
- Streaming: `Markdown` ist memoized und rendert höchstens einmal pro Animation Frame.

### 4.8 Layout, Scrollen, Aktionen

- Nutzer-Nachricht: dezente Bubble rechts (`max-w-[85%]`, gerundet, `bg-surface-muted`).
- Assistent: Fließtext in voller Breite, kein Rahmen.
- Chatfenster: zentriert, `max-w-5xl`, Nachrichten mit `gap-6`.
- Auto-Scroll nur, wenn der Nutzer **nah am Ende** ist:
  `scrollHeight - scrollTop - clientHeight < 160`; nach dem Senden wird hart ans Ende gescrollt.
- Unter einer fertigen Antwort: „Antwort kopieren“ und (nur letzte Antwort, nicht gestreamt)
  „Neu erzeugen“.
- Fehler/Abbruch: Retry-Leiste mit „Erneut versuchen“; Retry entfernt das letzte Paar lokal und
  sendet die Frage erneut (eine fertige Antwort ersetzt der Server per `regenerate`).
- Anhänge erscheinen als Chips an der Nutzer-Nachricht; solange gelesen wird, zeigt die
  Assistenten-Nachricht „Warte, bis „…“ gelesen ist …“.
- Während des Sendens ist der Composer gesperrt und bietet „Stopp“; Stopp bricht den Stream ab.

---

## 5. Nachtbau in einem anderen Projekt – Checkliste

### Backend

1. **Chunks** mit `filename`, `headers` (Liste), `chunk_index` (0-basiert), `chunk_total`,
   `file_group_id`, `page_start`/`page_end` (wenn bekannt) speichern.
2. **Retrieval-Pipeline** wie in §2.3; mindestens Hybrid-Suche + RRF + Top-k. Reranking und
   Nachbarn sind optional, aber empfohlen.
3. **Scope/Request-Kontext** statt globaler Collection-Auswahl.
4. **Treffer nummerieren** (`record_sources`) und Nummern beim Formatieren verwenden (§2.5/2.6).
5. **Prompt-Regel** für In-Satz-Zitate `[n]` und „keine eigene Quellenliste am Ende“.
6. **Streaming-Events** wie in §3.3, insbesondere `source_list` nach jedem Tool-Ende.
7. **Speicherformat** ` thinking`/`<tools>`/`<sources>` exakt wie in §3.4.

### Frontend

1. Markdown-Renderer mit GFM + Sanitize → Highlight (Reihenfolge!).
2. **Zitat-Umschreibung** vor dem Rendern; eigener `a`-Renderer für `#src-n` → Chip + `onCite`.
3. **Quellenpanel** mit stabilen Anker-IDs pro Antwort, Aufklappen/Scrollen/Hervorheben.
4. **Tool-Pillen** mit Status-Übergang `running` → `done` und Label/Icon-Map.
5. **Tool-Ergebnis-Toggle** mit `<pre>`-Format.
6. **Denk-Block** (Collapsible) inkl. History-Parsing.
7. **History-Parser** für die drei Blöcke, tolerant gegenüber kaputtem JSON.
8. **Code/Tabellen-Blöcke** mit Kopfzeile/Kopieren/CSV.

### Minimale Verträge

```ts
type SourceInfo = {
  n?: number;
  filename: string;
  knowledge?: string;
  score: number | null;
  section: string | number | null;   // 1-basiert oder "a–b"
  page?: string | null;              // "Seite 2" / "Seiten 2–3"
  headers?: string[] | Record<string, string> | null;
  snippet?: string;
};

type ToolResult = { name: string; output: string; input?: string };
type ToolCall = { name: string; status: "running" | "done" };
```

---

## 6. Fallstricke

- **Nummern pro Antwort, nicht global:** Jede Antwort beginnt bei `[1]`. Deshalb `useId()` im
  Anker und die Quellenliste je Nachricht rendern.
- **Nur bekannte Nummern verlinken:** sonst werden Fußnoten o. Ä. im Fließtext zu toten Links.
- **Codeblöcke ausnehmen:** `[1]` in ```-Blöcken darf nicht umgeschrieben werden.
- **Block-Reihenfolge:** `<tools>` **vor** `<sources>` speichern und von hinten parsen; ein
  `<tools>` im Text darf nicht als Block gelten (deshalb `lastIndexOf` + „muss am Ende stehen“).
- **Score ist nicht vergleichbar:** Über Profile/Collections hinweg sind Scores unterschiedlich
  skaliert; angezeigt wird trotzdem ein Wert. Nicht für Sortierung im Frontend verwenden.
- **Live ≠ gespeichert:** Tool-Ergebnisse live unmaskiert, gespeichert maskiert. Nicht die
  gespeicherte Fassung als „das, was das Modell gesehen hat“ darstellen, ohne Hinweis.
- **Streaming-Throttle:** Markdown höchstens einmal pro Frame rendern, sonst ruckeln lange
  Antworten.
- **Sanitize/Highlight-Reihenfolge:** Highlight nach Sanitize, sonst keine Farben.
- **Abschnitt/Seite nie im Frontend berechnen:** Nur anzeigen, was der Server liefert.

---

## 7. Referenzdateien

| Thema | Datei |
| --- | --- |
| Scope, ContextVar, Multi-Collection-Merge | `app/rag/retrieval.py` |
| Pipeline (Suche, RRF, Rerank, MMR, Nachbarn) | `app/rag/pipeline.py` |
| Profil-Definitionen und Seeds | `app/rag/profiles.py` |
| Query-Enhancement | `app/rag/queries.py`, `app/rag/helper.py` |
| Treffer → LLM-Kontext, Quellennummern | `app/rag/format.py` |
| Chat-Vorbereitung, Stream-Events, Speichern | `app/chat/service.py` |
| WebSocket-Transport | `app/api/chat.py` |
| Agent und Basis-Prompt | `app/agent/document_agent.py` |
| Dokumentensuche-Tool | `app/agent/tools/custom_tools.py` |
| DeepResearch-Werkzeuge | `app/agent/tools/research.py` |
| SQL-Werkzeuge (inkl. `sql_chart`) | `app/knowledge/sql/tools.py` |
| Chat-Seite (Zustand, Senden, Retry) | `frontend/src/pages/ChatPage.tsx` |
| Event-Mapping | `frontend/src/lib/chatStream.ts`, `frontend/src/lib/chatSocket.ts` |
| Nachricht, Quellen, Tools, Reasoning | `frontend/src/components/chat/Message.tsx` |
| Markdown, Zitate, Sanitize/Highlight | `frontend/src/components/Markdown.tsx` |
| Codeblock | `frontend/src/components/chat/CodeBlock.tsx` |
| Tabellenblock | `frontend/src/components/chat/TableBlock.tsx` |
