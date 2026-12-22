from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from .crypto import Vault


@dataclass(frozen=True)
class ArtifactRecord:
    id: str
    tenant_id: str
    filename: str
    size_bytes: int
    sha256: str
    triangles: int
    created_at: float
    expires_at: float
    deleted: bool


@dataclass(frozen=True)
class RequestRecord:
    id: str
    tenant_id: str
    upload_id: str | None
    artifact_id: str | None
    status: str
    vendor_task_id: str | None
    error_code: str | None
    photo_count: int | None
    created_at: float
    finished_at: float | None
    elapsed_ms: int | None
    artifact_bytes: int | None
    deleted: bool


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + "." + uuid.uuid4().hex[:8] + ".tmp")
    try:
        with open(temp, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink(missing_ok=True)


class GatewayStorage:
    """SQLite metadata plus AES-GCM encrypted files on local disk."""

    def __init__(self, root: Path, vault: Vault) -> None:
        self.root = Path(root)
        self.vault = vault
        self.uploads_dir = self.root / "uploads"
        self.artifacts_dir = self.root / "artifacts"
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.root / "gateway.sqlite3"), check_same_thread=False, timeout=30.0
        )
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS uploads (
                    id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    photo_count INTEGER NOT NULL,
                    total_bytes INTEGER NOT NULL,
                    deleted INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS artifacts (
                    id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    sha256 TEXT NOT NULL,
                    triangles INTEGER NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    deleted INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS requests (
                    id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    upload_id TEXT,
                    artifact_id TEXT,
                    status TEXT NOT NULL,
                    vendor_task_id TEXT,
                    error_code TEXT,
                    photo_count INTEGER,
                    created_at REAL NOT NULL,
                    finished_at REAL,
                    elapsed_ms INTEGER,
                    artifact_bytes INTEGER,
                    deleted INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_requests_tenant ON requests(tenant_id);
                """
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ------------------------------------------------------------------ uploads
    def create_upload(
        self, tenant_id: str, photos: list[bytes], *, now: float | None = None, ttl: float = 604_800
    ) -> str:
        now = time.time() if now is None else now
        upload_id = uuid.uuid4().hex
        directory = self.uploads_dir / upload_id
        directory.mkdir(parents=True, exist_ok=False)
        total = 0
        try:
            for index, photo in enumerate(photos):
                blob = self.vault.encrypt(photo, f"upload:{upload_id}:{index}")
                _atomic_write(directory / f"{index}.bin", blob)
                total += len(photo)
            with self._lock:
                self._conn.execute(
                    "INSERT INTO uploads(id, tenant_id, created_at, expires_at, photo_count, total_bytes)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (upload_id, tenant_id, now, now + ttl, len(photos), total),
                )
                self._conn.commit()
        except Exception:
            shutil.rmtree(directory, ignore_errors=True)
            raise
        return upload_id

    def get_upload_photo(self, upload_id: str, index: int, *, now: float | None = None) -> bytes | None:
        now = time.time() if now is None else now
        with self._lock:
            row = self._conn.execute(
                "SELECT photo_count, expires_at, deleted FROM uploads WHERE id = ?", (upload_id,)
            ).fetchone()
        if row is None or row["deleted"] or row["expires_at"] <= now:
            return None
        if index < 0 or index >= int(row["photo_count"]):
            return None
        path = self.uploads_dir / upload_id / f"{index}.bin"
        try:
            blob = path.read_bytes()
        except OSError:
            return None
        try:
            return self.vault.decrypt(blob, f"upload:{upload_id}:{index}")
        except Exception:
            return None

    def delete_upload(self, upload_id: str) -> None:
        directory = self.uploads_dir / upload_id
        with self._lock:
            self._conn.execute("UPDATE uploads SET deleted = 1 WHERE id = ?", (upload_id,))
            self._conn.commit()
        shutil.rmtree(directory, ignore_errors=True)

    # ---------------------------------------------------------------- artifacts
    def save_artifact(
        self,
        tenant_id: str,
        filename: str,
        glb: bytes,
        triangles: int,
        *,
        now: float | None = None,
        ttl: int = 2_592_000,
    ) -> ArtifactRecord:
        now = time.time() if now is None else now
        artifact_id = uuid.uuid4().hex
        blob = self.vault.encrypt(glb, f"artifact:{artifact_id}")
        _atomic_write(self.artifacts_dir / f"{artifact_id}.bin", blob)
        digest = hashlib.sha256(glb).hexdigest()
        expires_at = now + ttl
        try:
            with self._lock:
                self._conn.execute(
                    "INSERT INTO artifacts(id, tenant_id, filename, size_bytes, sha256, triangles,"
                    " created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        artifact_id,
                        tenant_id,
                        filename,
                        len(glb),
                        digest,
                        triangles,
                        now,
                        expires_at,
                    ),
                )
                self._conn.commit()
        except Exception:
            (self.artifacts_dir / f"{artifact_id}.bin").unlink(missing_ok=True)
            raise
        return ArtifactRecord(
            id=artifact_id,
            tenant_id=tenant_id,
            filename=filename,
            size_bytes=len(glb),
            sha256=digest,
            triangles=triangles,
            created_at=now,
            expires_at=expires_at,
            deleted=False,
        )

    def get_artifact(self, artifact_id: str, *, now: float | None = None) -> ArtifactRecord | None:
        now = time.time() if now is None else now
        with self._lock:
            row = self._conn.execute("SELECT * FROM artifacts WHERE id = ?", (artifact_id,)).fetchone()
        if row is None or row["deleted"] or row["expires_at"] <= now:
            return None
        return self._artifact_from_row(row)

    @staticmethod
    def _artifact_from_row(row: sqlite3.Row) -> ArtifactRecord:
        return ArtifactRecord(
            id=row["id"],
            tenant_id=row["tenant_id"],
            filename=row["filename"],
            size_bytes=int(row["size_bytes"]),
            sha256=row["sha256"],
            triangles=int(row["triangles"]),
            created_at=float(row["created_at"]),
            expires_at=float(row["expires_at"]),
            deleted=bool(row["deleted"]),
        )

    def read_artifact(self, record: ArtifactRecord) -> bytes | None:
        path = self.artifacts_dir / f"{record.id}.bin"
        try:
            blob = path.read_bytes()
        except OSError:
            return None
        try:
            return self.vault.decrypt(blob, f"artifact:{record.id}")
        except Exception:
            return None

    def delete_artifact(self, artifact_id: str) -> None:
        with self._lock:
            self._conn.execute("UPDATE artifacts SET deleted = 1 WHERE id = ?", (artifact_id,))
            self._conn.commit()
        (self.artifacts_dir / f"{artifact_id}.bin").unlink(missing_ok=True)

    # ----------------------------------------------------------------- requests
    def create_request(
        self, request_id: str, tenant_id: str, upload_id: str, photo_count: int
    ) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO requests(id, tenant_id, upload_id, status, photo_count, created_at)"
                " VALUES (?, ?, ?, 'processing', ?, ?)",
                (request_id, tenant_id, upload_id, photo_count, time.time()),
            )
            self._conn.commit()

    def attach_vendor_task(self, request_id: str, vendor_task_id: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE requests SET vendor_task_id = ? WHERE id = ?", (vendor_task_id, request_id)
            )
            self._conn.commit()

    def finish_request(
        self,
        request_id: str,
        status: str,
        *,
        artifact_id: str | None = None,
        artifact_bytes: int | None = None,
        error_code: str | None = None,
        elapsed_ms: int | None = None,
    ) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE requests SET status = ?, artifact_id = COALESCE(?, artifact_id),"
                " artifact_bytes = COALESCE(?, artifact_bytes), error_code = ?,"
                " finished_at = ?, elapsed_ms = ? WHERE id = ?",
                (
                    status,
                    artifact_id,
                    artifact_bytes,
                    error_code,
                    time.time(),
                    elapsed_ms,
                    request_id,
                ),
            )
            self._conn.commit()

    def get_request(self, request_id: str) -> RequestRecord | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM requests WHERE id = ?", (request_id,)).fetchone()
        if row is None:
            return None
        return RequestRecord(
            id=row["id"],
            tenant_id=row["tenant_id"],
            upload_id=row["upload_id"],
            artifact_id=row["artifact_id"],
            status=row["status"],
            vendor_task_id=row["vendor_task_id"],
            error_code=row["error_code"],
            photo_count=row["photo_count"],
            created_at=float(row["created_at"]),
            finished_at=float(row["finished_at"]) if row["finished_at"] is not None else None,
            elapsed_ms=row["elapsed_ms"],
            artifact_bytes=row["artifact_bytes"],
            deleted=bool(row["deleted"]),
        )

    def delete_request(self, tenant_id: str, request_id: str) -> bool:
        """Delete originals and artifact for a request owned by ``tenant_id``.

        Returns False when the request does not exist for that tenant. Repeated
        deletion of an already-deleted request is idempotent.
        """

        record = self.get_request(request_id)
        if record is None or record.tenant_id != tenant_id:
            return False
        if record.upload_id:
            self.delete_upload(record.upload_id)
        if record.artifact_id:
            self.delete_artifact(record.artifact_id)
        with self._lock:
            self._conn.execute("UPDATE requests SET deleted = 1 WHERE id = ?", (request_id,))
            self._conn.commit()
        return True

    # ------------------------------------------------------------------ cleanup
    def cleanup(self, *, now: float | None = None) -> dict[str, int]:
        now = time.time() if now is None else now
        removed_uploads = 0
        removed_artifacts = 0
        with self._lock:
            upload_rows = self._conn.execute(
                "SELECT id FROM uploads WHERE deleted = 0 AND expires_at <= ?", (now,)
            ).fetchall()
            artifact_rows = self._conn.execute(
                "SELECT id FROM artifacts WHERE deleted = 0 AND expires_at <= ?", (now,)
            ).fetchall()
        for row in upload_rows:
            self.delete_upload(row["id"])
            removed_uploads += 1
        for row in artifact_rows:
            self.delete_artifact(row["id"])
            removed_artifacts += 1
        # Remove orphaned files left by a crash between disk write and DB commit.
        with self._lock:
            known_uploads = {
                row["id"]
                for row in self._conn.execute("SELECT id FROM uploads WHERE deleted = 0").fetchall()
            }
            known_artifacts = {
                row["id"]
                for row in self._conn.execute(
                    "SELECT id FROM artifacts WHERE deleted = 0"
                ).fetchall()
            }
        for directory in self.uploads_dir.iterdir():
            if directory.is_dir() and directory.name not in known_uploads:
                shutil.rmtree(directory, ignore_errors=True)
        for path in self.artifacts_dir.iterdir():
            if path.is_file() and path.suffix == ".bin" and path.stem not in known_artifacts:
                path.unlink(missing_ok=True)
        return {"uploads": removed_uploads, "artifacts": removed_artifacts}
