import { useState, useEffect } from 'react'
import { useGraph }      from '../hooks/useGraph'
import Graph             from '../components/Graph'
import NodePanel         from '../components/NodePanel'
import RiskDashboard     from '../components/RiskDashboard'
import SearchBar         from '../components/SearchBar'
import FilterBar         from '../components/FilterBar'
import EdgeLegend        from '../components/EdgeLegend'
import AddNodeModal      from '../components/AddNodeModal'
import AddEdgeModal      from '../components/AddEdgeModal'
import ClusterControls   from '../components/ClusterControls'

/**
 * WorkspacePage — the full graph editor for a single project.
 *
 * All API calls are scoped to the project via useGraph(project.uid),
 * which fetches from /api/projects/{uid}/graph and
 * /api/projects/{uid}/risk/summary.
 *
 * @param {{
 *   project:          object,   Full ProjectResponse (uid, name, ticker, …)
 *   onBackToProjects: () => void,
 * }} props
 */
export default function WorkspacePage({ project, onBackToProjects }) {
  const {
    nodes, edges,
    riskSummary,
    loading, error,
    selectedNode, setSelectedNode,
    search, setSearch,
    activeTypes, toggleType, resetTypes,
    activeRisk, setActiveRisk,
    filteredNodes, filteredEdges,
    refreshGraph,
    addNode, deleteNode,
    addEdge,
    propagateRisk,
    exportGraph,
    // Cluster-specific
    isClusteredView,
    expandedClusters,
    toggleCluster,
    expandAll,
    collapseAll,
    clusters,
    fullGraphNodes,
    autoClustered,
    setAutoClustered,
    canCluster,
    totalNodeCount,
    groupBy,
    setGroupBy,
    focusMode,
    activateFocus,
    deactivateFocus,
  } = useGraph(project.uid)

  const [showAddNode,  setShowAddNode]  = useState(false)
  const [showAddEdge,  setShowAddEdge]  = useState(false)
  const [propagating,  setPropagating]  = useState(false)
  // UID to auto-select after a cluster is expanded
  const [pendingSelectUid, setPendingSelectUid] = useState(null)

  const handlePropagateRisk = async () => {
    setPropagating(true)
    try { await propagateRisk() } finally { setPropagating(false) }
  }

  // Auto-select a node once it becomes visible (after cluster expansion)
  useEffect(() => {
    if (!pendingSelectUid) return
    const target = filteredNodes.find(n => n.uid === pendingSelectUid)
    if (target) {
      handleSelectNode(target)
      setPendingSelectUid(null)
    }
  }, [filteredNodes, pendingSelectUid]) // eslint-disable-line react-hooks/exhaustive-deps

  const handleSelectNode = (node) => {
    if (!node) { setSelectedNode(null); return }

    if (node._isCluster) {
      // Enrich cluster with child node objects if fullGraph is loaded
      const childNodes = fullGraphNodes
        ? (node._clusterData.child_uids
            .map(uid => fullGraphNodes.find(n => n.uid === uid))
            .filter(Boolean))
        : []
      setSelectedNode({
        ...node,
        _clusterData: { ...node._clusterData, child_nodes: childNodes },
      })
      return
    }

    const neighbors = edges
      .filter(e => e.source_uid === node.uid || e.target_uid === node.uid)
      .map(e => {
        const uid = e.source_uid === node.uid ? e.target_uid : e.source_uid
        return nodes.find(n => n.uid === uid)
      })
      .filter(Boolean)
    setSelectedNode({ ...node, neighbors })
  }

  /** Expand a cluster and then select a specific child node. */
  const handleExpandAndSelect = async (clusterId, nodeUid) => {
    if (!expandedClusters.has(clusterId)) {
      await toggleCluster(clusterId)
    }
    setPendingSelectUid(nodeUid)
  }

  return (
    <div className="flex h-screen overflow-hidden bg-[#0f1117] text-gray-200">

      {/* ---------------------------------------------------------------- */}
      {/* Sidebar                                                          */}
      {/* ---------------------------------------------------------------- */}
      <aside className="w-[280px] flex-shrink-0 flex flex-col bg-[#13151f] border-r border-[#1e2130] overflow-y-auto">

        {/* Header — project name + back link */}
        <div className="px-4 py-3.5 border-b border-[#1e2130]">
          <div className="flex items-center gap-2">
            <span className="text-xl flex-shrink-0 select-none">🕸</span>

            <div className="flex-1 min-w-0">
              <div className="font-bold text-white text-sm tracking-wide truncate">
                {project.name}
              </div>
              <div className="flex items-center gap-1.5 mt-0.5">
                {project.ticker ? (
                  <span className="text-[9px] font-mono px-1 py-0 rounded bg-indigo-900/40 text-indigo-400 border border-indigo-800/40 leading-4">
                    {project.ticker}
                  </span>
                ) : (
                  <span className="text-[10px] text-gray-500">M&A Attack Surface</span>
                )}
              </div>
            </div>

            <button
              onClick={onBackToProjects}
              title="Back to projects"
              className="flex-shrink-0 text-[10px] text-gray-600 hover:text-indigo-400 transition-colors whitespace-nowrap"
            >
              ← Projects
            </button>
          </div>
        </div>

        <div className="flex flex-col gap-4 p-4 flex-1">

          {/* Risk overview */}
          <section>
            <SectionLabel>Risk Overview</SectionLabel>
            <RiskDashboard
              summary={riskSummary}
              activeRisk={activeRisk}
              onFilter={setActiveRisk}
            />
          </section>

          {/* Search */}
          <section>
            <SectionLabel>Search</SectionLabel>
            <SearchBar value={search} onChange={setSearch} />
          </section>

          {/* Node type filter */}
          <section>
            <SectionLabel>Filter by Type</SectionLabel>
            <FilterBar activeTypes={activeTypes} onToggle={toggleType} onReset={resetTypes} />
          </section>

          {/* Cluster controls — only when graph is large enough to cluster */}
          {canCluster && (
            <section>
              <SectionLabel>Clusters</SectionLabel>
              <ClusterControls
                clusters={clusters}
                expandedClusters={expandedClusters}
                isClusteredView={isClusteredView}
                autoClustered={autoClustered}
                groupBy={groupBy}
                onToggleCluster={toggleCluster}
                onExpandAll={expandAll}
                onCollapseAll={collapseAll}
                onSetAutoClustered={setAutoClustered}
                onSetGroupBy={setGroupBy}
              />
            </section>
          )}

          {/* Edge legend */}
          <section>
            <SectionLabel>Edge Types</SectionLabel>
            <EdgeLegend />
          </section>

          <div className="border-t border-[#1e2130]" />

          {/* Actions */}
          <section className="flex flex-col gap-2">
            <SectionLabel>Actions</SectionLabel>

            <ActionButton icon="➕" onClick={() => setShowAddNode(true)}>
              Add Node
            </ActionButton>
            <ActionButton icon="🔗" onClick={() => setShowAddEdge(true)}>
              Add Edge
            </ActionButton>
            <ActionButton
              icon="⚡"
              onClick={handlePropagateRisk}
              disabled={propagating}
              highlight
            >
              {propagating ? 'Recalculating…' : 'Recalculate Risk'}
            </ActionButton>
            <ActionButton icon="📤" onClick={exportGraph}>
              Export JSON
            </ActionButton>
            <ActionButton icon="🔄" onClick={refreshGraph}>
              Refresh Graph
            </ActionButton>
          </section>
        </div>

        {/* Footer stats */}
        <div className="px-4 py-3 border-t border-[#1e2130] text-[10px] text-gray-600">
          <StatusLine
            filteredNodes={filteredNodes}
            totalNodeCount={totalNodeCount}
            isClusteredView={isClusteredView}
          />
        </div>
      </aside>

      {/* ---------------------------------------------------------------- */}
      {/* Main graph canvas                                                */}
      {/* ---------------------------------------------------------------- */}
      <main className="flex-1 relative overflow-hidden">

        {loading && (
          <div className="absolute inset-0 flex flex-col items-center justify-center z-20 bg-[#0f1117]">
            <div className="text-3xl mb-3 animate-pulse">🕸</div>
            <p className="text-gray-500 text-sm">Loading graph…</p>
          </div>
        )}

        {!loading && error && (
          <div className="absolute inset-0 flex flex-col items-center justify-center z-20">
            <div className="text-4xl mb-3">⚠️</div>
            <p className="text-red-400 text-sm mb-2">{error}</p>
            <button
              onClick={refreshGraph}
              className="text-xs text-gray-400 underline hover:text-gray-200"
            >
              Retry
            </button>
          </div>
        )}

        {!loading && !error && (
          <Graph
            nodes={filteredNodes}
            edges={filteredEdges}
            clusters={clusters}
            expandedClusters={expandedClusters}
            selectedId={selectedNode?.uid ?? null}
            onSelectNode={handleSelectNode}
            onToggleCluster={toggleCluster}
          />
        )}

        {/* Focus mode banner */}
        {focusMode && (
          <div className="absolute top-3 left-1/2 -translate-x-1/2 z-20
                          flex items-center gap-3 px-4 py-2 rounded-full
                          bg-indigo-900/80 border border-indigo-600/60
                          text-indigo-200 text-xs shadow-lg backdrop-blur-sm">
            <span>◎ Focus mode — showing local neighborhood</span>
            <button
              onClick={() => { deactivateFocus(); setSelectedNode(null) }}
              className="text-indigo-400 hover:text-white font-medium transition-colors"
            >
              Exit focus ✕
            </button>
          </div>
        )}

        <NodePanel
          node={selectedNode}
          onClose={() => setSelectedNode(null)}
          onDelete={async (uid) => { await deleteNode(uid) }}
          onToggleCluster={toggleCluster}
          onExpandAndSelect={handleExpandAndSelect}
          onFocus={activateFocus}
          focusMode={focusMode}
        />
      </main>

      {/* ---------------------------------------------------------------- */}
      {/* Modals                                                           */}
      {/* ---------------------------------------------------------------- */}
      {showAddNode && (
        <AddNodeModal
          onSubmit={addNode}
          onClose={() => setShowAddNode(false)}
        />
      )}

      {showAddEdge && (
        <AddEdgeModal
          nodes={nodes.filter(n => !n._isCluster)}
          onSubmit={addEdge}
          onClose={() => setShowAddEdge(false)}
        />
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Local helpers (same as old App.jsx helpers)
// ---------------------------------------------------------------------------

function StatusLine({ filteredNodes, totalNodeCount, isClusteredView }) {
  // Real visible count: non-virtual nodes only (cluster nodes are placeholders)
  const realVisible = filteredNodes.filter(n => !n._isCluster).length

  if (isClusteredView) {
    return (
      <span className="text-gray-600">
        Showing{' '}
        <span className="text-gray-400">{realVisible}</span>
        {' '}of{' '}
        <span className="text-gray-400">{totalNodeCount}</span>
        {' '}nodes{' '}
        <span className="text-amber-700">(clustered)</span>
      </span>
    )
  }

  return (
    <span className="text-gray-600">
      Showing{' '}
      <span className="text-gray-400">{realVisible}</span>
      {totalNodeCount > 0 && realVisible < totalNodeCount
        ? <> of <span className="text-gray-400">{totalNodeCount}</span></>
        : null}
      {' '}nodes
    </span>
  )
}

function SectionLabel({ children }) {
  return (
    <div className="text-[10px] uppercase tracking-widest text-gray-600 mb-1.5 font-medium">
      {children}
    </div>
  )
}

function ActionButton({ icon, children, onClick, disabled, highlight }) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className={`
        flex items-center gap-2 w-full text-xs py-1.5 px-3 rounded
        border transition-colors text-left disabled:opacity-50
        ${highlight
          ? 'bg-indigo-900/40 border-indigo-700 text-indigo-300 hover:bg-indigo-900/70'
          : 'bg-[#1a1d2e] border-[#2d3048] text-gray-300 hover:bg-[#21253a] hover:border-[#4a4f7a]'}
      `}
    >
      <span>{icon}</span>
      <span>{children}</span>
    </button>
  )
}
