import cv2
import numpy as np
from fastapi.testclient import TestClient

from futsal_analista.api import create_app
from futsal_analista.court import COURT

from synthetic import H, W, camera, project
from test_court_calibration import _visible_points


def _make_video(path, n=10):
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 25, (W, H))
    for i in range(n):
        out.write(np.full((H, W, 3), i * 10, np.uint8))
    out.release()


def test_library_frames_fit_and_calibration(tmp_path):
    clip = tmp_path / "clip.mp4"
    _make_video(clip)
    client = TestClient(create_app(tmp_path / "data"))

    court = client.get("/api/court").json()
    assert court["length"] == 40 and "left_penalty_spot" in court["landmarks"]

    v = client.post("/api/videos/register", json={"path": str(clip), "copy_file": True}).json()
    assert v["n_frames"] == 10 and v["width"] == W
    assert [x["id"] for x in client.get("/api/videos").json()] == [v["id"]]

    r = client.get(f"/api/videos/{v['id']}/frames/3.jpg")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert client.get(f"/api/videos/{v['id']}/frames/99.jpg").status_code == 404

    pts = {k: list(p) for k, p in _visible_points(camera(0.0, 0.0)).items()}
    fit = client.post(f"/api/videos/{v['id']}/fit", json={"points": pts}).json()
    assert fit["ok"] and fit["loo_error_m"] < 0.01
    assert len(fit["projected"]["boundary"]) > 10

    bad = client.post(f"/api/videos/{v['id']}/fit", json={"points": dict(list(pts.items())[:3])}).json()
    assert not bad["ok"] and "al menos 4" in bad["error"]

    assert client.get(f"/api/videos/{v['id']}/calibration").json()["keyframes"] == []
    put = client.put(
        f"/api/videos/{v['id']}/calibration",
        json={"keyframes": [{"frame": 3, "points": pts}]},
    )
    assert put.json() == {"ok": True, "keyframes": 1}
    back = client.get(f"/api/videos/{v['id']}/calibration").json()
    assert back["keyframes"][0]["frame"] == 3
    assert set(back["keyframes"][0]["points"]) == set(pts)
