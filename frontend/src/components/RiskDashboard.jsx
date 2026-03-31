import { RISK_CONFIG, RISK_ORDER } from '../utils/constants'

const KEYS = { critical: 'critical_count', high: 'high_count', medium: 'medium_count', low: 'low_count' }

/**
 * @param {{
 *   summary: {total_nodes:number, critical_count:number, high_count:number, medium_count:number, low_count:number} | null,
 *   activeRisk: string | null,
 *   onFilter: (risk: string | null) => void,
 * }} props
 */
export default function RiskDashboard({ summary, activeRisk, onFilter }) {
  if (!summary) {
    return (
      <div className="grid grid-cols-2 gap-2">
        {RISK_ORDER.map(r => (
          <div key={r} className="h-16 rounded bg-[#1a1d2e] animate-pulse" />
        ))}
      </div>
    )
  }

  return (
    <div className="grid grid-cols-2 gap-2">
      {RISK_ORDER.map(level => {
        const cfg   = RISK_CONFIG[level]
        const count = summary[KEYS[level]] ?? 0
        const active = activeRisk === level

        return (
          <button
            key={level}
            onClick={() => onFilter(active ? null : level)}
            className={`
              text-left rounded p-2 border-l-4 transition-all
              bg-[#1a1d2e] hover:bg-[#21253a]
              ${active ? 'ring-1 ring-white/20' : ''}
            `}
            style={{ borderLeftColor: cfg.color }}
          >
            <div className="text-2xl font-bold leading-none" style={{ color: cfg.color }}>
              {count}
            </div>
            <div className="text-xs text-gray-400 mt-0.5">{cfg.label}</div>
          </button>
        )
      })}
    </div>
  )
}
