import { RISK_CONFIG } from '../utils/constants'

const GROUP_BY_OPTIONS = [
  { value: 'jurisdiction', label: 'By Jurisdiction' },
  { value: 'risk',         label: 'By Risk Level'  },
  { value: 'type',         label: 'By Node Type'   },
]

/**
 * ClusterControls — sidebar section for managing cluster visibility.
 *
 * Rendered only when the project graph is large enough to be clustered
 * (canCluster=true).  Provides:
 *   - Auto-cluster toggle (switch between clustered and full view)
 *   - Grouping strategy dropdown
 *   - Expand All / Collapse All shortcuts
 *   - Per-cluster row with risk indicator and individual toggle
 *
 * @param {{
 *   clusters:              object[],
 *   expandedClusters:      Set<string>,
 *   isClusteredView:       boolean,
 *   autoClustered:         boolean,
 *   groupBy:               string,
 *   onToggleCluster:       (id: string) => void,
 *   onExpandAll:           () => void,
 *   onCollapseAll:         () => void,
 *   onSetAutoClustered:    (val: boolean) => void,
 *   onSetGroupBy:          (val: string) => void,
 * }} props
 */
export default function ClusterControls({
  clusters,
  expandedClusters,
  isClusteredView,
  autoClustered,
  groupBy,
  onToggleCluster,
  onExpandAll,
  onCollapseAll,
  onSetAutoClustered,
  onSetGroupBy,
}) {
  const allExpanded  = clusters.length > 0 && clusters.every(c => expandedClusters.has(c.id))
  const noneExpanded = clusters.every(c => !expandedClusters.has(c.id))

  return (
    <div className="space-y-2">

      {/* Auto-cluster toggle */}
      <div className="flex items-center justify-between">
        <span className="text-[11px] text-gray-400">Auto-cluster large graphs</span>
        <button
          role="switch"
          aria-checked={autoClustered}
          onClick={() => onSetAutoClustered(!autoClustered)}
          className={`
            relative inline-flex w-8 h-4 rounded-full border transition-colors flex-shrink-0
            focus:outline-none
            ${autoClustered
              ? 'bg-amber-600 border-amber-500'
              : 'bg-[#1a1d2e] border-[#2d3048]'}
          `}
        >
          <span
            className={`
              absolute top-0.5 w-3 h-3 rounded-full bg-white shadow transition-transform
              ${autoClustered ? 'translate-x-4' : 'translate-x-0.5'}
            `}
          />
        </button>
      </div>

      {/* Grouping strategy — only when auto-cluster is on */}
      {autoClustered && (
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] text-gray-400 flex-shrink-0">Group by</span>
          <select
            value={groupBy}
            onChange={e => onSetGroupBy(e.target.value)}
            className="flex-1 text-[10px] bg-[#1a1d2e] border border-[#2d3048]
                       text-gray-300 rounded px-1.5 py-1
                       focus:outline-none focus:border-indigo-600"
          >
            {GROUP_BY_OPTIONS.map(opt => (
              <option key={opt.value} value={opt.value}>{opt.label}</option>
            ))}
          </select>
        </div>
      )}

      {/* Expand All / Collapse All — only when clustering is active */}
      {isClusteredView && clusters.length > 0 && (
        <div className="flex gap-1.5">
          <button
            onClick={onExpandAll}
            disabled={allExpanded}
            className="flex-1 text-[10px] py-1 px-2 rounded
                       bg-[#1a1d2e] border border-[#2d3048]
                       text-gray-400 hover:text-gray-200 hover:border-[#4a4f7a]
                       disabled:opacity-40 disabled:cursor-not-allowed
                       transition-colors"
          >
            Expand All
          </button>
          <button
            onClick={onCollapseAll}
            disabled={noneExpanded}
            className="flex-1 text-[10px] py-1 px-2 rounded
                       bg-[#1a1d2e] border border-[#2d3048]
                       text-gray-400 hover:text-gray-200 hover:border-[#4a4f7a]
                       disabled:opacity-40 disabled:cursor-not-allowed
                       transition-colors"
          >
            Collapse All
          </button>
        </div>
      )}

      {/* Per-cluster list */}
      {isClusteredView && clusters.length > 0 && (
        <div className="space-y-1">
          {clusters.map(cluster => {
            const isExpanded  = expandedClusters.has(cluster.id)
            const highestRisk = ['critical', 'high', 'medium', 'low']
              .find(r => (cluster.risk_summary[r] ?? 0) > 0) ?? 'low'
            const riskColor   = RISK_CONFIG[highestRisk]?.color ?? '#6b7280'

            return (
              <div
                key={cluster.id}
                className="flex items-center gap-2 px-2 py-1.5 rounded
                           bg-[#1a1d2e] border border-[#1e2130]"
              >
                {/* Risk dot */}
                <span
                  className="w-2 h-2 rounded-full flex-shrink-0"
                  style={{ backgroundColor: riskColor }}
                  title={`Highest risk: ${highestRisk}`}
                />

                {/* Name + count */}
                <div className="flex-1 min-w-0">
                  <div className="text-[10px] text-gray-300 truncate leading-tight">
                    {cluster.label}
                  </div>
                  <div className="text-[9px] text-gray-600 leading-none mt-0.5">
                    {cluster.count} subsidiaries
                  </div>
                </div>

                {/* Expand / collapse toggle */}
                <button
                  onClick={() => onToggleCluster(cluster.id)}
                  title={isExpanded ? 'Collapse' : 'Expand'}
                  className={`
                    flex-shrink-0 text-[9px] px-1.5 py-0.5 rounded border transition-colors
                    ${isExpanded
                      ? 'bg-amber-900/40 border-amber-700/60 text-amber-300 hover:bg-amber-900/70'
                      : 'bg-[#13151f] border-[#2d3048] text-gray-500 hover:text-gray-300 hover:border-[#4a4f7a]'}
                  `}
                >
                  {isExpanded ? '▲' : '▼'}
                </button>
              </div>
            )
          })}
        </div>
      )}

      {/* Message when auto-cluster is off */}
      {!autoClustered && (
        <p className="text-[10px] text-gray-600 leading-relaxed">
          Full graph loaded. Enable auto-cluster to group subsidiaries by jurisdiction.
        </p>
      )}
    </div>
  )
}
