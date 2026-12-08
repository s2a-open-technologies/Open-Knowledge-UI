# Audit-Checkliste: Open Knowledge UI (Selbstauskunft)

> Jede Zeile mit Fundstelle. Status: ✅ vorhanden · ⚠️ teilweise · ❌ fehlt. Stand: gegen den Code verifiziert am 2026-12-08 (Tags bis v0.3.1, plus unveröffentlichte Änderungen). Vor Wiederverwendung gegen den Code prüfen. Orientierung, keine Zertifizierung, keine Rechtsberatung.

## Security

| Prüfpunkt | Status | Fundstelle/Beleg | Kommentar |
|---|---|---|---|
| Passwort-Hashing | ✅ | `app/auth/users.py` (`generate_password_hash`/`check_password_hash`, Werkzeug) | Konstante Laufzeit bei unbekanntem Konto über `_DUMMY_HASH` (`app/auth/users.py:54`) |
| Sitzung / Secret Key | ⚠️ | `app/core/csrf.py`, `app/core/session_idle.py` | Schlüssel wird zufällig erzeugt und in der DB gespeichert (`SECRET_KEY` sensibel), keine Rotation. Cookie-Flags explizit: `HttpOnly`, `SameSite=Lax`; `Secure` über `SESSION_COOKIE_SECURE` (opt-in, für HTTPS-Bereitstellung). Die Sitzung endet nach 30 Minuten ohne Bedienung (`IDLE_SECONDS`) |
| Zugangsdaten verschlüsselt at rest | ✅ | `app/core/crypto.py` (`EncryptedText`, `encrypt_existing`, Format `enc:v1:<Fernet-Token>`) | API-Keys der Verbindungen, LDAP/OIDC-Secrets, Quellen-Keys (auch die Passwörter der SQL-Quellen) und sensible Settings beim Start einmalig verschlüsselt (idempotent); nie ausgeliefert (nur `has_key`); kaputter Schlüssel bricht den Start ab (`SecretKeyError`) statt leeren Zugangsdaten |
| Key-Rotation | ✅ | `app/core/crypto.py` (`ENCRYPTION_KEY` Komma-Liste: erster verschlüsselt, alle entschlüsseln) | Rotation = alte Keys anhängen und mit dem neuen neu verschlüsseln; Standortverschlüsselung der Schlüsseldatei 0600 |
| Secrets nie im Repo | ✅ | `env.example`, `.gitignore`; Standardpasswort nur als Startwert | `admin`/`admin` beim ersten Start muss geändert werden (`README.md`, `SECURITY.md`) |
| Rollen / RBAC | ✅ | `app/auth/auth.py` (`require_role`), `app/auth/access.py` (Gruppen, Grants) | Rollen user/editor/admin, Knowledge und Modelle pro Gruppe freigebbar |
| Rollen aus Fremdgruppen | ✅ | `app/auth/external.py:sync_groups` | Externe Gruppen vergeben nie Rollen und legen keine Gruppen an |
| Injection-Schutz (LDAP/SQL) | ✅ | `app/auth/ldap.py` (`escape_filter_chars`), SQLAlchemy ORM; Test `tests/test_external_auth.py` | `run_pandas` mit Blockliste (`SECURITY.md`) |
| OIDC-Prüfung | ✅ | `app/auth/oidc.py` (PKCE, `state`, `nonce`, Signatur über JWKS, `iss`, `aud`, `exp`) | Konto-Verknüpfung nur über `sub`, nie über den Namen (Test `test_oidc_never_links_an_existing_account_by_name_only`) |
| CSRF | ✅ | `app/core/csrf.py` (Session-Token, Cookie-Spiegel, `X-CSRF-Token` per `hmac.compare_digest`), Test `tests/test_csrf.py` | Alle POST/PUT/PATCH/DELETE; Rotation bei Login/Logout; `SameSite=Lax` zusätzlich |
| CORS | ✅ | kein CORS-Header gesetzt (gleiche Herkunft) | |
| Rate-Limiting | ⚠️ | `app/auth/users.py` (5 Fehlversuche je Konto, 20 je IP, 300 s) | Zähler **im Prozessspeicher** (für den einzelnen gunicorn-Worker beabsichtigt), weg nach Neustart. Nur Login |
| MFA | ❌ | - | Nur über OIDC-Anbieter (dessen MFA) möglich |
| Security-Header | ✅ | `app/core/security_headers.py` (in `create_app` registriert), Test `tests/test_security_headers.py` | CSP (Skripte/Verbindungen gleiche Herkunft; `style/script` mit `unsafe-inline` wegen Theme-Bootstrap), `X-Frame-Options: DENY` + `frame-ancestors`, `nosniff`, `Referrer-Policy`; HSTS nur bei `SESSION_COOKIE_SECURE`. Mit `SECURITY_HEADERS=off` abschaltbar (Proxy setzt selbst) |
| Sicherheitsrelevante Tests | ✅ | `tests/test_users.py`, `tests/test_access.py`, `tests/test_external_auth.py`, `tests/test_external_sources.py` | SSRF-/Link-Local-Sperre in `app/llm/registry.py:_reject_link_local` |
| Disclosure-Prozess | ✅ | `SECURITY.md` | Antwort innerhalb 72 h zugesagt |
| Container nicht als root | ✅ | `Dockerfile` (`APP_UID=1000`, gid 0), `entrypoint.sh` (gosu-Abgabe, chown der Volumes), Tool-Worker uid 10001 | App-Bild non-root; bestehende root-Volumes werden beim Start übernommen (Gruppe 0); Parakeet-Image als GPU-Dienst wie gehabt |
| Code- und Office-Ausführung getrennt von der App | ✅ | `tool_worker/` (eigenes Image; `sandbox.py`, `child.py`, `figures.py`, `office.py`), `docker-compose.yml` (`read_only`, `cap_drop: ALL`, `no-new-privileges`, `internal`-Netz), Tests `tests/test_tool_worker_*.py` | `run_pandas` und `sql_chart` (Pandas, SciPy, statsmodels, DuckDB, Plotly) und LibreOffice (Word/ODT → PDF) laufen nur dort, ohne Netz. DuckDB: `enable_external_access=false`, Konfiguration gesperrt (SQL-Text sieht die AST-Prüfung nicht). Grenzen: `docs/tool-worker-api.md` |
| Abruf aus dem Internet getrennt von der App | ✅ | `tool_worker/fetch.py`, Compose-Dienst `tool-worker-fetch` im Netz `fetch-worker-net`, `app/agent/tools/research.py` (nur URLs aus der Suche), Tests `tests/test_tool_worker_fetch.py`, `tests/test_research.py` | Öffentliche Adressen only (Loopback, privat, Metadaten, IPv6-Tricks gesperrt), IP-Pinning gegen Rebinding, Weiterleitungen einzeln geprüft, Größen-/Zeitgrenze (HTML 5 MB, PDF 25 MB mit `%PDF-`-Prüfung), robots.txt. Der Worker erreicht keine internen Dienste. Webtext ist nicht vertrauenswürdig: das Werkzeug schreibt nur in das selbst angelegte Knowledge. |
| DB/Qdrant nicht öffentlich | ⚠️ | Qdrant ohne `ports`-Block nur im Compose-Netz, Postgres nur an `127.0.0.1` (`POSTGRES_PORT`), Redis ohne Port (`docker-compose.yml`) | Exponiert am Host: App 8083, SearXNG 8081, PII-Filter (entityguard) 8082 (unauthentifiziert — betriebsabhängig); `QDRANT_API_KEY` optional |
| Endpunkte mit Geheimnissen nur für Admins | ✅ | `/api/admin/*` mit `@require_role("admin")`; Geheimnisse nur als `has_*` | |
| Protokollierung sicherheitsrelevanter Ereignisse | ✅ | `audit_log`-Tabelle (Migration `0036`), `app/auth/audit.py` (best-effort), Admin-API `GET /api/admin/audit` + Reiter *Administration › Protokoll* | Anmeldung ok/fehler/throttled, externe Anmeldungen, Abmeldung, Passwortwechsel, Kontoverwaltung, Gruppen, Freigaben, Datenexport; keine Rotation/Aufbewahrung |

