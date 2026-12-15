import { useEffect, useState } from 'react'
import type { Video } from './api'
import { api } from './api'
import { Calibrate } from './Calibrate'

function Library({ onOpen }: { onOpen: (v: Video) => void }) {
  const [videos, setVideos] = useState<Video[]>([])
  const [path, setPath] = useState('')
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')

  const refresh = () => api.videos().then(setVideos).catch((e) => setError(String(e)))
  useEffect(() => {
    refresh()
  }, [])

  const run = async (label: string, fn: () => Promise<Video>) => {
    setBusy(label)
    setError('')
    try {
      await fn()
      await refresh()
    } catch (e) {
      setError(String(e))
    } finally {
      setBusy('')
    }
  }

  return (
    <div className="library">
      <header className="bar">
        <h1>Futsal analista</h1>
        <span className="muted">Pista 40 × 20 m</span>
      </header>

      <section className="card">
        <h2>Añadir partido</h2>
        <div className="row">
          <label className="file">
            Subir vídeo
            <input
              type="file"
              accept="video/*"
              onChange={(e) => {
                const f = e.target.files?.[0]
                if (f) run(`Subiendo ${f.name}…`, () => api.upload(f))
                e.target.value = ''
              }}
            />
          </label>
          <span className="muted">o ruta en este equipo:</span>
          <input
            className="grow"
            placeholder="C:\Users\...\partido.mp4"
            value={path}
            onChange={(e) => setPath(e.target.value)}
          />
          <button disabled={!path} onClick={() => run('Registrando…', () => api.register(path))}>
            Añadir
          </button>
        </div>
        {busy && <p className="muted">{busy}</p>}
        {error && <p className="error">{error}</p>}
      </section>

      <section className="card">
        <h2>Partidos</h2>
        {!videos.length && <p className="muted">Todavía no hay vídeos.</p>}
        <div className="grid">
          {videos.map((v) => (
            <button key={v.id} className="video" onClick={() => onOpen(v)}>
              <img src={api.frameUrl(v.id, Math.min(v.n_frames - 1, Math.round(v.fps * 5)))} alt="" />
              <b>{v.name}</b>
              <span className="muted small">
                {Math.floor(v.duration / 60)}:{String(Math.round(v.duration % 60)).padStart(2, '0')} ·{' '}
                {v.width}×{v.height}
              </span>
            </button>
          ))}
        </div>
      </section>
    </div>
  )
}

export default function App() {
  const [video, setVideo] = useState<Video | null>(null)
  return video ? <Calibrate video={video} onBack={() => setVideo(null)} /> : <Library onOpen={setVideo} />
}
