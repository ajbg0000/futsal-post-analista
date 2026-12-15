import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { CourtGeometry, FitResult, KeyframeData, Pt, Video } from './api'
import { api, landmarkLabel } from './api'
import { CourtDiagram } from './CourtDiagram'

type Mode = 'points' | 'lines'

interface View {
  scale: number
  x: number
  y: number
}

export function Calibrate({ video, onBack }: { video: Video; onBack: () => void }) {
  const [court, setCourt] = useState<CourtGeometry | null>(null)
  const [keyframes, setKeyframes] = useState<Record<number, KeyframeData>>({})
  const [frame, setFrame] = useState(0)
  const [active, setActive] = useState<string | null>('left_corner_far')
  const [mode, setMode] = useState<Mode>('points')
  const [draftLine, setDraftLine] = useState<Pt[]>([])
  const [fit, setFit] = useState<FitResult | null>(null)
  const [status, setStatus] = useState('')
  const [dirty, setDirty] = useState(false)
  const [view, setView] = useState<View>({ scale: 1, x: 0, y: 0 })
  const svgRef = useRef<SVGSVGElement>(null)
  const drag = useRef<{ sx: number; sy: number; vx: number; vy: number } | null>(null)

  useEffect(() => {
    api.court().then(setCourt)
    api.calibration(video.id).then((c) => {
      const map: Record<number, KeyframeData> = {}
      c.keyframes.forEach((k) => (map[k.frame] = k))
      setKeyframes(map)
      const first = c.keyframes[0]?.frame
      if (first !== undefined) setFrame(first)
    })
  }, [video.id])

  const kf: KeyframeData = keyframes[frame] ?? { frame, points: {}, lines: [] }
  const names = useMemo(() => (court ? Object.keys(court.landmarks) : []), [court])
  const placed = useMemo(() => new Set(Object.keys(kf.points)), [kf])

  const update = useCallback(
    (fn: (k: KeyframeData) => KeyframeData) => {
      setKeyframes((all) => {
        const cur = all[frame] ?? { frame, points: {}, lines: [] }
        return { ...all, [frame]: fn(cur) }
      })
      setDirty(true)
    },
    [frame],
  )

  // Ajuste automático al cambiar los puntos (con 4 o más).
  useEffect(() => {
    const n = Object.keys(kf.points).length
    if (n < 4) {
      setFit(n ? { ok: false, error: `Faltan ${4 - n} puntos (mínimo 4, mejor 6 o más)` } : null)
      return
    }
    const t = setTimeout(() => {
      api.fit(video.id, kf.points, kf.lines).then(setFit).catch((e) => setFit({ ok: false, error: String(e) }))
    }, 250)
    return () => clearTimeout(t)
  }, [kf, video.id])

  const toImage = (e: React.MouseEvent): Pt | null => {
    const svg = svgRef.current
    const m = svg?.getScreenCTM()
    if (!svg || !m) return null
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(m.inverse())
    return [Math.round(p.x * 10) / 10, Math.round(p.y * 10) / 10]
  }

  const onImageClick = (e: React.MouseEvent) => {
    if (e.button !== 0 || drag.current) return
    const p = toImage(e)
    if (!p) return
    if (mode === 'lines') {
      setDraftLine((l) => [...l, p])
      return
    }
    if (!active) return
    update((k) => ({ ...k, points: { ...k.points, [active]: p } }))
    // Siguiente punto sin colocar.
    const i = names.indexOf(active)
    const next = [...names.slice(i + 1), ...names.slice(0, i)].find((n) => !(n in kf.points) && n !== active)
    setActive(next ?? null)
  }

  const finishLine = () => {
    if (draftLine.length >= 3) update((k) => ({ ...k, lines: [...k.lines, draftLine] }))
    setDraftLine([])
  }

  const removePoint = (name: string) =>
    update((k) => {
      const points = { ...k.points }
      delete points[name]
      return { ...k, points }
    })

  const save = async () => {
    const list = Object.values(keyframes)
      .filter((k) => Object.keys(k.points).length > 0)
      .sort((a, b) => a.frame - b.frame)
    try {
      await api.saveCalibration(video.id, {
        court_length: 40,
        court_width: 20,
        lens: null,
        keyframes: list,
      })
      setDirty(false)
      setStatus(`Guardado: ${list.length} fotograma(s) clave`)
    } catch (e) {
      setStatus(`Error al guardar: ${e}`)
    }
  }

  const onWheel = (e: React.WheelEvent) => {
    const rect = (e.currentTarget as HTMLElement).getBoundingClientRect()
    const cx = e.clientX - rect.left
    const cy = e.clientY - rect.top
    setView((v) => {
      const scale = Math.min(12, Math.max(1, v.scale * (e.deltaY < 0 ? 1.2 : 1 / 1.2)))
      const k = scale / v.scale
      return { scale, x: cx - (cx - v.x) * k, y: cy - (cy - v.y) * k }
    })
  }

  const onMouseDown = (e: React.MouseEvent) => {
    if (e.button === 2 || e.button === 1) {
      e.preventDefault()
      drag.current = { sx: e.clientX, sy: e.clientY, vx: view.x, vy: view.y }
    }
  }
  const onMouseMove = (e: React.MouseEvent) => {
    const d = drag.current
    if (d) setView((v) => ({ ...v, x: d.vx + e.clientX - d.sx, y: d.vy + e.clientY - d.sy }))
  }
  const onMouseUp = () => {
    setTimeout(() => (drag.current = null), 0)
  }

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).tagName === 'INPUT') return
      if (e.key === 'Escape') setDraftLine([])
      if (e.key === 'Enter' && mode === 'lines') finishLine()
      if (e.key === 'ArrowRight') setFrame((f) => Math.min(video.n_frames - 1, f + (e.shiftKey ? Math.round(video.fps) : 1)))
      if (e.key === 'ArrowLeft') setFrame((f) => Math.max(0, f - (e.shiftKey ? Math.round(video.fps) : 1)))
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const keyframeList = Object.values(keyframes)
    .filter((k) => Object.keys(k.points).length > 0)
    .sort((a, b) => a.frame - b.frame)
  const fmt = (f: number) => {
    const s = f / video.fps
    return `${Math.floor(s / 60)}:${(s % 60).toFixed(1).padStart(4, '0')}`
  }
  const projPath = (pts: Pt[]) => pts.map((p, i) => `${i ? 'L' : 'M'}${p[0]} ${p[1]}`).join('')

  return (
    <div className="calibrate">
      <header className="bar">
        <button onClick={onBack}>← Biblioteca</button>
        <h2>{video.name}</h2>
        <span className="muted">
          {video.width}×{video.height} · {video.fps.toFixed(2)} fps · {fmt(video.n_frames)}
        </span>
        <span className="spacer" />
        {status && <span className="muted">{status}</span>}
        <button className="primary" onClick={save} disabled={!dirty}>
          Guardar calibración
        </button>
      </header>

      <div className="frame-nav">
        <button onClick={() => setFrame((f) => Math.max(0, f - Math.round(video.fps)))}>−1 s</button>
        <button onClick={() => setFrame((f) => Math.max(0, f - 1))}>−1</button>
        <input
          type="range"
          min={0}
          max={video.n_frames - 1}
          value={frame}
          onChange={(e) => setFrame(Number(e.target.value))}
        />
        <button onClick={() => setFrame((f) => Math.min(video.n_frames - 1, f + 1))}>+1</button>
        <button onClick={() => setFrame((f) => Math.min(video.n_frames - 1, f + Math.round(video.fps)))}>+1 s</button>
        <span className="mono">
          fotograma {frame} · {fmt(frame)}
        </span>
      </div>

      <div className="workspace">
        <div
          className="stage"
          onWheel={onWheel}
          onMouseDown={onMouseDown}
          onMouseMove={onMouseMove}
          onMouseUp={onMouseUp}
          onMouseLeave={onMouseUp}
          onContextMenu={(e) => e.preventDefault()}
        >
          <div
            className="stage-inner"
            style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.scale})` }}
          >
            <img src={api.frameUrl(video.id, frame)} alt={`Fotograma ${frame}`} draggable={false} />
            <svg
              ref={svgRef}
              viewBox={`0 0 ${video.width} ${video.height}`}
              className="overlay"
              onClick={onImageClick}
            >
              {fit?.ok &&
                Object.entries(fit.projected ?? {}).map(([k, pts]) => (
                  <path key={k} d={projPath(pts)} fill="none" stroke="#00e5ff" strokeWidth={2.5 / view.scale} opacity={0.85} />
                ))}
              {kf.lines.map((l, i) => (
                <path key={i} d={projPath(l)} fill="none" stroke="#b388ff" strokeWidth={2 / view.scale} strokeDasharray="6 4" />
              ))}
              {draftLine.length > 0 && (
                <path d={projPath(draftLine)} fill="none" stroke="#b388ff" strokeWidth={2 / view.scale} />
              )}
              {[...kf.lines.flat(), ...draftLine].map((p, i) => (
                <circle key={`l${i}`} cx={p[0]} cy={p[1]} r={4 / view.scale} fill="#b388ff" />
              ))}
              {Object.entries(kf.points).map(([name, p]) => {
                const err = fit?.point_errors_m?.[name]
                const bad = err !== undefined && err > 0.5
                return (
                  <g key={name}>
                    <circle cx={p[0]} cy={p[1]} r={7 / view.scale} fill="none" stroke={bad ? '#ff5a5a' : '#ffcc33'} strokeWidth={2.5 / view.scale} />
                    <text x={p[0] + 10 / view.scale} y={p[1] - 10 / view.scale} fontSize={15 / view.scale} fill="#fff" stroke="#000" strokeWidth={3 / view.scale} paintOrder="stroke">
                      {landmarkLabel(name)}
                    </text>
                  </g>
                )
              })}
            </svg>
          </div>
          <div className="hint">
            Rueda: zoom · botón derecho: mover · ←/→: fotograma (Mayús: 1 s)
            {mode === 'lines' && ' · Enter: terminar línea · Esc: descartar'}
          </div>
        </div>

        <aside className="side">
          <div className="tabs">
            <button className={mode === 'points' ? 'on' : ''} onClick={() => setMode('points')}>
              Puntos clave
            </button>
            <button className={mode === 'lines' ? 'on' : ''} onClick={() => setMode('lines')}>
              Líneas rectas (lente)
            </button>
          </div>

          {court && (
            <CourtDiagram
              court={court}
              active={active}
              placed={placed}
              errors={fit?.point_errors_m}
              onPick={(n) => {
                setActive(n)
                setMode('points')
              }}
            />
          )}

          {mode === 'points' ? (
            <p className="muted small">
              Elige un punto en la pista y haz clic en su posición en el fotograma.
              {active ? (
                <>
                  {' '}Activo: <b>{landmarkLabel(active)}</b>
                </>
              ) : (
                ' Ningún punto activo.'
              )}
            </p>
          ) : (
            <p className="muted small">
              Haz clic en 5-10 puntos a lo largo de una marca que sea recta en la pista (banda, línea media, línea
              de meta) y pulsa Enter. Con 3 o más líneas se corrige la distorsión gran angular.
              <br />
              <button onClick={finishLine} disabled={draftLine.length < 3}>
                Terminar línea ({draftLine.length} pts)
              </button>{' '}
              <button onClick={() => update((k) => ({ ...k, lines: [] }))} disabled={!kf.lines.length}>
                Borrar líneas ({kf.lines.length})
              </button>
            </p>
          )}

          <div className={`fit ${fit?.ok ? 'ok' : fit ? 'bad' : ''}`}>
            {!fit && 'Coloca al menos 4 puntos para ajustar la homografía.'}
            {fit && !fit.ok && fit.error}
            {fit?.ok && (
              <>
                Error leave-one-out:{' '}
                <b>{fit.loo_error_m == null ? 'desconocido (solo 4 puntos)' : `${fit.loo_error_m.toFixed(2)} m`}</b>
                {' · '}inliers {fit.inliers}/{fit.n_points}
                {fit.lens && (
                  <div className="small">
                    Lente: k1 {fit.lens.k1.toFixed(3)} · k2 {fit.lens.k2.toFixed(3)}
                  </div>
                )}
              </>
            )}
          </div>

          <table className="points">
            <tbody>
              {Object.keys(kf.points).map((n) => (
                <tr key={n} className={n === active ? 'on' : ''}>
                  <td onClick={() => setActive(n)}>{landmarkLabel(n)}</td>
                  <td className="mono">{fit?.point_errors_m?.[n]?.toFixed(2) ?? '–'} m</td>
                  <td>
                    <button className="link" onClick={() => removePoint(n)} title="Quitar">
                      ✕
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          <h3>Fotogramas clave</h3>
          <ul className="keyframes">
            {keyframeList.map((k) => (
              <li key={k.frame} className={k.frame === frame ? 'on' : ''}>
                <button className="link" onClick={() => setFrame(k.frame)}>
                  {fmt(k.frame)} (f{k.frame}) · {Object.keys(k.points).length} puntos
                </button>
              </li>
            ))}
            {!keyframeList.length && <li className="muted small">Ninguno todavía.</li>}
          </ul>
          <p className="muted small">
            Con cámara móvil, calibra un fotograma clave al principio de cada jugada y cada 3-4 s si la cámara gira.
          </p>
        </aside>
      </div>
    </div>
  )
}
