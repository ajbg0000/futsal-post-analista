# futsal-analista

MVP personal, privado y sin ánimo de lucro para analizar vídeos de partidos de
fútbol sala (pista FIFA 40 x 20 m). Usa [pitch-replay](https://github.com/Sujar-Henry/pitch-replay)
(MIT) como motor de detección, tracking y visor, y añade la capa de fútbol sala.

## Estado

| Hito | Contenido | Estado |
| --- | --- | --- |
| 1 | Pista 40x20, puntos clave, corrección de lente, homografía con validación | Hecho |
| 2 | Tracking en sala: equipos (CIELAB), balón (SAHI + Kalman) | Pendiente |
| 3 | Eventos y métricas: pases, tiros, xG sala, pérdidas por zona, físicas, KDE | Pendiente |
| 4 | Backend FastAPI + UI React | En curso: biblioteca y calibración por clic |
| 5 | App de escritorio con Tauri | Pendiente |

## Instalación (Windows, Python 3.12)

```powershell
# Requiere uv: https://docs.astral.sh/uv/
git clone https://github.com/ajbg0000/futsal-post-analista.git
cd futsal-post-analista
uv venv --python 3.12
uv pip install -e ".[dev]"
uv run pytest -q
```

Para usar la GPU (NVIDIA) en los hitos siguientes, instala PyTorch con CUDA
según https://pytorch.org/get-started/locally/.

## Interfaz web (calibración por clic)

```powershell
uv run futsal serve --data data
```

Abre http://127.0.0.1:8765, añade el vídeo (subiéndolo o con su ruta en el
disco) y entra en él:

1. Busca un fotograma con la barra o con ←/→ (Mayús: saltos de 1 s).
2. Elige un punto en el diagrama de la pista y haz clic donde está en la imagen.
   Rueda para hacer zoom y botón derecho para mover. Al colocar 4 o más puntos,
   la pista se dibuja encima (en cian) y ves el error en metros.
3. Si la imagen está curvada (gran angular), en «Líneas rectas» marca 5-10
   puntos sobre 3 o más líneas rectas de la pista.
4. Con cámara móvil, repite en varios fotogramas clave (inicio de cada jugada y
   cada 3-4 s si la cámara gira) y pulsa «Guardar calibración».

Para abrirla desde el móvil o el portátil en tu red: `--host 0.0.0.0`.
La UI ya compilada está en `web/dist`; para tocarla: `cd web && npm install && npm run dev`.

## Calibrar desde la línea de comandos (hito 1)

1. `uv run futsal court -o pista.png`: diagrama con el nombre de cada punto clave.
   Convención: banda cercana a la cámara abajo (+y), portería derecha en x = +20.
2. `uv run futsal frame partido.mp4 --frame 0 -o frame.png`: saca un fotograma.
3. Anota en un JSON los píxeles de al menos 4 puntos (mejor 6 o más, repartidos
   por la pista y sin tres alineados). Si el objetivo es gran angular, añade en
   `lines` 3 o más líneas rectas (banda, línea media, líneas de meta) con 5 a 10
   puntos cada una. Ver `examples/calibracion_ejemplo.json`.
4. `uv run futsal check cal.json --estimate-lens --video partido.mp4 --output-dir build/check`:
   estima la lente, valida (error leave-one-out ≤ 0,5 m) y dibuja la pista
   proyectada sobre el fotograma para revisarla a ojo.

Si un fotograma no pasa, el informe dice qué punto revisar. La calibración por
clic llegará en la interfaz web (hito 4).

## Coordenadas y zonas

- Metros, origen en el centro; x en [-20, 20], y en [-10, 10].
- Zonas longitudinales según el equipo que ataca: iniciación 0-13 m,
  elaboración 13-27 m, finalización 27-40 m.
- Carriles: ala izquierda, eje (tercio central) y ala derecha, vistos desde el
  atacante.
- Área de 6 m reglamentaria (cuartos de círculo desde el exterior de los postes
  y recta de 3,16 m), penalti a 6 m y doble penalti a 10 m.

## Licencia

MIT. Ver `LICENSE` (incluye el aviso de pitch-replay).
