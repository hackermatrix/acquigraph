import { NODE_CONFIG, NODE_TYPES } from '../utils/constants'

/**
 * @param {{
 *   activeTypes: string[],
 *   onToggle: (type: string) => void,
 *   onReset: () => void,
 * }} props
 */
export default function FilterBar({ activeTypes, onToggle, onReset }) {
  const allActive = activeTypes.length === 0

  return (
    <div className="flex flex-wrap gap-1.5">
      <button
        onClick={onReset}
        className={`
          px-2.5 py-0.5 rounded-full text-xs font-medium border transition-colors
          ${allActive
            ? 'bg-indigo-600 border-indigo-500 text-white'
            : 'bg-[#1a1d2e] border-[#2d3048] text-gray-400 hover:border-indigo-500 hover:text-gray-200'}
        `}
      >
        All
      </button>

      {NODE_TYPES.map(type => {
        const cfg    = NODE_CONFIG[type]
        const active = activeTypes.includes(type)

        return (
          <button
            key={type}
            onClick={() => onToggle(type)}
            className={`
              px-2.5 py-0.5 rounded-full text-xs font-medium border transition-colors
              ${active
                ? 'text-white'
                : 'bg-[#1a1d2e] border-[#2d3048] text-gray-400 hover:text-gray-200'}
            `}
            style={active
              ? { backgroundColor: cfg.color + '33', borderColor: cfg.color, color: cfg.color }
              : {}}
          >
            {cfg.icon} {cfg.label}
          </button>
        )
      })}
    </div>
  )
}