## Datenschutz / DSGVO

| Prüfpunkt | Status | Fundstelle/Beleg | Kommentar |
|---|---|---|---|
| Datenflussdiagramm / VVT-Start | ✅ | `docs/data-mapping.md` | |
| Art.-32-Maßnahmen | ⚠️ | `SECURITY.md`, diese Liste | Verschlüsselung at rest auf App-Ebene für Zugangsdaten, Nachrichten, Titel und Seitenbilder; Dokumente im Datenordner und Qdrant im Klartext (Plattenverschlüsselung beim Betreiber) |
| Pseudonymisierung | ⚠️ | `app/chat/pii_client.py`, `docs/sanitizer-api.md` | Herstellerneutrale Schnittstelle. Nutzereingaben werden vor dem LLM maskiert, wenn ein Filter eingerichtet ist; bei Filterfehler bricht der Chat mit Fehlermeldung ab (fail-closed), der ganze Kontext inkl. Verlauf und Compaction wird maskiert, die Antwort live zurückübersetzt (`app/chat/pii_session.py`). Lücke: Dokument-Treffer gehen unmaskiert ans Modell. Websuche bricht bei Filterfehler ab und läuft ohne Filter nur nach ausdrücklicher Freigabe |
| Datenminimierung | ✅ | Chat-Anhänge werden mit dem Chat gelöscht (`app/chat/attachments.py:cleanup_session_attachments`), Originale werden nach dem Einlesen verworfen (`INGEST_KEEP_ORIGINAL` aus), Chat-Hintergrund bleibt im Browser | Aufbewahrungsfrist für Chats ist opt-in (siehe unten) |
| Berichtigung | ✅ | Anzeigename/Passwort (`app/api/auth.py:change_password`, `app/auth/user_admin.py`) | |
| Löschung | ✅ | Chat (`app/api/chat.py:delete_session_route`), eigene Dokumente (`app/api/documents.py:delete_document`), Benutzer samt Chats (`app/auth/user_admin.py:delete_user`) | Benutzer löschen entfernt Chats, Anhänge, Ablagen, Mitgliedschaften, Freigaben; Dokumente in gemeinsamen Knowledge bleiben (ohne Uploader), siehe Data Mapping, Lücke 3. Backups nicht betroffen |
| Auskunft / Übertragbarkeit | ✅ | `GET /api/me/export` (`app/api/auth.py:export_my_data`), Logik `app/chat/data_export.py` (`tests/test_data_export.py`), UI *Mein Konto › Daten exportieren* | JSON mit Profil, eigenen Chats/Ablagen/Dokument- und Anhang-Referenzen; fremde Inhalte nie enthalten |
| Widerspruch | ⚠️ | Betreiberprozess | |
| TLS zu externen Endpunkten | ⚠️ | LDAP prüft Zertifikate (`app/auth/ldap.py`); LLM-/Quellen-URLs vom Admin wählbar | `http://` ist erlaubt, Betreiber verantwortlich |
| Auftragsverarbeiter dokumentiert | ⚠️ | `docs/data-mapping.md` ("Externe Stellen") | Hängt von der Konfiguration ab |
| Aufbewahrungsfristen | ⚠️ | `app/chat/retention.py`, Einstellung `CHAT_RETENTION_DAYS` (*Administration › Protokoll*) | Nur für Chats und nur auf Wunsch (Standard aus); Audit-Log, Dokumente und Ablagen ohne automatische Löschung |
| Bekannte Lücken benannt | ✅ | `docs/data-mapping.md` | |

