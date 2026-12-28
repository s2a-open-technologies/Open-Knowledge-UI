# Open Knowledge UI - A privacy-focused, self-hosted RAG system
# SPDX-FileCopyrightText: 2026 S2A Open Technologies gGmbH
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 S2A Open Technologies gGmbH
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.

"""
SQLAlchemy Models für Open Knowledge UI (Single-User)
"""

import uuid as _uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    false,
    true,
)
from sqlalchemy.orm import declarative_base, relationship

from app.core.crypto import EncryptedText

Base = declarative_base()


class User(Base):
    """Benutzer mit fester Rolle (admin, editor, user)."""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    username = Column(String(80), nullable=False, unique=True)
    display_name = Column(String(120))
    password_hash = Column(String(255), nullable=False)
    # Feste, nie wiederverwendete Kennung: Ordnernamen, Schluessel-Zuordnung (data_keys), AAD
    uuid = Column(
        String(36), nullable=False, unique=True, default=lambda: str(_uuid.uuid4())
    )
    # Name der direkten Rolle (Tabelle roles); Rechte kommen zusaetzlich aus den Rollen der Gruppen
    role = Column(String(60), nullable=False, default="user")
    is_active = Column(Boolean, nullable=False, default=True)
    # Herkunft des Kontos: 'local' (Passwort hier), 'ldap' oder 'oidc' (extern angemeldet)
    auth_source = Column(
        String(20), nullable=False, default="local", server_default="local"
    )
    external_id = Column(String(255), index=True)  # OIDC-sub bzw. LDAP-DN
    external_groups = Column(Text)  # JSON: beim letzten Login gemeldete Gruppennamen
    created_at = Column(DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<User(id={self.id}, username='{self.username}', role='{self.role}')>"


class ChatSession(Base):
    """Chat-Sessions"""

    __tablename__ = "sessions"

    id = Column(String(36), primary_key=True)
    # Besitzer des Chats; NULL nur bei Altbestand vor dem Nutzermodell.
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    title = Column(String(255))
    # Compaction: Zusammenfassung der aelteren Nachrichten (bis einschliesslich summary_through_id)
    summary = Column(Text, nullable=True)
    summary_through_id = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    # Archiv: gesetzt = Chat steht nicht mehr in der Seitenleiste, bleibt les- und wiederherstellbar
    archived_at = Column(DateTime, nullable=True, index=True)

    # Relationships
    messages = relationship(
        "Message", back_populates="session", cascade="all, delete-orphan"
    )

    def __repr__(self):
        return f"<ChatSession(id='{self.id}', title='{self.title}')>"


class Message(Base):
    """Chat-Nachrichten"""

    __tablename__ = "messages"

    id = Column(Integer, primary_key=True)
    session_id = Column(
        String(36),
        ForeignKey("sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role = Column(String(20), nullable=False)  # 'user' oder 'assistant'
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    session = relationship("ChatSession", back_populates="messages")

    def __repr__(self):
        return f"<Message(id={self.id}, session_id='{self.session_id}', role='{self.role}')>"


class Knowledge(Base):
    """Knowledge-Bereich: eigene Qdrant-Collection mit eigener Ingestion-Konfiguration.

    Der Standard-Bereich (``is_default``) nutzt die urspruengliche Collection
    ``open_knowledge_ui`` und die urspruenglichen Datei-Ordner.
    """

    __tablename__ = "knowledge"

    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    description = Column(Text)
    collection_name = Column(String(100), nullable=False, unique=True)
    # Feste Kennung fuer den Datenschluessel des Bereichs (data_keys) und als AAD
    uuid = Column(
        String(36), nullable=False, unique=True, default=lambda: str(_uuid.uuid4())
    )
    is_default = Column(Boolean, nullable=False, default=False)
    embedding_model = Column(String(255))
    embedding_dimension = Column(Integer)
    # Modell, mit dem die Vektoren entstanden (JSON, siehe app/rag/models_runtime.py), und
    # Signatur aus Modell + Chunk-Einstellungen + Parser/Splitter-Version.
    embedding_spec = Column(Text)
    # 'local' (eigene Collection), 'external' (fremder Vektorspeicher, nur lesen) oder 'sql' (SQL-Datenbank, nur lesen)
    kind = Column(String(20), nullable=False, default="local", server_default="local")
    # externe Quelle: JSON mit URL, Key, Collection, Vektornamen, Feldzuordnung
    source_config = Column(
        EncryptedText
    )  # enthaelt Zugangsdaten: verschluesselt (app/crypto.py)
    # Inhaltsverzeichnis (Markdown) dieses Knowledge: gehoert zum Eintrag, nicht zu einer Datei im Ordner
    index_md = Column(Text)
    index_updated_at = Column(DateTime)
    index_signature = Column(String(32))
    # Sprache der Stichwortsuche (BM25), mit der der Index entstand; leer = Altbestand = Englisch
    bm25_language = Column(String(20), nullable=True)
    last_reindex_error = Column(Text)
    # Fuer jeden angemeldeten Nutzer lesbar (ohne Freigabe).
    is_public = Column(Boolean, nullable=False, default=False)
    # Retrieval-Profil; NULL = Standardprofil.
    retrieval_profile_id = Column(
        Integer, ForeignKey("retrieval_profiles.id"), nullable=True
    )
    created_at = Column(DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<Knowledge(id={self.id}, name='{self.name}')>"


class Connection(Base):
    """LLM-Verbindung (OpenAI-kompatibel: LiteLLM, vLLM, Ollama, OpenAI, ...)."""

    __tablename__ = "connections"

    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    base_url = Column(String(500), nullable=False)
    api_key = Column(EncryptedText)  # verschluesselt (app/crypto.py)
    enabled = Column(Boolean, nullable=False, default=True)
    # 'llm' (OpenAI-kompatibel), 'tei' (Text Embeddings Inference) oder 'infinity' (Embedding/Rerank)
    kind = Column(String(20), nullable=False, default="llm", server_default="llm")
    created_at = Column(DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<Connection(id={self.id}, name='{self.name}')>"


class ModelConfig(Base):
    """Konfiguration eines Modells einer Connection.

    ``is_clone=False``: Anpassung des Basismodells (Prompt, Parameter, Knowledge),
    hoechstens eine pro (connection_id, base_model). ``is_clone=True``: eigener
    Eintrag mit Namen, der wie ein weiteres Modell im Chat erscheint.
    """

    __tablename__ = "model_configs"

    id = Column(Integer, primary_key=True)
    connection_id = Column(
        Integer,
        ForeignKey("connections.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    base_model = Column(String(255), nullable=False)
    name = Column(String(120))
    is_clone = Column(Boolean, nullable=False, default=False)
    # Verknuepfter Klon: erbt von dieser Konfiguration alles, was er nicht in ``overrides`` ueberschreibt
    parent_id = Column(
        Integer, ForeignKey("model_configs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    overrides = Column(Text)  # JSON-Liste der selbst gesetzten Felder (nur bei parent_id)
    visible = Column(Boolean, nullable=False, default=True)
    system_prompt = Column(Text)
    params = Column(Text)  # JSON-Objekt
    knowledge_ids = Column(Text)  # JSON-Liste oder NULL
    # Nutzer duerfen zusaetzlich eigenes Knowledge waehlen (an: Modell-Knowledge ist die Basis)
    allow_extra_knowledge = Column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    # Websuche (SearXNG) als Werkzeug; standardmaessig aus
    web_search = Column(Boolean, nullable=False, default=False)
    # Das Modell versteht Bilder: Bild-Anhaenge gehen zusaetzlich zum gelesenen Text direkt an das Modell
    vision = Column(Boolean, nullable=False, default=False, server_default=false())
    # Fuer jeden angemeldeten Nutzer nutzbar (ohne Freigabe).
    is_public = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<ModelConfig(id={self.id}, base_model='{self.base_model}')>"


class Group(Base):
    """Benutzergruppe fuer Freigaben."""

    __tablename__ = "groups"

    id = Column(Integer, primary_key=True)
    name = Column(String(80), nullable=False, unique=True)
    description = Column(Text)
    # Obergruppe (Baum): Mitglieder dieser Gruppe gehoeren auch zu allen Obergruppen
    parent_id = Column(
        Integer, ForeignKey("groups.id", ondelete="SET NULL"), nullable=True, index=True
    )

    def __repr__(self):
        return f"<Group(id={self.id}, name='{self.name}')>"


class Role(Base):
    """Rolle: benannte Menge von Rechten (``permissions.CATALOG``). Eingebaut: user, editor, admin."""

    __tablename__ = "roles"

    id = Column(Integer, primary_key=True)
    name = Column(String(60), nullable=False, unique=True)
    description = Column(Text)
    builtin = Column(Boolean, nullable=False, default=False, server_default=false())


class RolePermission(Base):
    __tablename__ = "role_permissions"

    role_id = Column(
        Integer, ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True
    )
    permission = Column(String(60), primary_key=True)


class GroupRole(Base):
    """Rolle einer Gruppe: alle Mitglieder (und die der Untergruppen) bekommen ihre Rechte."""

    __tablename__ = "group_roles"

    group_id = Column(
        Integer, ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True
    )
    role_id = Column(
        Integer, ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True
    )


class GroupMember(Base):
    __tablename__ = "group_members"

    group_id = Column(
        Integer, ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True
    )
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    # vom Login gesetzte Mitgliedschaft (nur diese raeumt der Gruppenabgleich wieder ab)
    external = Column(Boolean, nullable=False, default=False, server_default=false())


class ResourceGrant(Base):
    """Freigabe einer Ressource (knowledge | model) an einen Nutzer oder eine Gruppe."""

    __tablename__ = "resource_grants"
    __table_args__ = (
        UniqueConstraint(
            "resource_type",
            "resource_id",
            "principal_type",
            "principal_id",
            name="uq_resource_grant",
        ),
    )

    id = Column(Integer, primary_key=True)
    resource_type = Column(String(20), nullable=False, index=True)
    # Knowledge: UUID (knowledge.uuid), Modell: model_configs.id als Text
    resource_id = Column(String(36), nullable=False, index=True)
    principal_type = Column(String(10), nullable=False)  # user | group
    principal_id = Column(Integer, nullable=False)
    access = Column(String(10), nullable=False, default="read")  # read | write


class RetrievalProfile(Base):
    """Benannte Abruf-Konfiguration (Suche, Reranking, Query-Enhancement, Kontext)."""

    __tablename__ = "retrieval_profiles"

    id = Column(Integer, primary_key=True)
    name = Column(String(80), nullable=False, unique=True)
    description = Column(Text)
    config = Column(Text, nullable=False)  # JSON (siehe app/rag/profiles.py)
    is_default = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<RetrievalProfile(id={self.id}, name='{self.name}')>"


class ChatAttachment(Base):
    """Im Chat hochgeladene Datei (gebunden an die Chat-Session)."""

    __tablename__ = "chat_attachments"

    id = Column(String(36), primary_key=True)
    session_id = Column(String(36), nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    status = Column(String(20), nullable=False, default="processing")
    error = Column(Text)
    # Eigentuemer und gespeichertes Markdown (Anzeige/Loeschen unter "Meine Uploads")
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    markdown_path = Column(String(500), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<ChatAttachment(id='{self.id}', filename='{self.filename}')>"


class UserDocument(Base):
    """Dokument-Tracking (eine Datei → mehrere Qdrant Chunks)"""

    __tablename__ = "user_documents"

    id = Column(Integer, primary_key=True)
    document_id = Column(
        String(100), nullable=False, index=True
    )  # Qdrant file_group_id
    filename = Column(String(255), nullable=False)
    uploaded_at = Column(DateTime, default=datetime.utcnow)
    knowledge_id = Column(
        Integer, ForeignKey("knowledge.id"), nullable=True, index=True
    )
    # Gespeichertes Markdown des Dokuments (Basis fuer Neu-Indexieren und Ansicht).
    markdown_path = Column(String(500), nullable=True)
    parser_version = Column(Integer, nullable=True)
    # Wer die Datei hochgeladen hat (NULL = Altbestand/Skript)
    uploaded_by = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    # Herkunft bei Webseiten (DeepResearch) als JSON: url, title, fetched_at, content_hash ...; sie geht
    # in jeden Chunk und bleibt beim Neu-Indexieren erhalten (NULL = normaler Upload)
    source_meta = Column(Text, nullable=True)

    def __repr__(self):
        return f"<UserDocument(id={self.id}, filename='{self.filename}')>"


class DocumentPage(Base):
    """Seitenbild eines eingelesenen Dokuments (Vorschau).

    ``data`` ist mit dem Schluessel des Knowledge verschluesselt (``keys.seal``, siehe
    ``app/ingest/page_images.py``); das Original wird nach dem Einlesen verworfen.
    """

    __tablename__ = "document_pages"
    __table_args__ = (UniqueConstraint("document_id", "page_no", name="uq_document_pages"),)

    id = Column(Integer, primary_key=True)
    knowledge_id = Column(
        Integer, ForeignKey("knowledge.id"), nullable=False, index=True
    )
    document_id = Column(String(100), nullable=False, index=True)  # file_group_id
    page_no = Column(Integer, nullable=False)
    mime = Column(String(40), nullable=False)
    width = Column(Integer, nullable=False)
    height = Column(Integer, nullable=False)
    data = Column(LargeBinary, nullable=False)


class Setting(Base):
    """Key-Value Settings mit Metadaten"""

    __tablename__ = "settings"

    key = Column(String(100), primary_key=True)
    value = Column(Text)
    default_value = Column(Text)
    category = Column(
        String(50), index=True
    )  # 'llm', 'embedding', 'retriever', 'storage', 'qdrant', 'auth'
    is_sensitive = Column(Boolean, default=False)  # Für API_KEY Maskierung
    description = Column(Text)

    def __repr__(self):
        return f"<Setting(key='{self.key}', category='{self.category}')>"

    def get_display_value(self):
        """Maskierte Anzeige für sensitive Werte"""
        if self.is_sensitive and self.value:
            return "*" * min(len(self.value), 20)
        return self.value


class SqlValue(Base):
    """Wertverzeichnis einer SQL-Quelle: ein verschiedener Wert einer Textspalte mit Haeufigkeit (keine Zeilen)."""

    __tablename__ = "sql_values"

    id = Column(Integer, primary_key=True)
    knowledge_id = Column(
        Integer,
        ForeignKey("knowledge.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    table_name = Column(String(255), nullable=False)
    column_name = Column(String(255), nullable=False)
    value = Column(Text, nullable=False)
    count = Column(Integer, nullable=False, default=1)


class SqlValueIndex(Base):
    """Stand des Wertverzeichnisses einer SQL-Quelle (idle | building | ready | error)."""

    __tablename__ = "sql_value_index"

    knowledge_id = Column(
        Integer, ForeignKey("knowledge.id", ondelete="CASCADE"), primary_key=True
    )
    status = Column(String(20), nullable=False, default="idle")
    built_at = Column(DateTime)
    value_count = Column(Integer, nullable=False, default=0)
    column_count = Column(Integer, nullable=False, default=0)
    error = Column(Text)


class UserSummaryFile(Base):
    """Summary Markdown-Datei-Tracking"""

    __tablename__ = "user_summary_files"

    id = Column(Integer, primary_key=True)
    filename = Column(String(255), nullable=False)
    # Eigentuemer der Analyse (jeder Nutzer hat einen eigenen Ordner, siehe app/summaries.py)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<UserSummaryFile(id={self.id}, filename='{self.filename}')>"


class Prompt(Base):
    """Gespeicherter Prompt (Textvorlage fuer den Chat, Platzhalter ``{{name}}``). Gehoert einem Nutzer."""

    __tablename__ = "prompts"
    __table_args__ = (UniqueConstraint("owner_id", "name", name="uq_prompt_owner_name"),)

    id = Column(Integer, primary_key=True)
    owner_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Kurzbefehl im Chat ("/name")
    name = Column(String(60), nullable=False)
    description = Column(String(300), nullable=False, default="")
    body = Column(Text, nullable=False)
    is_public = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Skill(Base):
    """Skill: Arbeitsanleitung (Markdown) mit optionalen Dateien und Skripten. Gehoert einem Nutzer."""

    __tablename__ = "skills"
    __table_args__ = (UniqueConstraint("owner_id", "name", name="uq_skill_owner_name"),)

    id = Column(Integer, primary_key=True)
    owner_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name = Column(String(60), nullable=False)
    description = Column(String(300), nullable=False, default="")
    instructions = Column(Text, nullable=False)
    is_public = Column(Boolean, nullable=False, default=False)
    # steigt bei jeder Aenderung der Anweisungen oder Dateien (Nachweis, welche Fassung lief)
    version = Column(Integer, nullable=False, default=1)
    # Chat, in dem das Modell den Skill angelegt hat (ein Chat legt hoechstens einen an)
    source_session = Column(String(36), nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class SkillFile(Base):
    """Datei eines Skills (Text): ``doc`` zum Nachlesen, ``script`` (.py) zum Ausfuehren im Worker."""

    __tablename__ = "skill_files"
    __table_args__ = (UniqueConstraint("skill_id", "path", name="uq_skill_file_path"),)

    id = Column(Integer, primary_key=True)
    skill_id = Column(
        Integer, ForeignKey("skills.id", ondelete="CASCADE"), nullable=False, index=True
    )
    path = Column(String(200), nullable=False)
    kind = Column(String(10), nullable=False, default="doc")
    content = Column(Text, nullable=False, default="")
    size = Column(Integer, nullable=False, default=0)


class McpServer(Base):
    """MCP-Server eines Nutzers (Streamable HTTP oder Prozess im Netz-Worker). Wird wie ein Skill freigegeben."""

    __tablename__ = "mcp_servers"
    __table_args__ = (UniqueConstraint("owner_id", "name", name="uq_mcp_owner_name"),)

    id = Column(Integer, primary_key=True)
    owner_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name = Column(String(40), nullable=False)
    description = Column(String(300), nullable=False, default="")
    url = Column(String(500), nullable=False, default="")  # leer bei transport=stdio
    # http: Adresse eines laufenden Servers; stdio: npx/uvx-Prozess im Netz-Worker (command, args, token_env)
    transport = Column(String(10), nullable=False, default="http")
    command = Column(String(10), nullable=False, default="")
    args = Column(Text, nullable=False, default="[]")  # JSON-Liste
    token_env = Column(String(100), nullable=False, default="")  # Name der Umgebungsvariablen fuer das Token
    # shared: ein Token des Besitzers fuer alle; per_user: jeder hinterlegt sein eigenes
    auth_mode = Column(String(10), nullable=False, default="per_user")
    # bearer: Token; basic: "benutzer:passwort" (HTTP Basic), in denselben Spalten wie das Token
    auth_scheme = Column(String(10), nullable=False, default="bearer")
    owner_token = Column(EncryptedText)
    disabled_tools = Column(Text, nullable=False, default="[]")  # JSON-Liste abgeschalteter Werkzeuge
    is_public = Column(Boolean, nullable=False, default=False)
    last_error = Column(String(300))
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class McpCredential(Base):
    """Eigenes Token eines Nutzers fuer einen MCP-Server (Modus per_user)."""

    __tablename__ = "mcp_credentials"
    __table_args__ = (UniqueConstraint("server_id", "user_id", name="uq_mcp_cred"),)

    id = Column(Integer, primary_key=True)
    server_id = Column(
        Integer, ForeignKey("mcp_servers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token = Column(EncryptedText, nullable=False)


class AuditLog(Base):
    """Revisionssicheres Protokoll sicherheitsrelevanter Ereignisse (Anmeldung, Verwaltung, Freigaben)."""

    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    # Wer hat gehandelt: NULL bei Anmeldung mit unbekanntem/loegschtem Konto (dann actor_name)
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    actor_name = Column(String(80))
    ip = Column(String(64))
    action = Column(String(64), nullable=False, index=True)
    object_type = Column(String(64), index=True)
    object_id = Column(String(100))
    detail = Column(Text)  # JSON, z. B. geaenderte Felder oder Anmeldeursache

    def __repr__(self):
        return f"<AuditLog(id={self.id}, action='{self.action}')>"


class DataKey(Base):
    """Datenschluessel eines Nutzers oder Knowledge-Bereichs (Envelope-Encryption, app/core/keys.py).

    ``wrapped_key`` ist mit dem Master-Schluessel (``ENCRYPTION_KEY``) verschluesselt. Wird die
    Zeile geloescht, sind alle damit verschluesselten Inhalte unlesbar, auch in Backups.
    """

    __tablename__ = "data_keys"
    __table_args__ = (UniqueConstraint("owner_kind", "owner_uuid", "version"),)

    id = Column(Integer, primary_key=True)
    owner_kind = Column(String(20), nullable=False)  # 'user' oder 'knowledge'
    owner_uuid = Column(String(36), nullable=False, index=True)
    version = Column(Integer, nullable=False, default=1)
    wrapped_key = Column(EncryptedText, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class EncryptionKeyState(Base):
    """Fingerprint (SHA-256) des aktuellen Master-Schluessels, erkennt eine Rotation beim Start."""

    __tablename__ = "encryption_key_state"

    id = Column(Integer, primary_key=True)
    key_fingerprint = Column(String(64), nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
