import { useState, useEffect, useCallback, useMemo, useRef } from 'react'
import {
  fetchClusteredProjectGraph,
  fetchProjectGraph,
  fetchProjectRiskSummary,
  fetchNodeNeighbors,
  propagateRisk as apiPropagateRisk,
  createNode as apiCreateNode,
  deleteNode as apiDeleteNode,
  createEdge as apiCreateEdge,
  exportGraph as apiExportGraph,
} from '../utils/api'

/** Build a virtual cluster node from a ClusterInfo object. */
function makeClusterNode(cluster) {
  const highestRisk = ['critical', 'high', 'medium', 'low']
    .find(r => (cluster.risk_summary[r] ?? 0) > 0) ?? 'low'
  return {
    uid:          cluster.id,
    label:        cluster.label,
    type:         'subsidiary',   // inherits subsidiary colour
    risk:         highestRisk,
    risk_score:   0,
    _isCluster:   true,
    _clusterData: cluster,
    metadata:     { jurisdiction: cluster.jurisdiction },
  }
}

/**
 * Central graph state hook, scoped to a single project.
 *
 * On mount, fetches the clustered graph view from
 * /api/projects/{projectUid}/graph/clustered.  When the total node count
 * is below the backend threshold (30) the response is identical to a full
 * graph and is_clustered is false.  Above the threshold, :Subsidiary nodes
 * are grouped into virtual cluster nodes; clusters can be expanded or
 * collapsed with toggleCluster().
 *
 * @param {string} projectUid  UID of the active project (required)
 */
