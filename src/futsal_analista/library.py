"""Biblioteca local de partidos: SQLite + una carpeta por vídeo.

Estructura de ``data_dir``::

    library.sqlite
    videos/<id>/source.<ext>       (copia o enlace al vídeo original)
    videos/<id>/calibration.json
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
import shutil
import sqlite3
import time
import uuid

import cv2

SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    path TEXT NOT NULL,
    fps REAL NOT NULL,
    n_frames INTEGER NOT NULL,
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    created REAL NOT NULL
);
"""


@dataclass
class Video:
    id: str
    name: str
    path: str
    fps: float
    n_frames: int
    width: int
    height: int
    created: float

    @property
    def duration(self) -> float:
        return self.n_frames / self.fps if self.fps else 0.0

    def to_dict(self) -> dict:
        return {**asdict(self), "duration": self.duration}


class Library:
    def __init__(self, data_dir: str | Path):
        self.root = Path(data_dir)
        (self.root / "videos").mkdir(parents=True, exist_ok=True)
        self.db_path = self.root / "library.sqlite"
        with self._db() as db:
            db.executescript(SCHEMA)

    def _db(self):
        db = sqlite3.connect(self.db_path)
        db.row_factory = sqlite3.Row
        return db

    def folder(self, video_id: str) -> Path:
        return self.root / "videos" / video_id

    def add(self, source: str | Path, name: str | None = None, copy: bool = True) -> Video:
        source = Path(source)
        cap = cv2.VideoCapture(str(source))
        if not cap.isOpened():
            raise ValueError(f"No se puede abrir el vídeo {source.name}")
        fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        cap.release()
        if fps <= 0 or n <= 0:
            raise ValueError("El vídeo no informa de fps o número de fotogramas")
        vid = uuid.uuid4().hex[:12]
        folder = self.folder(vid)
        folder.mkdir(parents=True)
        if copy:
            target = folder / f"source{source.suffix.lower()}"
            shutil.copy2(source, target)
        else:
            target = source.resolve()
        v = Video(vid, name or source.stem, str(target), fps, n, w, h, time.time())
        with self._db() as db:
            db.execute(
                "INSERT INTO videos VALUES (?,?,?,?,?,?,?,?)",
                (v.id, v.name, v.path, v.fps, v.n_frames, v.width, v.height, v.created),
            )
        return v

    def list(self) -> list[Video]:
        with self._db() as db:
            rows = db.execute("SELECT * FROM videos ORDER BY created DESC").fetchall()
        return [Video(**dict(r)) for r in rows]

    def get(self, video_id: str) -> Video | None:
        with self._db() as db:
            r = db.execute("SELECT * FROM videos WHERE id = ?", (video_id,)).fetchone()
        return Video(**dict(r)) if r else None

    def calibration_path(self, video_id: str) -> Path:
        return self.folder(video_id) / "calibration.json"


def read_frame(path: str, frame: int):
    cap = cv2.VideoCapture(path)
    try:
        cap.set(cv2.CAP_PROP_POS_FRAMES, frame)
        ok, image = cap.read()
        return image if ok else None
    finally:
        cap.release()
