"""Backend FastAPI: biblioteca de vídeos y calibración por clic.

Arranque: ``futsal serve --data data`` (sirve también la UI compilada en
``web/dist`` si existe).
"""

from __future__ import annotations

import math
import os
from pathlib import Path
import tempfile

import cv2
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.responses import Response, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .calibration import (
    CalibrationError,
    CourtCalibration,
    Keyframe,
    estimate_lens,
    fit_court,
    load_calibration,
    project_court_lines,
    save_calibration,
)
from .court import Court
from .library import Library, read_frame


class FitRequest(BaseModel):
    points: dict[str, tuple[float, float]]
    lines: list[list[tuple[float, float]]] = Field(default_factory=list)
    max_error_m: float = 0.5


class KeyframeIn(BaseModel):
    frame: int
    points: dict[str, tuple[float, float]]
    lines: list[list[tuple[float, float]]] = Field(default_factory=list)


class CalibrationIn(BaseModel):
    court_length: float = 40.0
    court_width: float = 20.0
    lens: dict | None = None
    keyframes: list[KeyframeIn]


class RegisterIn(BaseModel):
    path: str
    name: str | None = None
    copy_file: bool = False


def _finite(v):
    return v if isinstance(v, (int, float)) and math.isfinite(v) else None


def create_app(data_dir: str | Path) -> FastAPI:
    lib = Library(data_dir)
    app = FastAPI(title="futsal-analista", version="0.1.0")

    def video_or_404(video_id: str):
        v = lib.get(video_id)
        if v is None:
            raise HTTPException(404, "Vídeo no encontrado")
        return v

    @app.get("/api/court")
    def court(length: float = 40.0, width: float = 20.0):
        c = Court(length, width)
        return {
            "length": c.length,
            "width": c.width,
            "landmarks": c.landmarks(),
            "lines": {k: v.tolist() for k, v in c.lines(0.25).items()},
        }

    @app.get("/api/videos")
    def videos():
        return [v.to_dict() for v in lib.list()]

    @app.post("/api/videos/register")
    def register(body: RegisterIn):
        """Registra un vídeo que ya está en el disco (app local)."""
        try:
            return lib.add(body.path, body.name, copy=body.copy_file).to_dict()
        except (ValueError, OSError) as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/videos/upload")
    async def upload(file: UploadFile = File(...)):
        suffix = Path(file.filename or "video.mp4").suffix or ".mp4"
        fd, tmp = tempfile.mkstemp(suffix=suffix)
        try:
            with os.fdopen(fd, "wb") as out:
                while chunk := await file.read(1 << 20):
                    out.write(chunk)
            return lib.add(tmp, Path(file.filename or "video").stem, copy=True).to_dict()
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        finally:
            os.unlink(tmp)

    @app.get("/api/videos/{video_id}")
    def video(video_id: str):
        return video_or_404(video_id).to_dict()

    @app.get("/api/videos/{video_id}/frames/{frame}.jpg")
    def frame(video_id: str, frame: int, undistort: bool = False):
        v = video_or_404(video_id)
        if not 0 <= frame < v.n_frames:
            raise HTTPException(404, "Fotograma fuera de rango")
        image = read_frame(v.path, frame)
        if image is None:
            raise HTTPException(500, "No se pudo leer el fotograma")
        ok, buf = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 90])
        return Response(buf.tobytes(), media_type="image/jpeg",
                        headers={"Cache-Control": "max-age=3600"})

    @app.get("/api/videos/{video_id}/calibration")
    def get_calibration(video_id: str):
        v = video_or_404(video_id)
        path = lib.calibration_path(video_id)
        if not path.exists():
            return {"court_length": 40.0, "court_width": 20.0, "lens": None, "keyframes": []}
        try:
            c = load_calibration(path)
        except CalibrationError as exc:
            raise HTTPException(500, str(exc)) from exc
        return {
            "court_length": c.court_length,
            "court_width": c.court_width,
            "lens": c.lens,
            "keyframes": [
                {"frame": k.frame, "points": k.points, "lines": k.lines} for k in c.keyframes
            ],
        }

    @app.put("/api/videos/{video_id}/calibration")
    def put_calibration(video_id: str, body: CalibrationIn):
        v = video_or_404(video_id)
        frames = [k.frame for k in body.keyframes]
        if len(set(frames)) != len(frames):
            raise HTTPException(400, "Fotogramas clave repetidos")
        c = CourtCalibration(
            v.path, v.fps, v.width, v.height, body.court_length, body.court_width, body.lens,
            [Keyframe(k.frame, k.points, k.lines) for k in sorted(body.keyframes, key=lambda k: k.frame)],
        )
        save_calibration(c, lib.calibration_path(video_id))
        return {"ok": True, "keyframes": len(c.keyframes)}

    @app.post("/api/videos/{video_id}/fit")
    def fit(video_id: str, body: FitRequest, length: float = 40.0, width: float = 20.0):
        """Ajusta un fotograma y devuelve la pista proyectada en píxeles."""
        v = video_or_404(video_id)
        court = Court(length, width)
        lens = None
        lens_info = None
        usable_lines = [l for l in body.lines if len(l) >= 3]
        if usable_lines:
            try:
                lens = estimate_lens(usable_lines, v.width, v.height)
                lens_info = {"k1": lens.k1, "k2": lens.k2, "focal": lens.focal}
            except CalibrationError as exc:
                return {"ok": False, "error": str(exc)}
        try:
            f = fit_court(body.points, court, lens, max_error_m=body.max_error_m)
        except CalibrationError as exc:
            return {"ok": False, "error": str(exc), "lens": lens_info}
        projected = {}
        lim = 4 * max(v.width, v.height)
        for name, poly in project_court_lines(f, court).items():
            pts = [
                [round(float(x), 1), round(float(y), 1)]
                for x, y in poly
                if math.isfinite(x) and math.isfinite(y) and abs(x) < lim and abs(y) < lim
            ]
            projected[name] = pts
        return {
            "ok": True,
            "loo_error_m": _finite(f.residual_m),
            "inliers": f.n_inliers,
            "n_points": f.n_points,
            "point_errors_m": {k: round(e, 3) for k, e in f.point_errors_m.items()},
            "lens": lens_info,
            "H": f.H.tolist(),
            "projected": projected,
        }

    dist = Path(__file__).resolve().parents[2] / "web" / "dist"
    if dist.exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}")
        def spa(path: str):
            target = dist / path
            if path and target.is_file():
                return FileResponse(target)
            return FileResponse(dist / "index.html")

    return app
