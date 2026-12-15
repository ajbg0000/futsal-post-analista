"""Calibración: corrección de lente gran angular + homografía imagen -> pista.

Flujo:
1. (Opcional) Estimar la distorsión radial (k1, k2) a partir de puntos
   clicados sobre líneas que en la realidad son rectas (bandas, líneas de
   meta, línea media). Es lo habitual en pabellones con objetivos angulares.
2. Corregir los puntos clicados y ajustar la homografía con el ajuste robusto
   de pitch-replay (RANSAC + error leave-one-out en metros).
3. Rechazar el ajuste si el error supera ``max_error_m`` (0,5 m por defecto:
   en 40 x 20 m, 3 m de error, el umbral de fútbol 11, sería inservible).
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
import json
import math
from pathlib import Path

import cv2
import numpy as np
from scipy.optimize import least_squares

from pitch_replay.extract.homography import (
    CalibrationError,
    fit_homography,
    project,
    unproject,
)

from .court import Court, COURT

__all__ = [
    "CalibrationError",
    "Lens",
    "CourtFit",
    "Keyframe",
    "CourtCalibration",
    "estimate_lens",
    "fit_court",
    "project_court_lines",
    "draw_overlay",
    "save_calibration",
    "load_calibration",
]


# ---------------------------------------------------------------------- lente
@dataclass(frozen=True)
class Lens:
    """Modelo radial de Brown (k1, k2) con focal y centro en píxeles."""

    width: int
    height: int
    k1: float = 0.0
    k2: float = 0.0
    focal: float | None = None  # por defecto, medio ancho (FOV horizontal ~90°)
    cx: float | None = None
    cy: float | None = None

    @property
    def K(self) -> np.ndarray:
        f = self.focal or self.width / 2
        cx = self.width / 2 if self.cx is None else self.cx
        cy = self.height / 2 if self.cy is None else self.cy
        return np.array([[f, 0, cx], [0, f, cy], [0, 0, 1.0]])

    @property
    def dist(self) -> np.ndarray:
        return np.array([self.k1, self.k2, 0.0, 0.0, 0.0])

    @property
    def is_identity(self) -> bool:
        return self.k1 == 0 and self.k2 == 0

    def undistort_points(self, pts) -> np.ndarray:
        pts = np.asarray(pts, np.float64).reshape(-1, 2)
        if self.is_identity or len(pts) == 0:
            return pts.copy()
        K = self.K
        out = cv2.undistortPointsIter(
            pts.reshape(-1, 1, 2),
            K,
            self.dist,
            None,
            K,
            (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 50, 1e-9),
        )
        return out.reshape(-1, 2)

    def distort_points(self, pts) -> np.ndarray:
        pts = np.asarray(pts, np.float64).reshape(-1, 2)
        if self.is_identity or len(pts) == 0:
            return pts.copy()
        K = self.K
        f, cx, cy = K[0, 0], K[0, 2], K[1, 2]
        x = (pts[:, 0] - cx) / f
        y = (pts[:, 1] - cy) / f
        r2 = x * x + y * y
        s = 1 + self.k1 * r2 + self.k2 * r2 * r2
        return np.column_stack((x * s * f + cx, y * s * f + cy))

    def undistort_image(self, image: np.ndarray) -> np.ndarray:
        if self.is_identity:
            return image
        return cv2.undistort(image, self.K, self.dist, None, self.K)


def estimate_lens(
    lines: list,
    width: int,
    height: int,
    focal: float | None = None,
    use_k2: bool = True,
) -> Lens:
    """Estima k1 (y k2) para que los puntos de cada línea queden alineados.

    ``lines``: lista de arrays N x 2 (píxeles) con al menos 3 puntos cada una,
    clicados sobre marcas rectas de la pista (cuantos más y más separados
    del centro de la imagen, mejor).
    """
    lines = [np.asarray(l, np.float64).reshape(-1, 2) for l in lines]
    lines = [l for l in lines if len(l) >= 3]
    if not lines:
        raise CalibrationError("se necesita al menos una línea con 3 o más puntos")

    def residuals(params):
        k1, k2 = (params[0], params[1]) if use_k2 else (params[0], 0.0)
        lens = Lens(width, height, k1, k2, focal)
        res = []
        for l in lines:
            u = lens.undistort_points(l)
            c = u.mean(axis=0)
            _, _, vt = np.linalg.svd(u - c)
            normal = vt[-1]
            # Normalizado por la longitud de la línea: así no compensa
            # "encoger" la imagen para reducir residuos.
            extent = np.sqrt(np.mean(np.sum((u - c) ** 2, axis=1))) + 1e-9
            res.append((u - c) @ normal / extent)
        return np.concatenate(res)

    x0 = [0.0, 0.0] if use_k2 else [0.0]
    bound = ([-3.0, -5.0], [3.0, 5.0]) if use_k2 else ([-3.0], [3.0])
    sol = least_squares(residuals, x0, bounds=bound, x_scale=0.1)
    k1 = float(sol.x[0])
    k2 = float(sol.x[1]) if use_k2 else 0.0
    return Lens(width, height, k1, k2, focal)


# ----------------------------------------------------------------- homografía
@dataclass
class CourtFit:
    H: np.ndarray  # imagen corregida (px) -> pista (m)
    residual_m: float  # RMS leave-one-out en metros (NaN con 4 puntos)
    n_points: int
    n_inliers: int
    point_errors_m: dict[str, float]  # error de reproyección por punto (ajuste completo)
    lens: Lens | None = None

    @property
    def error_known(self) -> bool:
        return math.isfinite(self.residual_m)

    def image_to_court(self, pts) -> np.ndarray:
        pts = np.asarray(pts, np.float64).reshape(-1, 2)
        if self.lens is not None:
            pts = self.lens.undistort_points(pts)
        return project(self.H, pts)

    def court_to_image(self, pts) -> np.ndarray:
        img = unproject(self.H, np.asarray(pts, np.float64).reshape(-1, 2))
        if self.lens is not None:
            img = self.lens.distort_points(img)
        return img


def fit_court(
    points: dict[str, tuple[float, float]],
    court: Court = COURT,
    lens: Lens | None = None,
    max_error_m: float = 0.5,
    ransac_px: float = 6.0,
) -> CourtFit:
    """Ajusta la homografía a partir de puntos clave clicados en la imagen.

    Lanza ``CalibrationError`` indicando el problema exacto (punto desconocido,
    menos de 4 puntos, geometría degenerada o error por encima del umbral).
    """
    table = court.landmarks()
    unknown = sorted(set(points) - table.keys())
    if unknown:
        raise CalibrationError("puntos clave desconocidos: " + ", ".join(unknown))
    if len(points) < 4:
        raise CalibrationError(
            f"hacen falta al menos 4 puntos coplanares; hay {len(points)}"
        )
    names = list(points)
    img = np.array([points[n] for n in names], np.float64)
    if lens is not None:
        img = lens.undistort_points(img)
    court_pts = np.array([table[n] for n in names], np.float64)
    try:
        fit = fit_homography(img, court_pts, ransac_px=ransac_px)
    except CalibrationError as exc:
        hint = (
            "; si la imagen tiene distorsión gran angular, corrige la lente "
            "(estimate_lens) antes de ajustar"
            if lens is None
            else "; revisa que cada punto esté en la marca correcta"
        )
        raise CalibrationError(f"{_es(str(exc))}{hint}") from exc
    errors = np.linalg.norm(project(fit.H, img) - court_pts, axis=1)
    point_errors = {n: float(e) for n, e in zip(names, errors)}
    if math.isfinite(fit.residual_m) and fit.residual_m > max_error_m:
        worst = max(point_errors, key=point_errors.get)
        raise CalibrationError(
            f"error leave-one-out {fit.residual_m:.2f} m > {max_error_m} m; "
            f"revisa el punto '{worst}' (error {point_errors[worst]:.2f} m)"
            + ("" if lens is not None else " o corrige la distorsión de lente")
        )
    return CourtFit(fit.H, fit.residual_m, len(names), fit.n_inliers, point_errors, lens)


_MESSAGES = {
    "collinear or degenerate landmark basis": "puntos alineados o degenerados: hacen falta 4 "
    "puntos sin 3 en la misma línea, ni en la imagen ni en la pista",
    "degenerate inlier basis": "los puntos coherentes quedan alineados",
    "insufficient inliers": "pocos puntos coherentes entre sí",
    "ill-conditioned homography": "ajuste inestable (puntos demasiado juntos)",
    "reflected homography": "ajuste reflejado: revisa izquierda/derecha y lejano/cercano",
    "degenerate homography horizon": "el horizonte cruza los puntos: revisa lejano/cercano",
    "degenerate homography": "homografía degenerada",
}


def _es(msg: str) -> str:
    for en, es in _MESSAGES.items():
        if msg.startswith(en):
            return es + msg[len(en):]
    return msg


# ---------------------------------------------------------------- superposición
def project_court_lines(fit: CourtFit, court: Court = COURT, step: float = 0.25):
    """Marcas de la pista proyectadas a píxeles de la imagen ORIGINAL."""
    out = {}
    for name, poly in court.lines(step).items():
        dense = _densify(poly, step)
        out[name] = fit.court_to_image(dense)
    return out


def draw_overlay(
    image: np.ndarray,
    fit: CourtFit,
    court: Court = COURT,
    points: dict[str, tuple[float, float]] | None = None,
    colour=(0, 255, 255),
) -> np.ndarray:
    """Dibuja la pista proyectada y los puntos clicados sobre una imagen BGR."""
    out = image.copy()
    h, w = out.shape[:2]
    for poly in project_court_lines(fit, court).values():
        ok = np.isfinite(poly).all(axis=1) & (np.abs(poly) < 4 * max(w, h)).all(axis=1)
        pts = poly[ok].round().astype(np.int32)
        if len(pts) >= 2:
            cv2.polylines(out, [pts], False, colour, 2, cv2.LINE_AA)
    table = court.landmarks()
    if points:
        for name, (u, v) in points.items():
            target = fit.court_to_image([table[name]])[0]
            cv2.circle(out, (int(round(u)), int(round(v))), 6, (0, 0, 255), 2, cv2.LINE_AA)
            if np.isfinite(target).all():
                cv2.line(
                    out,
                    (int(round(u)), int(round(v))),
                    (int(round(target[0])), int(round(target[1]))),
                    (0, 0, 255),
                    1,
                    cv2.LINE_AA,
                )
            cv2.putText(
                out,
                name,
                (int(u) + 8, int(v) - 8),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                (255, 255, 255),
                1,
                cv2.LINE_AA,
            )
    return out


def _densify(poly: np.ndarray, step: float) -> np.ndarray:
    pts = [poly[0]]
    for a, b in zip(poly[:-1], poly[1:]):
        n = max(1, int(math.ceil(np.linalg.norm(b - a) / step)))
        for t in np.linspace(0, 1, n + 1)[1:]:
            pts.append(a + (b - a) * t)
    return np.array(pts)


# ------------------------------------------------------------------- ficheros
@dataclass
class Keyframe:
    frame: int
    points: dict[str, tuple[float, float]]
    lines: list[list[tuple[float, float]]] = field(default_factory=list)


@dataclass
class CourtCalibration:
    video: str
    fps: float
    width: int
    height: int
    court_length: float = 40.0
    court_width: float = 20.0
    lens: dict | None = None  # {"k1":..,"k2":..,"focal":..}
    keyframes: list[Keyframe] = field(default_factory=list)

    @property
    def court(self) -> Court:
        return Court(self.court_length, self.court_width)

    def get_lens(self) -> Lens | None:
        if not self.lens:
            return None
        return Lens(self.width, self.height, **self.lens)


def save_calibration(c: CourtCalibration, path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"format": "futsal-calibration", "format_version": 1, **asdict(c)}
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def load_calibration(path) -> CourtCalibration:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.pop("format", None) != "futsal-calibration" or data.pop("format_version") != 1:
            raise ValueError("formato o versión no soportados")
        data["keyframes"] = [
            Keyframe(
                int(k["frame"]),
                {n: tuple(map(float, p)) for n, p in k["points"].items()},
                [[tuple(map(float, p)) for p in l] for l in k.get("lines", [])],
            )
            for k in data["keyframes"]
        ]
        c = CourtCalibration(**data)
        table = c.court.landmarks()
        for k in c.keyframes:
            bad = sorted(set(k.points) - table.keys())
            if bad:
                raise ValueError(f"fotograma {k.frame}: puntos desconocidos {bad}")
        return c
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise CalibrationError(f"Calibración no válida {path}: {exc}") from exc
