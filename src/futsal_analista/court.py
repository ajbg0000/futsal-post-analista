"""Geometría de la pista de fútbol sala (Reglas de Juego de Futsal, Regla 1).

Convención heredada de pitch-replay: origen en el punto central, metros,
+x hacia la derecha del diagrama (portería derecha en x = +L/2) y +y hacia
abajo (banda cercana a la cámara). La banda lejana es y negativa.

Medidas reglamentarias (independientes del tamaño de la pista):
- Área de penalti: dos cuartos de círculo de 6 m de radio con centro en el
  exterior de cada poste, unidos por una recta de 3,16 m paralela a la línea
  de meta (a 6 m de ella).
- Punto de penalti a 6 m y segundo punto de penalti a 10 m del centro de la
  portería; dos marcas a 5 m a cada lado del segundo punto de penalti.
- Portería de 3 x 2 m; postes de 8 cm. Círculo central de 3 m de radio.
- Zonas de sustitución de 5 m, entre 5 y 10 m de la línea media, en la banda
  de los banquillos.
"""

from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np

GOAL_WIDTH = 3.0
GOAL_HEIGHT = 2.0
POST = 0.08
AREA_RADIUS = 6.0
AREA_HALF_STRAIGHT = GOAL_WIDTH / 2 + POST  # 1,58 m: la recta mide 3,16 m
PENALTY_SPOT = 6.0
SECOND_PENALTY_SPOT = 10.0
SECOND_PENALTY_SIDE_MARK = 5.0
CENTRE_CIRCLE = 3.0
CORNER_ARC = 0.25
SUB_ZONE_FROM_HALFWAY = (5.0, 10.0)

SIDES = (("left", -1), ("right", 1))


