"""Dibujo de la pista de fútbol sala con matplotlib (vista cenital)."""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from .court import COURT, Court  # noqa: E402


def draw_court(ax=None, court: Court = COURT, line="#e8e8e8", floor="#2f5d8a", landmarks=False):
    """Dibuja la pista en ``ax`` (crea figura si hace falta). +y hacia abajo."""
    if ax is None:
        _, ax = plt.subplots(figsize=(12, 6.6))
    L, W = court.half_length, court.half_width
    ax.set_facecolor(floor)
    for poly in court.lines().values():
        ax.plot(poly[:, 0], poly[:, 1], color=line, lw=1.6, solid_capstyle="round")
    for x, y in court.spots().values():
        ax.plot(x, y, "o", color=line, ms=3)
    if landmarks:
        for name, (x, y) in court.landmarks().items():
            ax.plot(x, y, "o", color="#ffcc33", ms=5, zorder=5)
            ax.annotate(
                name,
                (x, y),
                xytext=(4, -4),
                textcoords="offset points",
                fontsize=6.5,
                color="white",
                zorder=6,
            )
    ax.set_xlim(-L - 1.5, L + (5.5 if landmarks else 1.5))
    ax.set_ylim(W + 1.5, -W - 1.5)  # banda cercana abajo
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    return ax


def save_court_diagram(path, court: Court = COURT, landmarks=True) -> None:
    fig, ax = plt.subplots(figsize=(14, 7.6))
    draw_court(ax, court, landmarks=landmarks)
    ax.set_title(
        f"Pista {court.length:g} x {court.width:g} m · puntos clave para calibrar "
        "(banda cercana abajo)",
        fontsize=11,
    )
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
