import { EDGE_CONFIG } from '../utils/constants'

export default function EdgeLegend() {
  return (
    <div className="flex flex-col gap-1.5">
      {Object.entries(EDGE_CONFIG).map(([type, cfg]) => (
        <div key={type} className="flex items-center gap-2">
          {/* Coloured line with optional dash */}
          <svg width="28" height="10" className="flex-shrink-0">
            <line
              x1="0" y1="5" x2="28" y2="5"
              stroke={cfg.color}
              strokeWidth="1.5"
              strokeDasharray={cfg.dashed ? '4,3' : undefined}
            />
            {/* Arrowhead */}
            <polygon
              points="22,2 28,5 22,8"
              fill={cfg.color}
            />
          </svg>
          <span className="text-xs text-gray-400">{cfg.label}</span>
        </div>
      ))}
    </div>
  )
}
