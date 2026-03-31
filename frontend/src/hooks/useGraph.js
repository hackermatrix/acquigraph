import { useState, useEffect, useCallback } from 'react'
import {
  fetchGraph, fetchRiskSummary, propagateRisk as apiPropagateRisk,
  createNode as apiCreateNode, deleteNode as apiDeleteNode,
  createEdge as apiCreateEdge, deleteEdge as apiDeleteEdge,
  exportGraph as apiExportGraph, importGraph as apiImportGraph,
  importFromEdgar as apiImportFromEdgar,
} from '../utils/api'

/**
 * Central graph state hook.
 *
 * @returns {{
 *   nodes: object[], edges: object[],
 *   riskSummary: object|null,
 *   loading: boolean, error: string|null,
 *   selectedNode: object|null, setSelectedNode: Function,
 *   search: string, setSearch: Function,
 *   activeTypes: string[], toggleType: Function, resetTypes: Function,
 *   activeRisk: string|null, setActiveRisk: Function,
 *   filteredNodes: object[], filteredEdges: object[],
 *   refreshGraph: Function,
 *   addNode: Function, deleteNode: Function,
 *   addEdge: Function, deleteEdge: Function,
 *   propagateRisk: Function,
 *   exportGraph: Function, importGraph: Function,
 *   importEdgarCompany: Function,
 * }}
 */
export function useGraph() {
  const [nodes, setNodes]             = useState([])
  const [edges, setEdges]             = useState([])
  const [riskSummary, setRiskSummary] = useState(null)
  const [loading, setLoading]         = useState(true)
  const [error, setError]             = useState(null)

  const [selectedNode, setSelectedNode] = useState(null)

  // Filters
  const [search, setSearch]         = useState('')
  const [activeTypes, setActiveTypes] = useState([])
  const [activeRisk, setActiveRisk]   = useState(null)

  // ------------------------------------------------------------------
  // Fetch
  // ------------------------------------------------------------------
  const refreshGraph = useCallback(async () => {
    setLoading(true); setError(null)
    try {
      const [graph, summary] = await Promise.all([fetchGraph(), fetchRiskSummary()])
      setNodes(graph.nodes)
      setEdges(graph.edges)
      setRiskSummary(summary)
    } catch (e) {
      setError('Cannot reach the backend. Is it running on :8000?')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { refreshGraph() }, [refreshGraph])

  // ------------------------------------------------------------------
  // Filtering (pure derived state — no extra fetch)
  // ------------------------------------------------------------------
  const filteredNodes = nodes.filter(n => {
    if (search      && !n.label.toLowerCase().includes(search.toLowerCase())) return false
    if (activeTypes.length && !activeTypes.includes(n.type)) return false
    if (activeRisk  && n.risk !== activeRisk) return false
    return true
  })

  const visibleUids  = new Set(filteredNodes.map(n => n.uid))
  const filteredEdges = edges.filter(
    e => visibleUids.has(e.source_uid) && visibleUids.has(e.target_uid)
  )

  // ------------------------------------------------------------------
  // Node CRUD
  // ------------------------------------------------------------------
  const addNode = useCallback(async (data) => {
    const node = await apiCreateNode(data)
    setNodes(prev => [...prev, node])
    return node
  }, [])

  const deleteNode = useCallback(async (uid) => {
    await apiDeleteNode(uid)
    setNodes(prev => prev.filter(n => n.uid !== uid))
    setEdges(prev => prev.filter(e => e.source_uid !== uid && e.target_uid !== uid))
    setSelectedNode(n => (n?.uid === uid ? null : n))
  }, [])

  // ------------------------------------------------------------------
  // Edge CRUD
  // ------------------------------------------------------------------
  const addEdge = useCallback(async (data) => {
    const edge = await apiCreateEdge(data)
    setEdges(prev => [...prev, edge])
    return edge
  }, [])

  const deleteEdge = useCallback(async (uid) => {
    await apiDeleteEdge(uid)
    setEdges(prev => prev.filter(e => e.uid !== uid))
  }, [])

  // ------------------------------------------------------------------
  // Risk
  // ------------------------------------------------------------------
  const propagateRisk = useCallback(async () => {
    const summary = await apiPropagateRisk()
    setRiskSummary(summary)
    // Refresh nodes to get updated risk_score values
    const graph = await fetchGraph()
    setNodes(graph.nodes)
    setEdges(graph.edges)
    return summary
  }, [])

  // ------------------------------------------------------------------
  // Import / Export
  // ------------------------------------------------------------------
  const exportGraph = useCallback(async () => {
    const data = await apiExportGraph()
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
    const url  = URL.createObjectURL(blob)
    const a    = document.createElement('a')
    a.href = url; a.download = 'acquigraph_export.json'; a.click()
    URL.revokeObjectURL(url)
  }, [])

  const importGraph = useCallback(async (payload) => {
    await apiImportGraph(payload)
    await refreshGraph()
  }, [refreshGraph])

  const importEdgarCompany = useCallback(async (cik) => {
    const result = await apiImportFromEdgar(cik)
    await refreshGraph()
    return result
  }, [refreshGraph])

  // ------------------------------------------------------------------
  // Filter helpers
  // ------------------------------------------------------------------
  const toggleType = useCallback((type) => {
    setActiveTypes(prev =>
      prev.includes(type) ? prev.filter(t => t !== type) : [...prev, type]
    )
  }, [])

  const resetTypes = useCallback(() => setActiveTypes([]), [])

  return {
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
    addEdge, deleteEdge,
    propagateRisk,
    exportGraph, importGraph,
    importEdgarCompany,
  }
}