## Lizenz / Compliance

| Prüfpunkt | Status | Fundstelle/Beleg | Kommentar |
|---|---|---|---|
| `LICENSE` vollständig | ✅ | `LICENSE` (AGPL-3.0) | |
| Copyright konsistent | ✅ | Dateiköpfe "SPDX-FileCopyrightText: 2026 S2A Open Technologies gGmbH" (+ Copyright-Zeile), generiert per Skript | Rechteinhaber GmbH, Urheber Christopher Abanilla (`AUTHORS.md`) |
| SPDX-Header | ✅ | 105 Quelldateien mit `SPDX-License-Identifier: AGPL-3.0-or-later` + `SPDX-FileCopyrightText`; Rest per `REUSE.toml` (Override) | Fonts (`OFL-1.1` unter `LICENSES/`) sind ausdrücklich als Fremdcode annotiert |
| `AUTHORS` / `THIRD_PARTY_NOTICES` | ✅ | `AUTHORS.md` (Rechteinhaber/Urheber), `THIRD_PARTY_NOTICES.md` (generiert über `scripts/third_party.py`: 197 Python- + 261 npm-Pakete, Stand 2026-10-15) | Generierte Snapshots; nach Dependency-Updates neu erzeugen |
| Contributor CLA | ✅ | [`CLA.md`](../CLA.md) (Teil A Einzelpersonen, Teil B Unternehmen), Verweise in `CONTRIBUTING.md`, `AUTHORS.md`, `README.md` und PR-Template | Übertragung der übertragbaren Verwertungsrechte; Urheberrecht verbleibt beim Contributor (§ 29 UrhG) |
| Lockfiles | ✅ | `uv.lock`, `frontend/package-lock.json` | CI nutzt `uv sync --frozen` |
| Automatische Lizenzprüfung / `reuse lint` | ✅ | `REUSE.toml`, `LICENSES/OFL-1.1.txt`, `uvx reuse lint` läuft durch (`reuse` nicht als Projekt-Dep; ad hoc via uvx) | CI-Integration optional nachholen |
| SBOM pro Image | ✅ | `.github/workflows/images.yml` (`sbom`-Job, `anchore/sbom-action`, CycloneDX je Image als Artefakt) | Läuft erst mit dem nächsten Image-Build (GitHub-Runner) |

