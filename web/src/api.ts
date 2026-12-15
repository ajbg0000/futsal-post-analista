export type Pt = [number, number]

export interface Video {
  id: string
  name: string
  path: string
  fps: number
  n_frames: number
  width: number
  height: number
  created: number
  duration: number
}

export interface CourtGeometry {
  length: number
  width: number
  landmarks: Record<string, Pt>
  lines: Record<string, Pt[]>
}

export interface KeyframeData {
  frame: number
  points: Record<string, Pt>
  lines: Pt[][]
}

export interface CalibrationData {
  court_length: number
  court_width: number
  lens: Record<string, number> | null
  keyframes: KeyframeData[]
}

export interface FitResult {
  ok: boolean
  error?: string
  loo_error_m?: number | null
  inliers?: number
  n_points?: number
  point_errors_m?: Record<string, number>
  lens?: { k1: number; k2: number; focal: number | null } | null
  projected?: Record<string, Pt[]>
}

async function json<T>(r: Response): Promise<T> {
  if (!r.ok) {
    let detail = r.statusText
    try {
      detail = (await r.json()).detail ?? detail
    } catch {
      /* respuesta sin JSON */
    }
    throw new Error(detail)
  }
  return r.json() as Promise<T>
}

export const api = {
  court: () => fetch('/api/court').then(json<CourtGeometry>),
  videos: () => fetch('/api/videos').then(json<Video[]>),
  video: (id: string) => fetch(`/api/videos/${id}`).then(json<Video>),
  register: (path: string) =>
    fetch('/api/videos/register', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path }),
    }).then(json<Video>),
  upload: (file: File) => {
    const fd = new FormData()
    fd.append('file', file)
    return fetch('/api/videos/upload', { method: 'POST', body: fd }).then(json<Video>)
  },
  frameUrl: (id: string, frame: number) => `/api/videos/${id}/frames/${frame}.jpg`,
  calibration: (id: string) => fetch(`/api/videos/${id}/calibration`).then(json<CalibrationData>),
  saveCalibration: (id: string, data: CalibrationData) =>
    fetch(`/api/videos/${id}/calibration`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }).then(json<{ ok: boolean }>),
  fit: (id: string, points: Record<string, Pt>, lines: Pt[][]) =>
    fetch(`/api/videos/${id}/fit`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ points, lines }),
    }).then(json<FitResult>),
}

/** Nombre legible en español de cada punto clave. */
export function landmarkLabel(name: string): string {
  const side = name.startsWith('left_') ? 'izq. ' : name.startsWith('right_') ? 'dcha. ' : ''
  const rest = name.replace(/^(left|right)_/, '')
  const map: Record<string, string> = {
    centre_spot: 'punto central',
    halfway_far: 'línea media · banda lejana',
    halfway_near: 'línea media · banda cercana',
    centre_circle_far: 'círculo central · lejano',
    centre_circle_near: 'círculo central · cercano',
    centre_circle_left: 'círculo central · izquierda',
    centre_circle_right: 'círculo central · derecha',
    corner_far: 'córner lejano',
    corner_near: 'córner cercano',
    post_far: 'poste lejano (base)',
    post_near: 'poste cercano (base)',
    area_goalline_far: 'área · corte con línea de meta (lejano)',
    area_goalline_near: 'área · corte con línea de meta (cercano)',
    area_line_far: 'área · extremo recta 3,16 m (lejano)',
    area_line_near: 'área · extremo recta 3,16 m (cercano)',
    penalty_spot: 'punto de penalti (6 m)',
    second_penalty_spot: 'doble penalti (10 m)',
    second_mark_far: 'marca 5 m del doble penalti (lejana)',
    second_mark_near: 'marca 5 m del doble penalti (cercana)',
    subzone_inner: 'zona de cambios · a 5 m de la media',
    subzone_outer: 'zona de cambios · a 10 m de la media',
  }
  return side + (map[rest] ?? rest)
}