@dataclass(frozen=True)
class Court:
    """Pista de fútbol sala. Por defecto, la estándar FIFA de 40 x 20 m."""

    length: float = 40.0
    width: float = 20.0
    bench_side: str = "near"  # banda de los banquillos: "near" (+y) o "far" (-y)

    def __post_init__(self):
        if not (math.isfinite(self.length) and math.isfinite(self.width)):
            raise ValueError("dimensiones no finitas")
        # Reglas: 25-42 x 16-25 (no internacional). El área (7,58 m de semiancho)
        # debe caber en el ancho y las dos áreas más el círculo en el largo.
        if not (25 <= self.length <= 42 and 16 <= self.width <= 25):
            raise ValueError(
                f"pista {self.length}x{self.width} fuera del rango reglamentario "
                "(25-42 x 16-25 m)"
            )
        if self.bench_side not in ("near", "far"):
            raise ValueError("bench_side debe ser 'near' o 'far'")

    @property
    def half_length(self) -> float:
        return self.length / 2

    @property
    def half_width(self) -> float:
        return self.width / 2

    # ------------------------------------------------------------------ puntos
    def landmarks(self) -> dict[str, tuple[float, float]]:
        """Puntos clave coplanares para la homografía, en metros."""
        L, W = self.half_length, self.half_width
        p: dict[str, tuple[float, float]] = {
            "centre_spot": (0.0, 0.0),
            "halfway_far": (0.0, -W),
            "halfway_near": (0.0, W),
            "centre_circle_far": (0.0, -CENTRE_CIRCLE),
            "centre_circle_near": (0.0, CENTRE_CIRCLE),
            "centre_circle_left": (-CENTRE_CIRCLE, 0.0),
            "centre_circle_right": (CENTRE_CIRCLE, 0.0),
        }
        area_y = AREA_HALF_STRAIGHT + AREA_RADIUS
        for side, s in SIDES:
            g = s * L
            inward = -s
            p[f"{side}_corner_far"] = (g, -W)
            p[f"{side}_corner_near"] = (g, W)
            p[f"{side}_post_far"] = (g, -GOAL_WIDTH / 2)
            p[f"{side}_post_near"] = (g, GOAL_WIDTH / 2)
            p[f"{side}_area_goalline_far"] = (g, -area_y)
            p[f"{side}_area_goalline_near"] = (g, area_y)
            p[f"{side}_area_line_far"] = (g + inward * AREA_RADIUS, -AREA_HALF_STRAIGHT)
            p[f"{side}_area_line_near"] = (g + inward * AREA_RADIUS, AREA_HALF_STRAIGHT)
            p[f"{side}_penalty_spot"] = (g + inward * PENALTY_SPOT, 0.0)
            p[f"{side}_second_penalty_spot"] = (g + inward * SECOND_PENALTY_SPOT, 0.0)
            p[f"{side}_second_mark_far"] = (
                g + inward * SECOND_PENALTY_SPOT,
                -SECOND_PENALTY_SIDE_MARK,
            )
            p[f"{side}_second_mark_near"] = (
                g + inward * SECOND_PENALTY_SPOT,
                SECOND_PENALTY_SIDE_MARK,
            )
            by = W if self.bench_side == "near" else -W
            inner, outer = SUB_ZONE_FROM_HALFWAY
            p[f"{side}_subzone_inner"] = (s * inner, by)
            p[f"{side}_subzone_outer"] = (s * outer, by)
        return p

    def contains(self, x, y, margin: float = 0.0):
        x, y = np.asarray(x), np.asarray(y)
        return (np.abs(x) <= self.half_length + margin) & (
            np.abs(y) <= self.half_width + margin
        )

    # ------------------------------------------------------------------ líneas
    def lines(self, step: float = 0.25) -> dict[str, np.ndarray]:
        """Marcas de la pista como polilíneas (N x 2, metros) para dibujar."""
        L, W = self.half_length, self.half_width
        out: dict[str, np.ndarray] = {
            "boundary": np.array([[-L, -W], [L, -W], [L, W], [-L, W], [-L, -W]]),
            "halfway": np.array([[0, -W], [0, W]], float),
            "centre_circle": _arc(0, 0, CENTRE_CIRCLE, 0, 2 * math.pi, step),
        }
        for side, s in SIDES:
            g = s * L
            out[f"{side}_area"] = self._area(side, step)
            out[f"{side}_goal"] = np.array(
                [
                    [g, -GOAL_WIDTH / 2],
                    [g + s * 1.0, -GOAL_WIDTH / 2],
                    [g + s * 1.0, GOAL_WIDTH / 2],
                    [g, GOAL_WIDTH / 2],
                ]
            )
            for corner, cy in (("far", -W), ("near", W)):
                # Arco de esquina de 25 cm hacia dentro de la pista.
                a0 = math.atan2(-cy, -g)
                out[f"{side}_corner_arc_{corner}"] = _arc(
                    g, cy, CORNER_ARC, a0 - math.pi / 4, a0 + math.pi / 4, 0.05
                )
            sx = g - s * SECOND_PENALTY_SPOT
            for mark, my in (("far", -SECOND_PENALTY_SIDE_MARK), ("near", SECOND_PENALTY_SIDE_MARK)):
                out[f"{side}_second_mark_{mark}"] = np.array([[sx, my - 0.2], [sx, my + 0.2]])
            by = W if self.bench_side == "near" else -W
            for x in SUB_ZONE_FROM_HALFWAY:
                out[f"{side}_subzone_{x:g}"] = np.array([[s * x, by - 0.4], [s * x, by + 0.4]])
        return out

    def spots(self) -> dict[str, tuple[float, float]]:
        lm = self.landmarks()
        keys = ["centre_spot"] + [
            f"{side}_{k}" for side, _ in SIDES for k in ("penalty_spot", "second_penalty_spot")
        ]
        return {k: lm[k] for k in keys}

    def _area(self, side: str, step: float) -> np.ndarray:
        s = dict(SIDES)[side]
        g = s * self.half_length
        r, h = AREA_RADIUS, AREA_HALF_STRAIGHT
        # Ángulos medidos desde +x; el cuarto de círculo va de la línea de meta
        # (hacia la banda) a la recta paralela (hacia dentro).
        if s < 0:
            far = _arc(g, -h, r, -math.pi / 2, 0.0, step)  # (g,-h-r) -> (g+r,-h)
            near = _arc(g, h, r, 0.0, math.pi / 2, step)  # (g+r,h) -> (g,h+r)
        else:
            far = _arc(g, -h, r, -math.pi / 2, -math.pi, step)  # (g,-h-r) -> (g-r,-h)
            near = _arc(g, h, r, math.pi, math.pi / 2, step)  # (g-r,h) -> (g,h+r)
        return np.vstack([far, near])

    # ------------------------------------------------------------------ zonas
    def attack_x(self, x, attacks_right: bool):
        """Distancia (m) desde la propia línea de meta, 0..L, según dirección."""
        x = np.asarray(x, float)
        return x + self.half_length if attacks_right else self.half_length - x

    def third(self, x, attacks_right: bool):
        """Zona longitudinal: iniciación (0-13 m), elaboración (13-27), finalización (27-40).

        Los límites se escalan con el largo real de la pista (13/40 y 27/40).
        """
        d = self.attack_x(x, attacks_right)
        a, b = self.length * 13 / 40, self.length * 27 / 40
        return np.where(d < a, "iniciacion", np.where(d < b, "elaboracion", "finalizacion"))

    def lane(self, y, attacks_right: bool):
        """Carril: ala_izquierda, eje o ala_derecha, vistos desde quien ataca.

        Mirando hacia +x con +y hacia abajo del diagrama, la izquierda es -y.
        El eje ocupa el tercio central del ancho.
        """
        y = np.asarray(y, float)
        left_is_negative = attacks_right
        third = self.width / 6
        left = y < -third if left_is_negative else y > third
        right = y > third if left_is_negative else y < -third
        return np.where(left, "ala_izquierda", np.where(right, "ala_derecha", "eje"))

    def goal_segment(self, attacks_right: bool) -> tuple[np.ndarray, np.ndarray]:
        """Extremos (postes) de la portería rival."""
        gx = self.half_length if attacks_right else -self.half_length
        return np.array([gx, -GOAL_WIDTH / 2]), np.array([gx, GOAL_WIDTH / 2])

    def in_penalty_area(self, x, y, defending_side: str):
        """True si (x, y) está dentro del área de 6 m del lado indicado."""
        s = dict(SIDES)[defending_side]
        x, y = np.asarray(x, float), np.asarray(y, float)
        d = (self.half_length - s * x)  # distancia a esa línea de meta
        ay = np.abs(y)
        inside_band = (d >= 0) & (d <= AREA_RADIUS) & (ay <= AREA_HALF_STRAIGHT)
        arc = (d >= 0) & (np.hypot(d, ay - AREA_HALF_STRAIGHT) <= AREA_RADIUS)
        return inside_band | arc


def _arc(cx, cy, r, a0, a1, step):
    n = max(2, int(math.ceil(abs(a1 - a0) * r / step)) + 1)
    a = np.linspace(a0, a1, n)
    return np.column_stack((cx + r * np.cos(a), cy + r * np.sin(a)))


COURT = Court()