## Projekt-Health / Governance

| Prüfpunkt | Status | Fundstelle/Beleg | Kommentar |
|---|---|---|---|
| CI/CD | ✅ | `.github/workflows/ci.yml`, `release.yml`, `images.yml` (Multi-Arch-Images, Push by Digest) | Actions auf SHAs gepinnt |
| Dependabot | ⚠️ | `.github/dependabot.yml` | GitHub-Actions, npm (frontend) und Docker (3 Dockerfiles); `pip`/`uv` bewusst nicht (uv.lock gepinnt, Aktualisierung manuell über `uv`) |
| Lint in CI | ✅ | `ci.yml`: hartes Ruff-Gate (`--select E4,E7,E9/F`-Basisregeln) + Statistik-Schritt ohne Exit-Code für Altlasten | Weite Regelsätze (BLE/UP/DTZ …) bewusst informativ; Basis-Regelwerk grün gehalten |
| CONTRIBUTING / CODE_OF_CONDUCT / SECURITY | ✅ | `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md` | |
| CHANGELOG | ✅ | `CHANGELOG.md` (Keep a Changelog) | |
| Issue-/PR-Vorlagen | ✅ | `.github/ISSUE_TEMPLATE/`, `.github/pull_request_template.md` | |
| Versionierung und Tags | ✅ | `scripts/release.py`, Tags v0.1.0 bis v0.3.1 | Container-Images via Sigstore keyless signiert (`images.yml`, `cosign sign`, GitHub-OIDC, verifizierbar per `cosign verify`) |
| Testabdeckung | ⚠️ | Backend: rund 1290 Tests (`pytest tests`, 2026-12-08 gesammelt; SQLite, Postgres-Varianten per `TEST_DATABASE_URL`, echte SQL-Server per `SQL_TEST_*`); Frontend: 111 vitest-Tests in 17 Dateien (Markdown-Sanitizer-Regression, CodeBlock, TableBlock, Message-Block-Extraktion, Chat-Stream, API-Fehlerbehandlung, Theme/Draft, Chat-Hintergrund), Typprüfung + Build im CI | Frontend: keine E2E-/Browser-Interaktionstests |
| Bus-Faktor | ⚠️ | ein Maintainer | Mitigiert: Codex-/Agentenwissen in `AGENTS.md`/`CLAUDE.md`, automatisierte Releases (`scripts/release.py` + Workflows), dokumentierte Runbooks |
| Health-Endpunkt | ✅ | `app/api/pages.py:health` (`/health`) | |
| Reproduzierbare Builds | ✅ | Lockfiles (`uv.lock`, `package-lock.json`), CI nutzt `--frozen`; alle Basis-Images auf Manifest-Digest gepinnt (multi-arch; Dependabot zieht Digest + Tag) | Compose-Runtime-Images (qdrant, postgres, searxng) bleiben Tags — Betreiber-Konfiguration |

## Zusammenfassung

**Stärken:** saubere Rollen- und Gruppenprüfung, Geheimnisse werden nie ausgeliefert und liegen seit 0.2.5 verschlüsselt at rest (Fernet, Rotation über `ENCRYPTION_KEY`-Liste, Start bricht bei kaputtem Schlüssel ab), Login-Härtung inkl. OIDC/LDAP mit Tests, CSRF-Token und explizite Cookie-Flags, SSRF-Sperre (auch für den Seitenabruf der Recherche), Disclosure-Prozess, CI mit gepinnten Actions, Löschwege für Chats, Dokumente und Benutzer.

**Lücken (Reihenfolge nach Wirkung):**
1. Keine **Aufbewahrungsregeln** (Audit-Log wächst ohne Rotation/Anonymisierung; Chats ohne automatische Löschung) — Betreiber legt Fristen fest.
2. Keine lokale **MFA** — nur über den OIDC-Anbieter.
3. Login-Sperre nur **im Prozessspeicher** (für `-w 1` beabsichtigt, weg bei Neustart).
4. Release-Supply-Chain: Container-Images sind mit cosign signiert und haben ein SBOM, Basis-Images sind auf Digest gepinnt; offen bleiben Python-Abhängigkeiten ohne automatisches Bot-Update (uv manuell) und die nicht signierten Git-Tags.
5. PII-Lücke: Dokument-Treffer (Werkzeug-Ergebnisse) gehen **unmaskiert** ans Modell (`docs/data-mapping.md`, Lücke 4).
6. CSP toleriert Inline-Skripte/Stile (Theme-Bootstrap) — kein Schutz gegen Inline-Injektion, nur gegen fremde Skriptquellen.