export function useGraph(projectUid) {
  // Raw ClusteredGraphResponse from the API
  const [clusterData,  setClusterData]  = useState(null)
  // Full unclustered graph — fetched lazily on first cluster expansion
  const [fullGraph,    setFullGraph]    = useState(null)

  const [riskSummary, setRiskSummary] = useState(null)
  const [loading,     setLoading]     = useState(true)
  const [error,       setError]       = useState(null)
  const [selectedNode, setSelectedNode] = useState(null)

  // Cluster interaction
  const [expandedClusters, setExpandedClusters] = useState(new Set())
  const [isClusteredView,  setIsClusteredView]  = useState(false)
  // Whether to request the clustered endpoint (user-controlled toggle)
  const [autoClustered, _setAutoClustered] = useState(true)
  const autoClusteredRef = useRef(true)
  // True once the server has confirmed the graph is large enough to cluster;
  // stays true even when autoClustered is turned off so the controls remain visible.
  const [canCluster, setCanCluster] = useState(false)
  // Clustering strategy: "jurisdiction" | "risk" | "type"
  const [groupBy, _setGroupBy] = useState('jurisdiction')
  const groupByRef = useRef('jurisdiction')

  // Focus mode: show only a node + its N-hop neighborhood
  const [focusMode, setFocusMode] = useState(false)
  const [focusGraph, setFocusGraph] = useState(null)  // {nodes, edges} subgraph

  // Filters
  const [search,      setSearch]      = useState('')
  const [activeTypes, setActiveTypes] = useState([])
  const [activeRisk,  setActiveRisk]  = useState(null)

  // ------------------------------------------------------------------
  // Fetch
  // ------------------------------------------------------------------

  const refreshGraph = useCallback(async () => {
    setLoading(true); setError(null)
    try {
      let clustered
      if (autoClusteredRef.current) {
        clustered = await fetchClusteredProjectGraph(projectUid, groupByRef.current)
        // Track whether this project is large enough to ever be clustered
        if (clustered.is_clustered) setCanCluster(true)
      } else {
        // Auto-cluster off: fetch full graph normalised to ClusteredGraphResponse shape
        const full = await fetchProjectGraph(projectUid)
        clustered = {
          clusters: [],
          unclustered_nodes: full.nodes,
          edges: full.edges,
          is_clustered: false,
        }
      }
      const summary = await fetchProjectRiskSummary(projectUid)
      setClusterData(clustered)
      setIsClusteredView(clustered.is_clustered)
      setExpandedClusters(new Set())
      setFullGraph(null)
      setFocusMode(false)
      setFocusGraph(null)
      setRiskSummary(summary)
    } catch {
      setError('Cannot reach the backend. Is it running on :8000?')
    } finally {
      setLoading(false)
    }
  }, [projectUid]) // refs are intentionally not in deps

  /** Switch between clustered and full-graph view; triggers a re-fetch. */
  const setAutoClustered = useCallback(async (val) => {
    autoClusteredRef.current = val
    _setAutoClustered(val)
    setLoading(true); setError(null)
    try {
      let clustered
      if (val) {
        clustered = await fetchClusteredProjectGraph(projectUid, groupByRef.current)
        if (clustered.is_clustered) setCanCluster(true)
      } else {
        const full = await fetchProjectGraph(projectUid)
        clustered = {
          clusters: [],
          unclustered_nodes: full.nodes,
          edges: full.edges,
          is_clustered: false,
        }
      }
      const summary = await fetchProjectRiskSummary(projectUid)
      setClusterData(clustered)
      setIsClusteredView(clustered.is_clustered)
      setExpandedClusters(new Set())
      setFullGraph(null)
      setFocusMode(false)
      setFocusGraph(null)
      setRiskSummary(summary)
    } catch {
      setError('Cannot reach the backend. Is it running on :8000?')
    } finally {
      setLoading(false)
    }
  }, [projectUid])

  /** Change the clustering strategy and re-fetch (only when auto-cluster is on). */
  const setGroupBy = useCallback(async (val) => {
    groupByRef.current = val
    _setGroupBy(val)
    if (!autoClusteredRef.current) return  // full graph loaded — no re-fetch needed
    setLoading(true); setError(null)
    try {
      const clustered = await fetchClusteredProjectGraph(projectUid, val)
      if (clustered.is_clustered) setCanCluster(true)
      const summary = await fetchProjectRiskSummary(projectUid)
      setClusterData(clustered)
      setIsClusteredView(clustered.is_clustered)
      setExpandedClusters(new Set())
      setFullGraph(null)
      setFocusMode(false)
      setFocusGraph(null)
      setRiskSummary(summary)
    } catch {
      setError('Cannot reach the backend. Is it running on :8000?')
    } finally {
      setLoading(false)
    }
  }, [projectUid])

  useEffect(() => { refreshGraph() }, [refreshGraph])

  // ------------------------------------------------------------------
  // Cluster toggle
  // ------------------------------------------------------------------

  /** Expand all clusters at once (fetches full graph if needed). */
  const expandAll = useCallback(async () => {
    if (!clusterData?.clusters.length) return
    let graph = fullGraph
    if (!graph) {
      try {
        graph = await fetchProjectGraph(projectUid)
        setFullGraph(graph)
      } catch { return }
    }
    setExpandedClusters(new Set(clusterData.clusters.map(c => c.id)))
  }, [clusterData, fullGraph, projectUid])

  /** Collapse all clusters. */
  const collapseAll = useCallback(() => {
    setExpandedClusters(new Set())
  }, [])

  const toggleCluster = useCallback(async (clusterId) => {
    if (expandedClusters.has(clusterId)) {
      // Collapse
      setExpandedClusters(prev => {
        const next = new Set(prev)
        next.delete(clusterId)
        return next
      })
    } else {
      // Expand — fetch full graph once if not already loaded
      if (!fullGraph) {
        try {
          const graph = await fetchProjectGraph(projectUid)
          setFullGraph(graph)
        } catch { /* silently proceed; expansion shows no children */ }
      }
      setExpandedClusters(prev => new Set([...prev, clusterId]))
    }
  }, [expandedClusters, fullGraph, projectUid])

  // ------------------------------------------------------------------
  // Focus mode
  // ------------------------------------------------------------------

  /**
   * Enter focus mode: show only the given node + its 2-hop neighborhood.
   * Deactivates clustering while focus is active.
   */
  const activateFocus = useCallback(async (uid) => {
    try {
      const graph = await fetchNodeNeighbors(uid, 2)
      setFocusGraph(graph)
      setFocusMode(true)
    } catch { /* silently ignore — stay in current view */ }
  }, [])

  /** Exit focus mode and return to the normal (clustered or full) view. */
  const deactivateFocus = useCallback(() => {
    setFocusMode(false)
    setFocusGraph(null)
  }, [])

  // ------------------------------------------------------------------
  // Derived: visible nodes (cluster-aware)
  // ------------------------------------------------------------------

  const visibleNodes = useMemo(() => {
    if (!clusterData) return []

    const result = [...clusterData.unclustered_nodes]

    if (!isClusteredView) return result  // all nodes already in unclustered_nodes

    for (const cluster of clusterData.clusters) {
      const isExpanded = expandedClusters.has(cluster.id)
      // Cluster hub node is always present — it becomes the hub when expanded
      const clusterNode = makeClusterNode(cluster)
      result.push(isExpanded ? { ...clusterNode, _isExpanded: true } : clusterNode)

      if (isExpanded && fullGraph) {
        // Also add the real child nodes that fan out from the hub
        const childSet = new Set(cluster.child_uids)
        result.push(...fullGraph.nodes.filter(n => childSet.has(n.uid)))
      }
    }

    return result
  }, [clusterData, fullGraph, expandedClusters, isClusteredView])

  // ------------------------------------------------------------------
  // Derived: visible edges (cluster-aware)
  // ------------------------------------------------------------------

  const visibleEdges = useMemo(() => {
    if (!clusterData) return []

    if (!isClusteredView || expandedClusters.size === 0) {
      return clusterData.edges
    }

    const clusterMap = new Map(clusterData.clusters.map(c => [c.id, c]))
    const seen   = new Set()
    const result = []

    for (const edge of clusterData.edges) {
      const tgtCluster = clusterMap.get(edge.target_uid)

      if (tgtCluster && expandedClusters.has(tgtCluster.id)) {
        // Keep the parent → cluster hub edge so the hub stays tethered
        if (!seen.has(edge.uid)) { seen.add(edge.uid); result.push(edge) }
        // Add virtual hub → child spoke edges
        for (const childUid of tgtCluster.child_uids) {
          const vId = `__hub__${tgtCluster.id}__${childUid}`
          if (!seen.has(vId)) {
            seen.add(vId)
            result.push({
              uid:        vId,
              source_uid: tgtCluster.id,
              target_uid: childUid,
              type:       'acquired',
              properties: { virtual: true },
            })
          }
        }
      } else {
        if (!seen.has(edge.uid)) { seen.add(edge.uid); result.push(edge) }
      }
    }

    // Add real intra-cluster edges (child → child) for expanded clusters
    for (const cluster of clusterData.clusters) {
      if (!expandedClusters.has(cluster.id) || !fullGraph) continue
      const childSet = new Set(cluster.child_uids)
      for (const fe of fullGraph.edges) {
        if (childSet.has(fe.source_uid) && childSet.has(fe.target_uid)) {
          if (!seen.has(fe.uid)) { seen.add(fe.uid); result.push(fe) }
        }
      }
    }

    return result
  }, [clusterData, fullGraph, expandedClusters, isClusteredView])

  // ------------------------------------------------------------------
  // Filtering (applied on top of visible set; focus mode overrides)
  // ------------------------------------------------------------------

  const filteredNodes = useMemo(() => {
    // Focus mode: bypass clustering/filters, show only the focus subgraph
    if (focusMode && focusGraph) {
      return focusGraph.nodes.filter(n => {
        if (search && !n.label.toLowerCase().includes(search.toLowerCase())) return false
        return true
      })
    }

    return visibleNodes.filter(n => {
      // Virtual cluster nodes: only filter by risk level, not type or search
      if (n._isCluster) {
        return !activeRisk || n.risk === activeRisk
      }
      if (search && !n.label.toLowerCase().includes(search.toLowerCase())) return false
      if (activeTypes.length && !activeTypes.includes(n.type)) return false
      if (activeRisk && n.risk !== activeRisk) return false
      return true
    })
  }, [visibleNodes, search, activeTypes, activeRisk, focusMode, focusGraph])

  const visibleUids = useMemo(
    () => new Set(filteredNodes.map(n => n.uid)),
    [filteredNodes],
  )

  const filteredEdges = useMemo(() => {
    if (focusMode && focusGraph) {
      return focusGraph.edges.filter(
        e => visibleUids.has(e.source_uid) && visibleUids.has(e.target_uid),
      )
    }
    return visibleEdges.filter(
      e => visibleUids.has(e.source_uid) && visibleUids.has(e.target_uid),
    )
  }, [visibleEdges, visibleUids, focusMode, focusGraph])

  // ------------------------------------------------------------------
  // Node CRUD — re-fetch after mutations to keep clustering accurate
  // ------------------------------------------------------------------

  const addNode = useCallback(async (data) => {
    const node = await apiCreateNode({ ...data, project_id: projectUid })
    await refreshGraph()
    return node
  }, [projectUid, refreshGraph])

  const deleteNode = useCallback(async (uid) => {
    await apiDeleteNode(uid)
    setSelectedNode(n => (n?.uid === uid ? null : n))
    await refreshGraph()
  }, [refreshGraph])

  // ------------------------------------------------------------------
  // Edge CRUD
  // ------------------------------------------------------------------

  const addEdge = useCallback(async (data) => {
    const edge = await apiCreateEdge(data)
    await refreshGraph()
    return edge
  }, [refreshGraph])

  // ------------------------------------------------------------------
  // Risk
  // ------------------------------------------------------------------

  const propagateRisk = useCallback(async () => {
    const summary = await apiPropagateRisk(projectUid)
    setRiskSummary(summary)
    await refreshGraph()
    return summary
  }, [projectUid, refreshGraph])

  // ------------------------------------------------------------------
  // Export
  // ------------------------------------------------------------------

  const exportGraph = useCallback(async () => {
    const data = await apiExportGraph()
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
    const url  = URL.createObjectURL(blob)
    const a    = document.createElement('a')
    a.href = url
    a.download = `acquigraph_${projectUid}.json`
    a.click()
    URL.revokeObjectURL(url)
  }, [projectUid])

  // ------------------------------------------------------------------
  // Filter helpers
  // ------------------------------------------------------------------

  const toggleType = useCallback((type) => {
    setActiveTypes(prev =>
      prev.includes(type) ? prev.filter(t => t !== type) : [...prev, type],
    )
  }, [])

  const resetTypes = useCallback(() => setActiveTypes([]), [])

  // Total real node count regardless of clustering state
  const totalNodeCount = useMemo(() => {
    if (!clusterData) return 0
    const childCount = clusterData.clusters.reduce(
      (s, c) => s + c.child_uids.length, 0,
    )
    return clusterData.unclustered_nodes.length + childCount
  }, [clusterData])

  return {
    nodes: visibleNodes,
    edges: visibleEdges,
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
    clusters: clusterData?.clusters ?? [],
    fullGraphNodes: fullGraph?.nodes ?? null,
    autoClustered,
    setAutoClustered,
    canCluster,
    totalNodeCount,
    groupBy,
    setGroupBy,
    // Focus mode
    focusMode,
    activateFocus,
    deactivateFocus,
  }
}
