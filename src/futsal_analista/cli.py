"""Línea de comandos: ``futsal <orden>``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2


def _read_frame(video: str, frame: int):
    cap = cv2.VideoCapture(video)
    if not cap.isOpened():
        raise SystemExit(f"No se puede abrir el vídeo: {video}")
    cap.set(cv2.CAP_PROP_POS_FRAMES, frame)
    ok, image = cap.read()
    fps = cap.get(cv2.CAP_PROP_FPS)
    cap.release()
    if not ok:
        raise SystemExit(f"No se pudo leer el fotograma {frame}")
    return image, fps


def cmd_court(args):
    from .plot import save_court_diagram
    from .court import Court

    save_court_diagram(args.output, Court(args.length, args.width))
    print(f"Diagrama guardado en {args.output}")


def cmd_landmarks(args):
    from .court import Court

    for name, (x, y) in Court(args.length, args.width).landmarks().items():
        print(f"{name:32s} x={x:+7.2f}  y={y:+7.2f}")


def cmd_frame(args):
    image, fps = _read_frame(args.video, args.frame)
    cv2.imwrite(args.output, image)
    h, w = image.shape[:2]
    print(f"Fotograma {args.frame} ({w}x{h}, {fps:.2f} fps) guardado en {args.output}")


def cmd_check(args):
    from .calibration import (
        CalibrationError,
        estimate_lens,
        fit_court,
        draw_overlay,
        load_calibration,
        save_calibration,
    )

    cal = load_calibration(args.calibration)
    lens = cal.get_lens()
    if args.estimate_lens:
        lines = [l for k in cal.keyframes for l in k.lines]
        lens = estimate_lens(lines, cal.width, cal.height)
        cal.lens = {"k1": lens.k1, "k2": lens.k2, "focal": lens.focal}
        save_calibration(cal, args.calibration)
        print(f"Lente estimada: k1={lens.k1:+.4f} k2={lens.k2:+.4f} (guardada)")
    report = []
    status = 0
    for k in cal.keyframes:
        try:
            fit = fit_court(k.points, cal.court, lens, max_error_m=args.max_error)
        except CalibrationError as exc:
            report.append({"frame": k.frame, "ok": False, "error": str(exc)})
            status = 1
            continue
        report.append(
            {
                "frame": k.frame,
                "ok": True,
                "loo_error_m": None if not fit.error_known else round(fit.residual_m, 3),
                "inliers": f"{fit.n_inliers}/{fit.n_points}",
                "worst_point": max(fit.point_errors_m, key=fit.point_errors_m.get),
            }
        )
        if args.video and args.output_dir:
            image, _ = _read_frame(args.video, k.frame)
            out = Path(args.output_dir) / f"overlay_{k.frame:06d}.png"
            out.parent.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(out), draw_overlay(image, fit, cal.court, k.points))
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return status


def cmd_serve(args):
    import uvicorn
    from .api import create_app

    print(f"Abriendo http://{args.host}:{args.port}  (datos en {Path(args.data).resolve()})")
    uvicorn.run(create_app(args.data), host=args.host, port=args.port)


def main(argv=None):
    p = argparse.ArgumentParser(prog="futsal", description="Análisis de fútbol sala")
    sub = p.add_subparsers(dest="cmd", required=True)

    def dims(sp):
        sp.add_argument("--length", type=float, default=40.0)
        sp.add_argument("--width", type=float, default=20.0)

    sp = sub.add_parser("court", help="Diagrama de la pista con los puntos clave")
    sp.add_argument("-o", "--output", default="pista.png")
    dims(sp)
    sp.set_defaults(func=cmd_court)

    sp = sub.add_parser("landmarks", help="Lista los puntos clave y sus coordenadas")
    dims(sp)
    sp.set_defaults(func=cmd_landmarks)

    sp = sub.add_parser("frame", help="Extrae un fotograma del vídeo")
    sp.add_argument("video")
    sp.add_argument("--frame", type=int, default=0)
    sp.add_argument("-o", "--output", default="frame.png")
    sp.set_defaults(func=cmd_frame)

    sp = sub.add_parser("check", help="Valida una calibración y dibuja la pista encima")
    sp.add_argument("calibration")
    sp.add_argument("--video")
    sp.add_argument("--output-dir")
    sp.add_argument("--max-error", type=float, default=0.5)
    sp.add_argument("--estimate-lens", action="store_true",
                    help="Estima k1/k2 con las líneas rectas guardadas en la calibración")
    sp.set_defaults(func=cmd_check)

    sp = sub.add_parser("serve", help="Arranca el backend y la interfaz web")
    sp.add_argument("--data", default="data")
    sp.add_argument("--host", default="127.0.0.1",
                    help="0.0.0.0 para abrirlo desde otros dispositivos de tu red")
    sp.add_argument("--port", type=int, default=8765)
    sp.set_defaults(func=cmd_serve)

    args = p.parse_args(argv)
    return args.func(args) or 0


if __name__ == "__main__":
    sys.exit(main())
