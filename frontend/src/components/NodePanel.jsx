import { useState } from 'react'
import { NODE_CONFIG, RISK_CONFIG, RISK_ORDER } from '../utils/constants'
import { fetchAttackPaths } from '../utils/api'

// ---------------------------------------------------------------------------
// Cluster panel
// ---------------------------------------------------------------------------

/**
 * @param {{
 *   node:              object,          Virtual cluster node (_isCluster=true)
 *   onClose:           () => void,
 *   onToggleCluster:   (id: string) => void,
 *   onExpandAndSelect: (clusterId: string, nodeUid: string) => void,
 * }} props
 */
function ClusterPanel({ node, onClose, onToggleCluster, onExpandAndSelect }) {
  const cluster  = node._clusterData
  const riskCfg  = RISK_CONFIG[node.risk] ?? { color: '#6b7280', label: node.risk }
  const total    = cluster.count
  const children = cluster.child_nodes ?? []  // populated by WorkspacePage when fullGraph loaded

  // Risk bar: count per level → percentage width
  const riskLevels = RISK_ORDER.map(r => ({
    key:   r,
    cfg:   RISK_CONFIG[r],
    count: cluster.risk_summary[r] ?? 0,
    pct:   total > 0 ? ((cluster.risk_summary[r] ?? 0) / total) * 100 : 0,
  })).filter(r => r.count > 0)

  return (
    <div className="absolute top-0 right-0 h-full w-72 flex flex-col bg-[#13151f] border-l border-[#1e2130] overflow-y-auto z-10">

      {/* Header */}
      <div className="flex items-start justify-between p-4 border-b border-[#1e2130]">
        <div className="flex items-center gap-2 min-w-0">
          <span className="text-2xl flex-shrink-0">🏗️</span>
          <div className="min-w-0">
            <div className="font-semibold text-white text-sm leading-tight truncate">
              {cluster.label}
            </div>
            <div className="flex items-center gap-1.5 mt-1">
              <span className="text-xs px-1.5 py-0.5 rounded font-medium"
                style={{ backgroundColor: riskCfg.color + '22', color: riskCfg.color }}>
                {total} subsidiaries
              </span>
              <span className="text-xs text-gray-500 truncate">{cluster.jurisdiction}</span>
            </div>
          </div>
        </div>
        <button onClick={onClose}
          className="text-gray-500 hover:text-gray-300 text-lg leading-none flex-shrink-0 ml-2">
          ✕
        </button>
      </div>

      {/* Risk breakdown bar */}
      <div className="px-4 pt-3 pb-2">
        <div className="text-xs text-gray-500 mb-1.5 uppercase tracking-wide">Risk Breakdown</div>
        <div className="h-2 rounded-full overflow-hidden flex">
          {riskLevels.map(r => (
            <div
              key={r.key}
              style={{ width: `${r.pct}%`, backgroundColor: r.cfg.color }}
              title={`${r.cfg.label}: ${r.count}`}
            />
          ))}
        </div>
        <div className="flex flex-wrap gap-x-3 gap-y-0.5 mt-1.5">
          {riskLevels.map(r => (
            <span key={r.key} className="text-[10px]" style={{ color: r.cfg.color }}>
              {r.count} {r.cfg.label}
            </span>
          ))}
        </div>
      </div>

      {/* Expand / collapse button */}
      <div className="px-4 py-2 border-t border-[#1e2130]">
        <button
          onClick={() => onToggleCluster(node.uid)}
          className={`w-full text-xs py-1.5 px-3 rounded border transition-colors font-medium
            ${node._isExpanded
              ? 'bg-amber-900/50 border-amber-600 text-amber-200 hover:bg-amber-900/80'
              : 'bg-amber-900/30 border-amber-700/50 text-amber-300 hover:bg-amber-900/60 hover:border-amber-500'}`}
        >
          {node._isExpanded ? '▲ Collapse cluster' : '▼ Expand cluster'}
        </button>
      </div>

      {/* Subsidiary list */}
      <div className="px-4 py-2 border-t border-[#1e2130] flex-1">
        <div className="text-xs text-gray-500 mb-1.5 uppercase tracking-wide">
          Subsidiaries
        </div>

        {children.length === 0 ? (
          <p className="text-[11px] text-gray-600 leading-relaxed">
            Expand the cluster to load subsidiary details.
          </p>
        ) : (
          <div className="space-y-0.5 max-h-72 overflow-y-auto">
            {children.map(child => {
              const rc = RISK_CONFIG[child.risk] ?? { color: '#6b7280', label: child.risk }
              return (
                <button
                  key={child.uid}
                  onClick={() => onExpandAndSelect(node.uid, child.uid)}
                  className="w-full flex items-center gap-2 px-2 py-1.5 rounded
                             hover:bg-[#1a1d2e] transition-colors text-left"
                >
                  <span className="text-sm flex-shrink-0">🏗️</span>
                  <span className="text-xs text-gray-300 truncate flex-1">{child.label}</span>
                  <span className="text-[10px] flex-shrink-0 font-medium"
                    style={{ color: rc.color }}>
                    {rc.label}
                  </span>
                </button>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Regular node panel
// ---------------------------------------------------------------------------

/**
 * @param {{
 *   node:              object | null,
 *   onClose:           () => void,
 *   onDelete:          (uid: string) => void,
 *   onToggleCluster:   (id: string) => void,
 *   onExpandAndSelect: (clusterId: string, nodeUid: string) => void,
 *   onFocus:           (uid: string) => void,
 *   focusMode:         boolean,
 * }} props
 */
export default function NodePanel({ node, onClose, onDelete, onToggleCluster, onExpandAndSelect, onFocus, focusMode }) {
  const [attackPaths, setAttackPaths] = useState(null)
  const [loadingPaths, setLoadingPaths] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)

  if (!node) return null

  // Delegate to cluster panel for virtual cluster nodes
  if (node._isCluster) {
    return (
      <ClusterPanel
        node={node}
        onClose={onClose}
        onToggleCluster={onToggleCluster ?? (() => {})}
        onExpandAndSelect={onExpandAndSelect ?? (() => {})}
      />
    )
  }

  const nodeCfg = NODE_CONFIG[node.type] ?? { color: '#6b7280', icon: '?', label: node.type }
  const riskCfg = RISK_CONFIG[node.risk] ?? { color: '#6b7280', label: node.risk }

  const handleAttackPaths = async () => {
    setLoadingPaths(true)
    try {
      const data = await fetchAttackPaths(node.uid)
      setAttackPaths(data)
    } finally {
      setLoadingPaths(false)
    }
  }

  const handleDelete = () => {
    if (!confirmDelete) { setConfirmDelete(true); return }
    onDelete(node.uid)
  }

  const connections = node.neighbors ?? []

  return (
    <div className="absolute top-0 right-0 h-full w-72 flex flex-col bg-[#13151f] border-l border-[#1e2130] overflow-y-auto z-10">

      {/* Header */}
      <div className="flex items-start justify-between p-4 border-b border-[#1e2130]">
        <div className="flex items-center gap-2 min-w-0">
          <span className="text-2xl flex-shrink-0">{nodeCfg.icon}</span>
          <div className="min-w-0">
            <div className="font-semibold text-white text-sm leading-tight truncate">{node.label}</div>
            <div className="flex items-center gap-1.5 mt-1 flex-wrap">
              <span className="text-xs px-1.5 py-0.5 rounded font-medium"
                style={{ backgroundColor: nodeCfg.color + '22', color: nodeCfg.color }}>
                {nodeCfg.label}
              </span>
              <span className="text-xs px-1.5 py-0.5 rounded font-medium"
                style={{ backgroundColor: riskCfg.color + '22', color: riskCfg.color }}>
                {riskCfg.label}
              </span>
            </div>
          </div>
        </div>
        <button onClick={onClose}
          className="text-gray-500 hover:text-gray-300 text-lg leading-none flex-shrink-0 ml-2">
          ✕
        </button>
      </div>

      {/* Risk score */}
      <div className="px-4 pt-3 pb-2">
        <div className="flex items-center justify-between text-xs text-gray-500 mb-1">
          <span>Risk Score</span>
          <span className="font-mono font-bold text-sm" style={{ color: riskCfg.color }}>
            {node.risk_score != null ? node.risk_score.toFixed(2) : '—'} / 10
          </span>
        </div>
        <div className="h-1.5 rounded-full bg-[#1a1d2e] overflow-hidden">
          <div className="h-full rounded-full transition-all"
            style={{
              width: `${((node.risk_score ?? 0) / 10) * 100}%`,
              backgroundColor: riskCfg.color,
            }} />
        </div>
      </div>

      {/* Focus button */}
      <div className="px-4 py-2 border-t border-[#1e2130]">
        <button
          onClick={() => onFocus?.(node.uid)}
          className={`w-full text-xs py-1.5 px-3 rounded border transition-colors
            ${focusMode
              ? 'bg-indigo-900/60 border-indigo-600 text-indigo-300'
              : 'bg-[#1a1d2e] border-[#2d3048] text-gray-400 hover:border-indigo-500 hover:text-indigo-300'}`}
        >
          {focusMode ? '◎ Focused view' : '◎ Focus on this node'}
        </button>
      </div>

      {/* Details */}
      {node.details && (
        <div className="px-4 py-2 border-t border-[#1e2130]">
          <div className="text-xs text-gray-500 mb-1 uppercase tracking-wide">Details</div>
          <p className="text-xs text-gray-300 leading-relaxed">{node.details}</p>
        </div>
      )}

      {/* Metadata */}
      {node.metadata && Object.keys(node.metadata).length > 0 && (
        <div className="px-4 py-2 border-t border-[#1e2130]">
          <div className="text-xs text-gray-500 mb-1 uppercase tracking-wide">Metadata</div>
          <div className="space-y-0.5">
            {Object.entries(node.metadata).map(([k, v]) => (
              <div key={k} className="flex justify-between gap-2 text-xs">
                <span className="text-gray-500 truncate">{k}</span>
                <span className="text-gray-300 font-mono text-right truncate max-w-[55%]">
                  {JSON.stringify(v)}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Connections */}
      <div className="px-4 py-2 border-t border-[#1e2130]">
        <div className="text-xs text-gray-500 mb-1.5 uppercase tracking-wide">
          Connections ({connections.length})
        </div>
        {connections.length === 0
          ? <p className="text-xs text-gray-600">No connections</p>
          : (
            <div className="space-y-1 max-h-36 overflow-y-auto">
              {connections.map(n => {
                const cfg = NODE_CONFIG[n.type] ?? { color: '#6b7280', icon: '?', label: n.type }
                return (
                  <div key={n.uid} className="flex items-center gap-1.5 text-xs">
                    <span>{cfg.icon}</span>
                    <span className="text-gray-300 truncate">{n.label}</span>
                    <span className="ml-auto text-gray-600 flex-shrink-0">{cfg.label}</span>
                  </div>
                )
              })}
            </div>
          )
        }
      </div>

      {/* Attack paths — Company / Subsidiary only */}
      {(node.type === 'company' || node.type === 'subsidiary') && (
        <div className="px-4 py-2 border-t border-[#1e2130]">
          <button
            onClick={handleAttackPaths}
            disabled={loadingPaths}
            className="w-full text-xs py-1.5 px-3 rounded bg-[#1a1d2e] hover:bg-[#21253a]
                       border border-[#2d3048] hover:border-indigo-500
                       text-indigo-400 hover:text-indigo-300 transition-colors disabled:opacity-50"
          >
            {loadingPaths ? 'Loading…' : '⛓ Show Attack Paths'}
          </button>

          {attackPaths && (
            <div className="mt-2 space-y-2">
              {attackPaths.path_count === 0
                ? <p className="text-xs text-gray-600">No high/critical paths found.</p>
                : attackPaths.paths.map((path, i) => (
                    <div key={i} className="text-xs bg-[#1a1d2e] rounded p-2 border border-[#2d3048]">
                      <div className="text-gray-500 mb-1">Path {i + 1}</div>
                      <div className="flex flex-col gap-0.5">
                        {path.map((n, j) => {
                          const rc = RISK_CONFIG[n.risk] ?? { color: '#6b7280' }
                          return (
                            <div key={j} className="flex items-center gap-1">
                              {j > 0 && <span className="text-gray-600">↓</span>}
                              <span className="truncate" style={{ color: rc.color }}>
                                {n.label}
                              </span>
                              <span className="ml-auto font-mono text-gray-600 flex-shrink-0">
                                {n.risk_score?.toFixed(1)}
                              </span>
                            </div>
                          )
                        })}
                      </div>
                    </div>
                  ))
              }
            </div>
          )}
        </div>
      )}

      {/* Delete */}
      <div className="mt-auto px-4 py-3 border-t border-[#1e2130]">
        <button
          onClick={handleDelete}
          onBlur={() => setConfirmDelete(false)}
          className={`w-full text-xs py-1.5 px-3 rounded border transition-colors
            ${confirmDelete
              ? 'bg-red-600 border-red-500 text-white'
              : 'bg-[#1a1d2e] border-[#2d3048] text-red-400 hover:border-red-500 hover:bg-red-950'}`}
        >
          {confirmDelete ? '⚠ Confirm Delete' : '🗑 Delete Node'}
        </button>
      </div>
    </div>
  )
}
