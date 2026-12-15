"""Cámara sintética de pabellón: elevada en la grada, lateral, gran angular."""

import cv2
import numpy as np

from futsal_analista.court import COURT


W, H = 1920, 1080


def camera(k1=-0.25, k2=0.05, focal=W * 0.42):
    # Cámara a 9 m de altura, 6 m detrás de la banda cercana (+y), centrada.
    eye = np.array([0.0, COURT.half_width + 10.0, -10.0])  # z negativa = arriba
    target = np.array([0.0, 0.0, 0.0])
    fwd = target - eye
    fwd /= np.linalg.norm(fwd)
    right = np.array([1.0, 0.0, 0.0])  # +x de la pista a la derecha de la imagen
    down = np.cross(fwd, right)
    down /= np.linalg.norm(down)
    R = np.vstack([right, down, fwd])
    if np.linalg.det(R) < 0:
        R[1] = -R[1]
    t = -R @ eye
    K = np.array([[focal, 0, W / 2], [0, focal, H / 2], [0, 0, 1.0]])
    dist = np.array([k1, k2, 0, 0, 0], float)
    return K, R, t, dist


def project(court_pts, cam):
    K, R, t, dist = cam
    pts = np.asarray(court_pts, float).reshape(-1, 2)
    obj = np.column_stack((pts, np.zeros(len(pts))))
    rvec, _ = cv2.Rodrigues(R)
    img, _ = cv2.projectPoints(obj, rvec, t, K, dist)
    return img.reshape(-1, 2)
