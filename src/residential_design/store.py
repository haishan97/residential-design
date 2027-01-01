from __future__ import annotations

import contextlib
import logging
import queue
import random
import sqlite3
import json
import hashlib
import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

from .models import (
    CadIngestion,
    DraftResponse,
    DrawingExportArtifact,
    MessageTask,
    MemoryCategory,
    ProcessEvent,
    ProjectMemory,
    ProjectMessage,
    ProjectDrawingFile,
    ProjectSummary,
    ProjectVersionSummary,
)


logger = logging.getLogger(__name__)


class StoreError(RuntimeError):
    pass


class ProjectNotFoundError(StoreError):
    pass


class VersionConflictError(StoreError):
    def __init__(self, *, expected: int, actual: int):
        self.expected = expected
        self.actual = actual
        super().__init__(
            f"Spec version conflict: expected latest {expected}, actual latest {actual}"
        )


class RetryPolicy:
    """Bounded retry policy for SQLite optimistic-lock conflicts.

    ``expected_latest_version`` mismatch (a concurrent writer appended a new
    spec version) and transient write locks surface as retriable errors. The
    caller-supplied action receives the current latest version and must either
    succeed or raise :class:`VersionConflictError` / :class:`RetryableStoreError`.
    """

    def __init__(self, *, attempts: int = 3, base_delay_seconds: float = 0.05):
        if attempts < 1:
            raise ValueError("attempts must be >= 1")
        self.attempts = attempts
        self.base_delay_seconds = base_delay_seconds

    def execute(self, action) -> object:
        last_error: Exception | None = None
        for attempt in range(self.attempts):
            try:
                return action(self.current_version_hint())
            except (VersionConflictError, RetryableStoreError) as exc:
                last_error = exc
                if attempt + 1 >= self.attempts:
                    break
                delay = self.base_delay_seconds * (2**attempt)
                delay += random.uniform(0, delay / 2)
                logger.warning(
                    "SQLite 乐观锁冲突，第 %d/%d 次重试（%.0fms 后）：%s",
                    attempt + 1, self.attempts, delay * 1000, exc,
                )
                time.sleep(delay)
        assert last_error is not None
        raise last_error

    @staticmethod
    def current_version_hint() -> int | None:
        return None


class RetryableStoreError(StoreError):
    """A transient storage failure that callers may retry."""


