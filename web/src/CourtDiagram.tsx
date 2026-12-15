import type { CourtGeometry, Pt } from './api'
import { landmarkLabel } from './api'

interface Props {
  court: CourtGeometry
  active: string | null
  placed: Set<string>
  errors?: Record<string, number>
  onPick: (name: string) => void
}

const PAD = 2

/** Vista cenital de la pista (metros) con los puntos clave seleccionables. */
export function CourtDiagram({ court, active, placed, errors, onPick }: Props) {
  const L = court.length / 2
  const W = court.width / 2
  const path = (pts: Pt[]) => pts.map((p, i) => `${i ? 'L' : 'M'}${p[0]} ${p[1]}`).join('')
  return (
    <svg
      className="court-diagram"
      viewBox={`${-L - PAD} ${-W - PAD} ${court.length + 2 * PAD} ${court.width + 2 * PAD}`}
      role="img"
      aria-label="Pista de fútbol sala con puntos clave"
    >
      <rect x={-L - PAD} y={-W - PAD} width={court.length + 2 * PAD} height={court.width + 2 * PAD} fill="#2f5d8a" />
      {Object.entries(court.lines).map(([k, pts]) => (
        <path key={k} d={path(pts)} fill="none" stroke="#e8e8e8" strokeWidth={0.12} />
      ))}
      {Object.entries(court.landmarks).map(([name, [x, y]]) => {
        const isActive = name === active
        const isPlaced = placed.has(name)
        const err = errors?.[name]
        const bad = err !== undefined && err > 0.5
        return (
          <g key={name} onClick={() => onPick(name)} style={{ cursor: 'pointer' }}>
            <title>{landmarkLabel(name)}{err !== undefined ? ` · error ${err.toFixed(2)} m` : ''}</title>
            <circle cx={x} cy={y} r={0.9} fill="transparent" />
            <circle
              cx={x}
              cy={y}
              r={isActive ? 0.55 : 0.4}
              fill={isPlaced ? (bad ? '#ff5a5a' : '#ffcc33') : 'none'}
              stroke={isActive ? '#ffffff' : '#ffcc33'}
              strokeWidth={isActive ? 0.25 : 0.15}
            />
          </g>
        )
      })}
      <text x={0} y={W + 1.5} fontSize={0.9} textAnchor="middle" fill="#cfd8e3">
        banda cercana (cámara)
      </text>
    </svg>
  )
}
