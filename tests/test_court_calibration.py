import json

import numpy as np
import pytest

from futsal_analista.calibration import (
    CalibrationError,
    CourtCalibration,
    Keyframe,
    Lens,
    draw_overlay,
    estimate_lens,
    fit_court,
    load_calibration,
    project_court_lines,
    save_calibration,
)
from futsal_analista.court import COURT, Court

from synthetic import H, W, camera, project


# --------------------------------------------------------------------- pista
def test_court_dimensions_and_landmarks():
    lm = COURT.landmarks()
    assert lm["right_corner_near"] == (20.0, 10.0)
    assert lm["left_penalty_spot"] == (-14.0, 0.0)
    assert lm["right_second_penalty_spot"] == (10.0, 0.0)
    assert lm["left_area_goalline_far"] == pytest.approx((-20.0, -7.58))
    assert lm["right_area_line_near"] == pytest.approx((14.0, 1.58))
    assert lm["right_second_mark_far"] == (10.0, -5.0)
    assert lm["left_subzone_outer"] == (-10.0, 10.0)
    assert all(COURT.contains(*p) for p in lm.values())


def test_court_rejects_non_regulation_sizes():
    with pytest.raises(ValueError):
        Court(105, 68)
    Court(38, 18)  # válida (no internacional)


def test_area_outline_is_6m_from_posts():
    area = COURT.lines()["left_area"]
    # Todos los puntos del área están a 6 m del exterior del poste más cercano
    # o sobre la recta de 3,16 m.
    d_post = np.minimum(
        np.hypot(area[:, 0] + 20, area[:, 1] - 1.58),
        np.hypot(area[:, 0] + 20, area[:, 1] + 1.58),
    )
    on_straight = np.isclose(area[:, 0], -14.0) & (np.abs(area[:, 1]) <= 1.58 + 1e-9)
    assert np.all(np.isclose(d_post, 6.0, atol=1e-6) | on_straight)
    assert COURT.in_penalty_area(-15.0, 0.0, "left")
    assert COURT.in_penalty_area(-19.0, 7.0, "left")
    assert not COURT.in_penalty_area(-15.0, 6.0, "left")
    assert not COURT.in_penalty_area(15.0, 0.0, "left")


def test_zones_depend_on_attack_direction():
    assert list(COURT.third([-19, 0, 19], attacks_right=True)) == [
        "iniciacion",
        "elaboracion",
        "finalizacion",
    ]
    assert list(COURT.third([-19, 19], attacks_right=False)) == [
        "finalizacion",
        "iniciacion",
    ]
    assert list(COURT.lane([-8, 0, 8], attacks_right=True)) == [
        "ala_izquierda",
        "eje",
        "ala_derecha",
    ]
    assert list(COURT.lane([-8, 8], attacks_right=False)) == ["ala_derecha", "ala_izquierda"]


# --------------------------------------------------------------- calibración
def _visible_points(cam, noise=0.0, seed=0):
    rng = np.random.default_rng(seed)
    lm = COURT.landmarks()
    img = project(list(lm.values()), cam)
    pts = {}
    for name, p in zip(lm, img):
        if 20 <= p[0] < W - 20 and 20 <= p[1] < H - 20:
            pts[name] = tuple(p + rng.normal(0, noise, 2))
    return pts


def _straight_lines(cam):
    L, Wd = COURT.half_length, COURT.half_width
    segs = [
        ((-L, -Wd), (L, -Wd)),  # banda lejana
        ((0, -Wd), (0, Wd)),  # línea media
        ((-L, -Wd), (-L, 6)),  # línea de meta izquierda (parte visible)
        ((L, -Wd), (L, 6)),
    ]
    out = []
    for a, b in segs:
        t = np.linspace(0, 1, 12)[:, None]
        pts = project(np.array(a) + (np.array(b) - np.array(a)) * t, cam)
        keep = (pts[:, 0] >= 0) & (pts[:, 0] < W) & (pts[:, 1] >= 0) & (pts[:, 1] < H)
        out.append(pts[keep])
    return out


def test_fit_without_distortion_is_exact():
    cam = camera(k1=0.0, k2=0.0)
    pts = _visible_points(cam)
    fit = fit_court(pts)
    assert fit.residual_m < 0.01
    back = fit.image_to_court([pts["centre_spot"]])[0]
    assert np.allclose(back, (0, 0), atol=0.01)


def test_wide_angle_needs_lens_correction():
    focal = W * 0.42
    cam = camera(k1=-0.25, k2=0.05, focal=focal)
    pts = _visible_points(cam, noise=0.5)
    with pytest.raises(CalibrationError, match="lente|revisa"):
        fit_court(pts)
    lens = estimate_lens(_straight_lines(cam), W, H, focal=focal)
    assert lens.k1 == pytest.approx(-0.25, abs=0.05)
    fit = fit_court(pts, lens=lens)
    assert fit.residual_m < 0.15
    # Ida y vuelta pista -> imagen -> pista en un punto no usado en el ajuste.
    probe = np.array([[7.3, -4.1]])
    img = project(probe, cam)
    assert np.allclose(fit.image_to_court(img), probe, atol=0.15)


def test_errors_name_the_problem():
    cam = camera(k1=0.0, k2=0.0)
    pts = _visible_points(cam)
    with pytest.raises(CalibrationError, match="al menos 4"):
        fit_court(dict(list(pts.items())[:3]))
    with pytest.raises(CalibrationError, match="desconocidos"):
        fit_court({**pts, "penalty_arc": (1.0, 2.0)})
    bad = dict(pts)
    bad["right_penalty_spot"] = (bad["right_penalty_spot"][0] + 60, bad["right_penalty_spot"][1])
    fit = fit_court(bad)  # RANSAC lo descarta, pero el error por punto lo delata
    assert max(fit.point_errors_m, key=fit.point_errors_m.get) == "right_penalty_spot"


def test_overlay_and_round_trip(tmp_path):
    cam = camera(k1=0.0, k2=0.0)
    pts = _visible_points(cam)
    fit = fit_court(pts)
    lines = project_court_lines(fit)
    assert {"boundary", "left_area", "centre_circle"} <= lines.keys()
    image = np.zeros((H, W, 3), np.uint8)
    out = draw_overlay(image, fit, points=pts)
    assert out.any() and not image.any()

    c = CourtCalibration("clip.mp4", 25.0, W, H, lens={"k1": -0.1, "k2": 0.0, "focal": 800.0},
                         keyframes=[Keyframe(0, pts)])
    path = tmp_path / "cal.json"
    save_calibration(c, path)
    back = load_calibration(path)
    assert back.keyframes[0].points.keys() == pts.keys()
    assert back.get_lens() == Lens(W, H, -0.1, 0.0, 800.0)
    data = json.loads(path.read_text())
    data["keyframes"][0]["points"]["nope"] = [1, 2]
    path.write_text(json.dumps(data))
    with pytest.raises(CalibrationError):
        load_calibration(path)