class SpecStore:
    # Shared default retry policy so every endpoint handles optimistic-lock
    # conflicts the same way (see RetryPolicy.execute).
    DEFAULT_RETRY_POLICY = RetryPolicy()

    def __init__(self, database_path: Path, *, pool_size: int = 4):
        self.database_path = database_path.resolve()
        # Reuse a small pool of connections instead of opening a fresh SQLite
        # handle for every request; this measurably reduces per-call overhead
        # under concurrent load. check_same_thread=False is safe because the
        # pool itself serialises access via the bounded queue below.
        self._pool: queue.Queue[sqlite3.Connection] = queue.Queue(maxsize=pool_size)
        self._pool_size = pool_size
        self._pool_lock = threading.Lock()
        self._created_connections = 0

    def _create_connection(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            self.database_path, timeout=10, check_same_thread=False
        )
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    def _acquire(self) -> sqlite3.Connection:
        try:
            return self._pool.get_nowait()
        except queue.Empty:
            with self._pool_lock:
                if self._created_connections < self._pool_size:
                    self._created_connections += 1
                    return self._create_connection()
            # Pool exhausted: block until another session releases one.
            return self._pool.get(timeout=30)

    def _release(self, connection: sqlite3.Connection, *, broken: bool) -> None:
        if broken:
            with self._pool_lock:
                self._created_connections -= 1
            connection.close()
            return
        try:
            connection.rollback()  # drop any implicit transaction state
            self._pool.put_nowait(connection)
        except queue.Full:  # pragma: no cover - defensive
            with self._pool_lock:
                self._created_connections -= 1
            connection.close()

    def close_pool(self) -> None:
        """Close all pooled connections (used at application shutdown/tests)."""
        while True:
            try:
                self._pool.get_nowait().close()
            except queue.Empty:
                break

    def initialize(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with self._session() as connection:
            journal_mode = str(connection.execute("PRAGMA journal_mode = WAL").fetchone()[0])
            if journal_mode.lower() != "wal":
                logger.warning("SQLite WAL 模式未启用（当前 journal_mode=%s）", journal_mode)
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS project_versions (
                    project_id TEXT NOT NULL,
                    spec_version INTEGER NOT NULL,
                    parent_version INTEGER,
                    created_at TEXT NOT NULL,
                    change_reason TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    open_question_count INTEGER NOT NULL,
                    payload_json TEXT NOT NULL,
                    PRIMARY KEY (project_id, spec_version)
                )
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_project_versions_latest
                ON project_versions (project_id, spec_version DESC)
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS projects (
                    project_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    latest_spec_version INTEGER NOT NULL,
                    outcome TEXT NOT NULL,
                    open_question_count INTEGER NOT NULL,
                    status TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                INSERT OR IGNORE INTO projects
                    (project_id, name, created_at, updated_at, latest_spec_version,
                     outcome, open_question_count, status)
                SELECT project_id, '住宅设计项目', created_at, created_at, spec_version,
                       outcome, open_question_count,
                       CASE WHEN outcome = 'pass' AND open_question_count = 0
                            THEN 'ready' ELSE 'clarifying' END
                FROM project_versions pv
                WHERE spec_version = (SELECT MAX(pv2.spec_version) FROM project_versions pv2
                                      WHERE pv2.project_id = pv.project_id)
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS project_messages (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
                    sequence INTEGER NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    spec_version INTEGER,
                    UNIQUE(project_id, sequence)
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS project_memories (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
                    category TEXT NOT NULL,
                    semantic_key TEXT NOT NULL,
                    label TEXT NOT NULL,
                    value_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    source_spec_version INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(project_id, semantic_key, source_spec_version)
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_project_messages_project ON project_messages(project_id, sequence)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_project_memories_project ON project_memories(project_id, status, updated_at DESC)"
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS project_message_tasks (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
                    base_spec_version INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    provider_source TEXT,
                    model TEXT,
                    result_spec_version INTEGER,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS project_process_events (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
                    task_id TEXT NOT NULL REFERENCES project_message_tasks(id) ON DELETE CASCADE,
                    sequence INTEGER NOT NULL,
                    stage TEXT NOT NULL,
                    status TEXT NOT NULL,
                    title TEXT NOT NULL,
                    detail TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(project_id, task_id, sequence)
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_message_tasks_project ON project_message_tasks(project_id, created_at DESC)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_process_events_task ON project_process_events(project_id, task_id, sequence)"
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS project_drawing_files (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
                    original_name TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    discipline TEXT NOT NULL,
                    media_type TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    sha256 TEXT NOT NULL,
                    storage_path TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(project_id, sha256)
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS project_drawing_exports (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
                    spec_version INTEGER NOT NULL,
                    format TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    sheet TEXT NOT NULL,
                    scale TEXT NOT NULL,
                    storage_path TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS project_cad_ingestions (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    file_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    dxf_path TEXT NOT NULL,
                    ir_path TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(project_id, file_id),
                    FOREIGN KEY(project_id) REFERENCES projects(project_id),
                    FOREIGN KEY(file_id) REFERENCES project_drawing_files(id)
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_drawing_files_project ON project_drawing_files(project_id, created_at DESC)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_drawing_exports_project ON project_drawing_exports(project_id, created_at DESC)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_cad_ingestions_project ON project_cad_ingestions(project_id, updated_at DESC)"
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS project_furniture_overlays (
                    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
                    asset_id TEXT NOT NULL,
                    position_x_mm INTEGER,
                    position_y_mm INTEGER,
                    rotation_deg INTEGER,
                    finish_material_id TEXT,
                    wall_color_hex TEXT,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (project_id, asset_id)
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS project_design_variants (
                    id TEXT NOT NULL,
                    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
                    spec_version INTEGER NOT NULL,
                    style_id TEXT NOT NULL,
                    label TEXT NOT NULL,
                    score REAL NOT NULL,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (project_id, id)
                )
                """
            )
            legacy_pk = connection.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'project_design_variants'"
            ).fetchone()
            if legacy_pk and "PRIMARY KEY (project_id, id)" not in str(legacy_pk[0]):
                # Pre-migration table had a global primary key on id alone; the
                # rows are regenerable, so rebuilding the table is safe.
                connection.execute("DROP TABLE project_design_variants")
                connection.execute(
                    """
                    CREATE TABLE project_design_variants (
                        id TEXT NOT NULL,
                        project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
                        spec_version INTEGER NOT NULL,
                        style_id TEXT NOT NULL,
                        label TEXT NOT NULL,
                        score REAL NOT NULL,
                        payload TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        PRIMARY KEY (project_id, id)
                    )
                    """
                )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS project_custom_furniture (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    width_mm INTEGER NOT NULL,
                    depth_mm INTEGER NOT NULL,
                    height_mm INTEGER NOT NULL,
                    position_x_mm INTEGER NOT NULL,
                    position_y_mm INTEGER NOT NULL,
                    rotation_deg INTEGER NOT NULL DEFAULT 0,
                    params_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            # Agent runtime memory: one row per turn (audit trail) and one
            # digest row per project (cold tier).  Both are plain JSON so the
            # store stays free of agent-layer types.
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS project_agent_turns (
                    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
                    turn INTEGER NOT NULL,
                    task_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (project_id, turn)
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS project_agent_digest (
                    project_id TEXT PRIMARY KEY REFERENCES projects(project_id) ON DELETE CASCADE,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )

    # ------------------------------------------------------------ agent memory

    def append_agent_turn(self, project_id: str, turn: int, task_id: str, payload_json: str) -> None:
        self._ensure_project(project_id)
        with self._session() as connection:
            connection.execute(
                """INSERT INTO project_agent_turns (project_id, turn, task_id, payload_json, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (project_id, turn, task_id, payload_json, datetime.now(UTC).isoformat()),
            )

    def list_agent_turns(self, project_id: str, *, limit: int) -> list[str]:
        """Return the ``limit`` most recent turn payloads, oldest first."""
        self._ensure_project(project_id)
        with self._session() as connection:
            rows = connection.execute(
                """SELECT payload_json FROM project_agent_turns WHERE project_id = ?
                   ORDER BY turn DESC LIMIT ?""",
                (project_id, limit),
            ).fetchall()
        return [row[0] for row in reversed(rows)]

    def get_agent_digest(self, project_id: str) -> str | None:
        self._ensure_project(project_id)
        with self._session() as connection:
            row = connection.execute(
                "SELECT payload_json FROM project_agent_digest WHERE project_id = ?",
                (project_id,),
            ).fetchone()
        return row[0] if row else None

    def save_agent_digest(self, project_id: str, payload_json: str) -> None:
        self._ensure_project(project_id)
        with self._session() as connection:
            connection.execute(
                """INSERT INTO project_agent_digest (project_id, payload_json, updated_at)
                   VALUES (?, ?, ?)
                   ON CONFLICT(project_id) DO UPDATE SET payload_json = excluded.payload_json,
                     updated_at = excluded.updated_at""",
                (project_id, payload_json, datetime.now(UTC).isoformat()),
            )

    def save_initial(self, response: DraftResponse) -> DraftResponse:
        spec = response.spec
        if spec.spec_version != 1 or spec.parent_version is not None:
            raise StoreError("Initial project version must be version 1 with no parent")
        with self._session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            exists = connection.execute(
                "SELECT 1 FROM project_versions WHERE project_id = ? LIMIT 1",
                (spec.project_id,),
            ).fetchone()
            if exists:
                raise StoreError(f"Project already exists: {spec.project_id}")
            self._insert(connection, response)
            self._upsert_project(connection, response)
            self._sync_memories(connection, response)
        return response

    def append(
        self, response: DraftResponse, *, expected_latest_version: int
    ) -> DraftResponse:
        spec = response.spec
        with self._session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            latest = connection.execute(
                "SELECT MAX(spec_version) FROM project_versions WHERE project_id = ?",
                (spec.project_id,),
            ).fetchone()[0]
            if latest is None:
                raise ProjectNotFoundError(spec.project_id)
            if latest != expected_latest_version:
                raise VersionConflictError(expected=expected_latest_version, actual=latest)
            if spec.spec_version != latest + 1 or spec.parent_version != latest:
                raise StoreError(
                    "Appended version must increment latest version and reference it as parent"
                )
            self._insert(connection, response)
            self._upsert_project(connection, response)
            self._sync_memories(connection, response)
        return response

    def list_projects(self, *, limit: int | None = None, offset: int = 0) -> list[ProjectSummary]:
        with self._session() as connection:
            rows = connection.execute(
                """SELECT project_id, name, created_at, updated_at, latest_spec_version,
                          outcome, open_question_count, status
                   FROM projects ORDER BY updated_at DESC LIMIT ? OFFSET ?""",
                (self._limit_or_all(limit), offset),
            ).fetchall()
        return [ProjectSummary(
            project_id=row[0], name=row[1], created_at=row[2], updated_at=row[3],
            latest_spec_version=row[4], outcome=row[5], open_question_count=row[6], status=row[7]
        ) for row in rows]

    def rename_project(self, project_id: str, name: str) -> None:
        self._ensure_project(project_id)
        cleaned = name.strip()[:120]
        if not cleaned:
            raise ValueError("项目名称不能为空")
        with self._session() as connection:
            connection.execute(
                "UPDATE projects SET name = ?, updated_at = ? WHERE project_id = ?",
                (cleaned, datetime.now(UTC).isoformat(), project_id),
            )

    def delete_project(self, project_id: str) -> bool:
        self._ensure_project(project_id)
        paths: list[Path] = []
        with self._session() as connection:
            for table, column in (
                ("project_drawing_files", "storage_path"),
                ("project_drawing_exports", "storage_path"),
                ("project_cad_ingestions", "dxf_path"),
                ("project_cad_ingestions", "ir_path"),
            ):
                try:
                    rows = connection.execute(
                        f"SELECT {column} FROM {table} WHERE project_id = ?",
                        (project_id,),
                    ).fetchall()
                except sqlite3.OperationalError:
                    rows = []
                paths.extend(Path(row[0]) for row in rows if row[0])
            for table in (
                "project_process_events",
                "project_message_tasks",
                "project_messages",
                "project_memories",
                "project_versions",
                "project_cad_ingestions",
                "project_drawing_files",
                "project_drawing_exports",
                "project_design_variants",
                "project_custom_furniture",
                "project_furniture_overlays",
            ):
                connection.execute(
                    f"DELETE FROM {table} WHERE project_id = ?", (project_id,)
                )
            connection.execute(
                "DELETE FROM projects WHERE project_id = ?", (project_id,)
            )
        for path in paths:
            with contextlib.suppress(OSError):
                path.unlink(missing_ok=True)
        return True

    def list_messages(
        self, project_id: str, *, limit: int | None = None, offset: int = 0
    ) -> list[ProjectMessage]:
        self._ensure_project(project_id)
        with self._session() as connection:
            rows = connection.execute(
                """SELECT id, project_id, sequence, role, content, created_at, spec_version
                   FROM project_messages WHERE project_id = ? ORDER BY sequence ASC LIMIT ? OFFSET ?""",
                (project_id, self._limit_or_all(limit), offset),
            ).fetchall()
        return [ProjectMessage(id=r[0], project_id=r[1], sequence=r[2], role=r[3], content=r[4], created_at=r[5], spec_version=r[6]) for r in rows]

    def add_message(self, message: ProjectMessage) -> ProjectMessage:
        self._ensure_project(message.project_id)
        with self._session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                sequence = connection.execute(
                    "SELECT COALESCE(MAX(sequence), 0) + 1 FROM project_messages WHERE project_id = ?",
                    (message.project_id,),
                ).fetchone()[0]
                message = message.model_copy(update={"sequence": sequence})
                connection.execute(
                    "INSERT INTO project_messages (id, project_id, sequence, role, content, created_at, spec_version) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (message.id, message.project_id, message.sequence, message.role.value, message.content, message.created_at.isoformat(), message.spec_version),
                )
            except sqlite3.IntegrityError as exc:
                raise StoreError(
                    "并发写入导致消息序号冲突，请稍后重试"
                ) from exc
        return message

    def create_message_task(self, task: MessageTask) -> MessageTask:
        self._ensure_project(task.project_id)
        with self._session() as connection:
            connection.execute(
                """INSERT INTO project_message_tasks
                   (id, project_id, base_spec_version, status, provider_source, model,
                    result_spec_version, error, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    task.id,
                    task.project_id,
                    task.base_spec_version,
                    task.status,
                    task.provider_source,
                    task.model,
                    task.result_spec_version,
                    task.error,
                    task.created_at.isoformat(),
                    task.updated_at.isoformat(),
                ),
            )
        return task

    def get_message_task(self, project_id: str, task_id: str) -> MessageTask:
        self._ensure_project(project_id)
        with self._session() as connection:
            row = connection.execute(
                """SELECT id, project_id, base_spec_version, status, provider_source,
                          model, result_spec_version, error, created_at, updated_at
                   FROM project_message_tasks WHERE project_id = ? AND id = ?""",
                (project_id, task_id),
            ).fetchone()
        if row is None:
            raise ProjectNotFoundError(f"Message task {task_id} in project {project_id}")
        return self._message_task_from_row(row)

    def get_latest_message_task(self, project_id: str) -> MessageTask | None:
        self._ensure_project(project_id)
        with self._session() as connection:
            row = connection.execute(
                """SELECT id, project_id, base_spec_version, status, provider_source,
                          model, result_spec_version, error, created_at, updated_at
                   FROM project_message_tasks WHERE project_id = ?
                   ORDER BY created_at DESC LIMIT 1""",
                (project_id,),
            ).fetchone()
        return self._message_task_from_row(row) if row else None

    def update_message_task(self, task: MessageTask) -> MessageTask:
        self.get_message_task(task.project_id, task.id)
        task = task.model_copy(update={"updated_at": datetime.now(UTC)})
        with self._session() as connection:
            connection.execute(
                """UPDATE project_message_tasks SET status = ?, provider_source = ?,
                          model = ?, result_spec_version = ?, error = ?, updated_at = ?
                   WHERE project_id = ? AND id = ?""",
                (
                    task.status,
                    task.provider_source,
                    task.model,
                    task.result_spec_version,
                    task.error,
                    task.updated_at.isoformat(),
                    task.project_id,
                    task.id,
                ),
            )
        return task

    def add_process_event(self, event: ProcessEvent) -> ProcessEvent:
        self.get_message_task(event.project_id, event.task_id)
        now = datetime.now(UTC)
        with self._session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            sequence = connection.execute(
                """SELECT COALESCE(MAX(sequence), 0) + 1
                   FROM project_process_events WHERE project_id = ? AND task_id = ?""",
                (event.project_id, event.task_id),
            ).fetchone()[0]
            event = event.model_copy(
                update={"sequence": sequence, "created_at": now, "updated_at": now}
            )
            connection.execute(
                """INSERT INTO project_process_events
                   (id, project_id, task_id, sequence, stage, status, title, detail,
                    metadata_json, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    event.id,
                    event.project_id,
                    event.task_id,
                    event.sequence,
                    event.stage.value,
                    event.status,
                    event.title,
                    event.detail,
                    json.dumps(event.metadata, ensure_ascii=False),
                    event.created_at.isoformat(),
                    event.updated_at.isoformat(),
                ),
            )
        return event

    def update_process_event(
        self,
        event: ProcessEvent,
        *,
        status: str,
        detail: str | None = None,
        metadata: dict[str, object] | None = None,
    ) -> ProcessEvent:
        self.get_message_task(event.project_id, event.task_id)
        updated = event.model_copy(
            update={
                "status": status,
                "detail": detail or event.detail,
                "metadata": metadata if metadata is not None else event.metadata,
                "updated_at": datetime.now(UTC),
            }
        )
        with self._session() as connection:
            cursor = connection.execute(
                """UPDATE project_process_events SET status = ?, detail = ?,
                          metadata_json = ?, updated_at = ?
                   WHERE id = ? AND project_id = ? AND task_id = ?""",
                (
                    updated.status,
                    updated.detail,
                    json.dumps(updated.metadata, ensure_ascii=False),
                    updated.updated_at.isoformat(),
                    updated.id,
                    updated.project_id,
                    updated.task_id,
                ),
            )
        if cursor.rowcount != 1:
            raise ProjectNotFoundError(f"Process event {event.id}")
        return updated

    def list_process_events(self, project_id: str, task_id: str) -> list[ProcessEvent]:
        self.get_message_task(project_id, task_id)
        with self._session() as connection:
            rows = connection.execute(
                """SELECT id, project_id, task_id, sequence, stage, status, title,
                          detail, metadata_json, created_at, updated_at
                   FROM project_process_events
                   WHERE project_id = ? AND task_id = ? ORDER BY sequence ASC""",
                (project_id, task_id),
            ).fetchall()
        return [
            ProcessEvent(
                id=row[0], project_id=row[1], task_id=row[2], sequence=row[3],
                stage=row[4], status=row[5], title=row[6], detail=row[7],
                metadata=json.loads(row[8]), created_at=row[9], updated_at=row[10],
            )
            for row in rows
        ]

    def add_drawing_file(
        self, record: ProjectDrawingFile, storage_path: Path
    ) -> ProjectDrawingFile:
        self._ensure_project(record.project_id)
        with self._session() as connection:
            try:
                connection.execute(
                    """INSERT INTO project_drawing_files
                       (id, project_id, original_name, kind, discipline, media_type,
                        size_bytes, sha256, storage_path, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        record.id, record.project_id, record.original_name, record.kind,
                        record.discipline, record.media_type, record.size_bytes,
                        record.sha256, str(storage_path.resolve()),
                        record.created_at.isoformat(),
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise StoreError("This drawing file already exists in the project") from exc
        return record

    def list_drawing_files(
        self, project_id: str, *, limit: int | None = None, offset: int = 0
    ) -> list[ProjectDrawingFile]:
        self._ensure_project(project_id)
        with self._session() as connection:
            rows = connection.execute(
                """SELECT id, project_id, original_name, kind, discipline, media_type,
                          size_bytes, sha256, created_at
                   FROM project_drawing_files WHERE project_id = ?
                   ORDER BY created_at DESC LIMIT ? OFFSET ?""",
                (project_id, self._limit_or_all(limit), offset),
            ).fetchall()
        return [self._drawing_file_from_row(row) for row in rows]

    def get_drawing_file(
        self, project_id: str, file_id: str
    ) -> tuple[ProjectDrawingFile, Path]:
        self._ensure_project(project_id)
        with self._session() as connection:
            row = connection.execute(
                """SELECT id, project_id, original_name, kind, discipline, media_type,
                          size_bytes, sha256, created_at, storage_path
                   FROM project_drawing_files WHERE project_id = ? AND id = ?""",
                (project_id, file_id),
            ).fetchone()
        if row is None:
            raise ProjectNotFoundError(f"Drawing file {file_id} in project {project_id}")
        return self._drawing_file_from_row(row[:9]), Path(row[9])

    def upsert_cad_ingestion(
        self,
        record: CadIngestion,
        dxf_path: Path,
        ir_path: Path,
    ) -> CadIngestion:
        self._ensure_project(record.project_id)
        self.get_drawing_file(record.project_id, record.file_id)
        with self._session() as connection:
            connection.execute(
                """INSERT INTO project_cad_ingestions
                   (id, project_id, file_id, status, payload_json, dxf_path, ir_path,
                    created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(project_id, file_id) DO UPDATE SET
                       id = excluded.id,
                       status = excluded.status,
                       payload_json = excluded.payload_json,
                       dxf_path = excluded.dxf_path,
                       ir_path = excluded.ir_path,
                       updated_at = excluded.updated_at""",
                (
                    record.id,
                    record.project_id,
                    record.file_id,
                    record.status,
                    record.model_dump_json(),
                    str(dxf_path.resolve()),
                    str(ir_path.resolve()),
                    record.created_at.isoformat(),
                    record.updated_at.isoformat(),
                ),
            )
        return record

    def update_cad_ingestion(self, record: CadIngestion) -> CadIngestion:
        with self._session() as connection:
            cursor = connection.execute(
                """UPDATE project_cad_ingestions
                   SET status = ?, payload_json = ?, updated_at = ?
                   WHERE id = ? AND project_id = ? AND file_id = ?""",
                (
                    record.status,
                    record.model_dump_json(),
                    record.updated_at.isoformat(),
                    record.id,
                    record.project_id,
                    record.file_id,
                ),
            )
        if cursor.rowcount != 1:
            raise ProjectNotFoundError(
                f"CAD ingestion {record.id} in project {record.project_id}"
            )
        return record

    def list_cad_ingestions(
        self, project_id: str, *, limit: int | None = None, offset: int = 0
    ) -> list[CadIngestion]:
        self._ensure_project(project_id)
        with self._session() as connection:
            rows = connection.execute(
                """SELECT payload_json FROM project_cad_ingestions
                   WHERE project_id = ? ORDER BY updated_at DESC LIMIT ? OFFSET ?""",
                (project_id, self._limit_or_all(limit), offset),
            ).fetchall()
        return [CadIngestion.model_validate_json(row[0]) for row in rows]

    def get_cad_ingestion(
        self, project_id: str, ingestion_id: str
    ) -> tuple[CadIngestion, Path, Path]:
        self._ensure_project(project_id)
        with self._session() as connection:
            row = connection.execute(
                """SELECT payload_json, dxf_path, ir_path
                   FROM project_cad_ingestions
                   WHERE project_id = ? AND id = ?""",
                (project_id, ingestion_id),
            ).fetchone()
        if row is None:
            raise ProjectNotFoundError(
                f"CAD ingestion {ingestion_id} in project {project_id}"
            )
        return CadIngestion.model_validate_json(row[0]), Path(row[1]), Path(row[2])

    def get_cad_ingestion_for_file(
        self, project_id: str, file_id: str
    ) -> tuple[CadIngestion, Path, Path] | None:
        self._ensure_project(project_id)
        with self._session() as connection:
            row = connection.execute(
                """SELECT payload_json, dxf_path, ir_path
                   FROM project_cad_ingestions
                   WHERE project_id = ? AND file_id = ?""",
                (project_id, file_id),
            ).fetchone()
        if row is None:
            return None
        return CadIngestion.model_validate_json(row[0]), Path(row[1]), Path(row[2])

    def get_confirmed_cad_ingestion(
        self, project_id: str, ingestion_id: str | None = None
    ) -> tuple[CadIngestion, Path, Path] | None:
        self._ensure_project(project_id)
        sql = (
            "SELECT payload_json, dxf_path, ir_path FROM project_cad_ingestions "
            "WHERE project_id = ? AND status = 'confirmed'"
        )
        parameters: tuple[str, ...] = (project_id,)
        if ingestion_id is not None:
            sql += " AND id = ?"
            parameters = (project_id, ingestion_id)
        sql += " ORDER BY updated_at DESC LIMIT 1"
        with self._session() as connection:
            row = connection.execute(sql, parameters).fetchone()
        if row is None:
            return None
        return CadIngestion.model_validate_json(row[0]), Path(row[1]), Path(row[2])

    def add_drawing_export(
        self, artifact: DrawingExportArtifact, storage_path: Path
    ) -> DrawingExportArtifact:
        self._ensure_project(artifact.project_id)
        with self._session() as connection:
            connection.execute(
                """INSERT INTO project_drawing_exports
                   (id, project_id, spec_version, format, filename, size_bytes,
                    sheet, scale, storage_path, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    artifact.id, artifact.project_id, artifact.spec_version,
                    artifact.format, artifact.filename, artifact.size_bytes,
                    artifact.sheet, artifact.scale, str(storage_path.resolve()),
                    artifact.created_at.isoformat(),
                ),
            )
        return artifact

    def list_drawing_exports(
        self, project_id: str, *, limit: int | None = None, offset: int = 0
    ) -> list[DrawingExportArtifact]:
        self._ensure_project(project_id)
        with self._session() as connection:
            rows = connection.execute(
                """SELECT id, project_id, spec_version, format, filename, size_bytes,
                          sheet, scale, created_at
                   FROM project_drawing_exports WHERE project_id = ?
                   ORDER BY created_at DESC LIMIT ? OFFSET ?""",
                (project_id, self._limit_or_all(limit), offset),
            ).fetchall()
        return [self._drawing_export_from_row(row) for row in rows]

    def get_drawing_export(
        self, project_id: str, export_id: str
    ) -> tuple[DrawingExportArtifact, Path]:
        self._ensure_project(project_id)
        with self._session() as connection:
            row = connection.execute(
                """SELECT id, project_id, spec_version, format, filename, size_bytes,
                          sheet, scale, created_at, storage_path
                   FROM project_drawing_exports WHERE project_id = ? AND id = ?""",
                (project_id, export_id),
            ).fetchone()
        if row is None:
            raise ProjectNotFoundError(f"Drawing export {export_id} in project {project_id}")
        return self._drawing_export_from_row(row[:9]), Path(row[9])

    def list_memories(self, project_id: str) -> list[ProjectMemory]:
        self._ensure_project(project_id)
        with self._session() as connection:
            rows = connection.execute(
                """SELECT id, project_id, category, semantic_key, label, value_json, status,
                          source_spec_version, created_at, updated_at
                   FROM project_memories WHERE project_id = ? ORDER BY status ASC, updated_at DESC""",
                (project_id,),
            ).fetchall()
        return [ProjectMemory(id=r[0], project_id=r[1], category=r[2], semantic_key=r[3], label=r[4], value=json.loads(r[5]), status=r[6], source_spec_version=r[7], created_at=r[8], updated_at=r[9]) for r in rows]

    def get(self, project_id: str, version: int | None = None) -> DraftResponse:
        query = (
            "SELECT payload_json FROM project_versions "
            "WHERE project_id = ? ORDER BY spec_version DESC LIMIT 1"
            if version is None
            else "SELECT payload_json FROM project_versions "
            "WHERE project_id = ? AND spec_version = ?"
        )
        parameters = (project_id,) if version is None else (project_id, version)
        with self._session() as connection:
            row = connection.execute(query, parameters).fetchone()
        if row is None:
            suffix = "" if version is None else f" version {version}"
            raise ProjectNotFoundError(f"{project_id}{suffix}")
        return DraftResponse.model_validate_json(row[0])

    def list_versions(
        self, project_id: str, *, limit: int | None = None, offset: int = 0
    ) -> list[ProjectVersionSummary]:
        with self._session() as connection:
            rows = connection.execute(
                """
                SELECT project_id, spec_version, parent_version, created_at,
                       change_reason, outcome, open_question_count
                FROM project_versions
                WHERE project_id = ?
                ORDER BY spec_version ASC LIMIT ? OFFSET ?
                """,
                (project_id, self._limit_or_all(limit), offset),
            ).fetchall()
        if not rows:
            raise ProjectNotFoundError(project_id)
        return [
            ProjectVersionSummary(
                project_id=row[0],
                spec_version=row[1],
                parent_version=row[2],
                created_at=row[3],
                change_reason=row[4],
                outcome=row[5],
                open_question_count=row[6],
            )
            for row in rows
        ]

    def _insert(self, connection: sqlite3.Connection, response: DraftResponse) -> None:
        spec = response.spec
        connection.execute(
            """
            INSERT INTO project_versions (
                project_id, spec_version, parent_version, created_at,
                change_reason, outcome, open_question_count, payload_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                spec.project_id,
                spec.spec_version,
                spec.parent_version,
                spec.created_at.isoformat(),
                spec.change_reason,
                response.validation.outcome.value,
                len(response.questions),
                response.model_dump_json(),
            ),
        )

    def _upsert_project(self, connection: sqlite3.Connection, response: DraftResponse) -> None:
        spec = response.spec
        now = spec.created_at.isoformat()
        outcome = response.validation.outcome.value
        status = "ready" if outcome == "pass" and not response.questions else ("attention" if outcome == "fail" else "clarifying")
        area = spec.project_context.area_max_m2 or spec.project_context.area_min_m2
        default_name = f"{area:g}㎡住宅设计" if area else "住宅设计项目"
        existing_name = connection.execute(
            "SELECT name FROM projects WHERE project_id = ?", (spec.project_id,)
        ).fetchone()
        name = (
            spec.name
            or (existing_name[0] if existing_name else None)
            or next((room.name for room in spec.rooms if room.name), default_name)
        )
        connection.execute(
            """INSERT INTO projects (project_id, name, created_at, updated_at, latest_spec_version, outcome, open_question_count, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(project_id) DO UPDATE SET name=excluded.name, updated_at=excluded.updated_at,
                 latest_spec_version=excluded.latest_spec_version, outcome=excluded.outcome,
                 open_question_count=excluded.open_question_count, status=excluded.status""",
            (spec.project_id, name, spec.created_at.isoformat(), now, spec.spec_version, outcome, len(response.questions), status),
        )

    def _sync_memories(self, connection: sqlite3.Connection, response: DraftResponse) -> None:
        spec = response.spec
        now = datetime.now(UTC).isoformat()
        connection.execute(
            "UPDATE project_memories SET status = 'superseded', updated_at = ? WHERE project_id = ? AND status = 'active'",
            (now, spec.project_id),
        )
        entries: list[tuple[MemoryCategory, str, str, object]] = []
        ctx = spec.project_context
        for key, label, value in (
            ("context.area", "面积范围", {"min_m2": ctx.area_min_m2, "max_m2": ctx.area_max_m2}),
            ("context.floor_height", "层高", ctx.floor_height_mm),
            ("context.structure", "结构形式", ctx.structure_type),
            ("context.condition", "房屋状态", ctx.building_condition),
            ("context.kitchen", "厨房形式", ctx.kitchen_type),
            ("context.bathrooms", "卫生间", {"count": ctx.bathroom_count, "locations": ctx.bathroom_locations}),
        ):
            if value not in (None, {}, {"min_m2": None, "max_m2": None}, {"count": None, "locations": []}):
                entries.append((MemoryCategory.FACT, key, label, value))
        for assumption in spec.assumptions:
            if assumption.status == "active":
                entries.append((MemoryCategory.ASSUMPTION, assumption.field_path, assumption.field_path.rsplit("/", 1)[-1], assumption.value))
        for question in response.questions:
            entries.append((MemoryCategory.PENDING, question.id, question.prompt, question.why))
        for category, key, label, value in entries:
            memory_key = hashlib.sha256(
                f"{spec.project_id}:{spec.spec_version}:{key}".encode()
            ).hexdigest()[:20]
            connection.execute(
                """INSERT INTO project_memories (id, project_id, category, semantic_key, label, value_json, status, source_spec_version, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)""",
                (f"mem_{memory_key}", spec.project_id, category.value, key, label, json.dumps(value, ensure_ascii=False), spec.spec_version, now, now),
            )

    def _ensure_project(self, project_id: str) -> None:
        with self._session() as connection:
            if connection.execute("SELECT 1 FROM projects WHERE project_id = ?", (project_id,)).fetchone() is None:
                raise ProjectNotFoundError(project_id)

    @staticmethod
    def _message_task_from_row(row: sqlite3.Row | tuple) -> MessageTask:
        return MessageTask(
            id=row[0], project_id=row[1], base_spec_version=row[2], status=row[3],
            provider_source=row[4], model=row[5], result_spec_version=row[6],
            error=row[7], created_at=row[8], updated_at=row[9],
        )

    @staticmethod
    def _drawing_file_from_row(row: sqlite3.Row | tuple) -> ProjectDrawingFile:
        return ProjectDrawingFile(
            id=row[0], project_id=row[1], original_name=row[2], kind=row[3],
            discipline=row[4], media_type=row[5], size_bytes=row[6], sha256=row[7],
            created_at=row[8],
            download_url=f"/v1/projects/{row[1]}/files/{row[0]}/download",
        )

    @staticmethod
    def _drawing_export_from_row(row: sqlite3.Row | tuple) -> DrawingExportArtifact:
        return DrawingExportArtifact(
            id=row[0], project_id=row[1], spec_version=row[2], format=row[3],
            filename=row[4], size_bytes=row[5], sheet=row[6], scale=row[7],
            created_at=row[8],
            download_url=f"/v1/projects/{row[1]}/exports/{row[0]}/download",
        )

    @contextlib.contextmanager
    def _session(self) -> Iterator[sqlite3.Connection]:
        connection = self._acquire()
        broken = False
        try:
            with connection:
                yield connection
        except sqlite3.OperationalError as exc:
            # database-locked / disk-I/O faults leave a pooled handle in an
            # undefined state: discard it and let the retry policy re-run.
            broken = True
            raise RetryableStoreError(f"SQLite 暂时无法完成写入：{exc}") from None
        finally:
            self._release(connection, broken=broken)

    @staticmethod
    def _limit_or_all(limit: int | None) -> int:
        # SQLite treats a negative LIMIT as "no limit".
        return -1 if limit is None else limit

    def fail_stale_message_tasks(self, *, created_before: datetime) -> int:
        """Mark tasks still queued/running from a previous process run as failed."""
        with self._session() as connection:
            cursor = connection.execute(
                """UPDATE project_message_tasks
                   SET status = 'failed', error = ?, updated_at = ?
                   WHERE status IN ('queued', 'running') AND created_at < ?""",
                ("进程重启导致任务中断", datetime.now(UTC).isoformat(), created_before.isoformat()),
            )
        return cursor.rowcount

    def upsert_furniture_overlay(
        self,
        project_id: str,
        asset_id: str,
        *,
        position_x_mm: int | None = None,
        position_y_mm: int | None = None,
        rotation_deg: int | None = None,
        finish_material_id: str | None = None,
        wall_color_hex: str | None = None,
    ) -> None:
        self._ensure_project(project_id)
        now = datetime.now(UTC).isoformat()
        with self._session() as connection:
            connection.execute(
                """INSERT INTO project_furniture_overlays
                   (project_id, asset_id, position_x_mm, position_y_mm, rotation_deg,
                    finish_material_id, wall_color_hex, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(project_id, asset_id) DO UPDATE SET
                       position_x_mm = COALESCE(excluded.position_x_mm, project_furniture_overlays.position_x_mm),
                       position_y_mm = COALESCE(excluded.position_y_mm, project_furniture_overlays.position_y_mm),
                       rotation_deg = COALESCE(excluded.rotation_deg, project_furniture_overlays.rotation_deg),
                       finish_material_id = COALESCE(excluded.finish_material_id, project_furniture_overlays.finish_material_id),
                       wall_color_hex = COALESCE(excluded.wall_color_hex, project_furniture_overlays.wall_color_hex),
                       updated_at = excluded.updated_at""",
                (
                    project_id, asset_id, position_x_mm, position_y_mm,
                    rotation_deg, finish_material_id, wall_color_hex, now,
                ),
            )

    def list_furniture_overlays(self, project_id: str) -> list[dict[str, object]]:
        self._ensure_project(project_id)
        with self._session() as connection:
            rows = connection.execute(
                """SELECT asset_id, position_x_mm, position_y_mm, rotation_deg,
                          finish_material_id, wall_color_hex
                   FROM project_furniture_overlays WHERE project_id = ?""",
                (project_id,),
            ).fetchall()
        return [
            {
                "asset_id": row[0],
                "position_x_mm": row[1],
                "position_y_mm": row[2],
                "rotation_deg": row[3],
                "finish_material_id": row[4],
                "wall_color_hex": row[5],
            }
            for row in rows
        ]

    def clear_furniture_overlay(self, project_id: str, asset_id: str) -> bool:
        self._ensure_project(project_id)
        with self._session() as connection:
            cursor = connection.execute(
                "DELETE FROM project_furniture_overlays WHERE project_id = ? AND asset_id = ?",
                (project_id, asset_id),
            )
        return cursor.rowcount > 0

    def replace_design_variants(self, project_id: str, rows: list[dict[str, object]]) -> None:
        self._ensure_project(project_id)
        now = datetime.now(UTC).isoformat()
        with self._session() as connection:
            connection.execute("DELETE FROM project_design_variants WHERE project_id = ?", (project_id,))
            for row in rows:
                connection.execute(
                    """INSERT INTO project_design_variants
                       (id, project_id, spec_version, style_id, label, score, payload, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        str(row["variant_id"]),
                        project_id,
                        int(row["spec_version"]),
                        str(row["style_id"]),
                        str(row["label"]),
                        float(row["score"]),
                        json.dumps(row["payload"], ensure_ascii=False),
                        now,
                    ),
                )

    def list_design_variants(self, project_id: str) -> list[dict[str, object]]:
        self._ensure_project(project_id)
        with self._session() as connection:
            rows = connection.execute(
                """SELECT id, spec_version, style_id, label, score, payload, created_at
                   FROM project_design_variants WHERE project_id = ? ORDER BY score DESC""",
                (project_id,),
            ).fetchall()
        variants = []
        for row in rows:
            variants.append(
                {
                    "variant_id": row[0],
                    "spec_version": row[1],
                    "style_id": row[2],
                    "label": row[3],
                    "score": row[4],
                    "payload": json.loads(row[5]),
                    "created_at": row[6],
                }
            )
        return variants

    def get_design_variant(self, project_id: str, variant_id: str) -> dict[str, object] | None:
        self._ensure_project(project_id)
        with self._session() as connection:
            row = connection.execute(
                """SELECT id, spec_version, style_id, label, score, payload, created_at
                   FROM project_design_variants WHERE project_id = ? AND id = ?""",
                (project_id, variant_id),
            ).fetchone()
        if row is None:
            return None
        return {
            "variant_id": row[0],
            "spec_version": row[1],
            "style_id": row[2],
            "label": row[3],
            "score": row[4],
            "payload": json.loads(row[5]),
            "created_at": row[6],
        }

    def add_custom_furniture(
        self,
        *,
        project_id: str,
        identifier: str,
        name: str,
        category: str,
        width_mm: int,
        depth_mm: int,
        height_mm: int,
        position_x_mm: int,
        position_y_mm: int,
        params: dict[str, object],
    ) -> dict[str, object]:
        self._ensure_project(project_id)
        now = datetime.now(UTC)
        record = {
            "id": identifier,
            "project_id": project_id,
            "name": name,
            "category": category,
            "width_mm": width_mm,
            "depth_mm": depth_mm,
            "height_mm": height_mm,
            "position_x_mm": position_x_mm,
            "position_y_mm": position_y_mm,
            "rotation_deg": 0,
            "params": params,
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
        }
        with self._session() as connection:
            connection.execute(
                """INSERT INTO project_custom_furniture
                   (id, project_id, name, category, width_mm, depth_mm, height_mm,
                    position_x_mm, position_y_mm, rotation_deg, params_json, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    identifier, project_id, name, category, width_mm, depth_mm,
                    height_mm, position_x_mm, position_y_mm, 0,
                    json.dumps(params, ensure_ascii=False), now.isoformat(), now.isoformat(),
                ),
            )
        return record

    def list_custom_furniture(self, project_id: str) -> list[dict[str, object]]:
        self._ensure_project(project_id)
        with self._session() as connection:
            rows = connection.execute(
                """SELECT id, name, category, width_mm, depth_mm, height_mm,
                          position_x_mm, position_y_mm, rotation_deg, params_json
                   FROM project_custom_furniture WHERE project_id = ? ORDER BY created_at ASC""",
                (project_id,),
            ).fetchall()
        return [
            {
                "id": row[0], "name": row[1], "category": row[2],
                "width_mm": row[3], "depth_mm": row[4], "height_mm": row[5],
                "position_x_mm": row[6], "position_y_mm": row[7],
                "rotation_deg": row[8],
                "params": json.loads(row[9]),
            }
            for row in rows
        ]

    def move_custom_furniture(
        self, project_id: str, identifier: str, *, position_x_mm: int, position_y_mm: int, rotation_deg: int
    ) -> None:
        with self._session() as connection:
            cursor = connection.execute(
                """UPDATE project_custom_furniture
                   SET position_x_mm = ?, position_y_mm = ?, rotation_deg = ?, updated_at = ?
                   WHERE project_id = ? AND id = ?""",
                (position_x_mm, position_y_mm, rotation_deg, datetime.now(UTC).isoformat(), project_id, identifier),
            )
        if cursor.rowcount != 1:
            raise ProjectNotFoundError(f"Custom furniture {identifier} in project {project_id}")
