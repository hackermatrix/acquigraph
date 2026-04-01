import { useState, useEffect, useCallback } from 'react'
import {
  fetchProjectGraph,
  fetchProjectRiskSummary,
  propagateRisk as apiPropagateRisk,
  createNode as apiCreateNode,
  deleteNode as apiDeleteNode,
  createEdge as apiCreateEdge,
  deleteEdge as apiDeleteEdge,
  exportGraph as apiExportGraph,
} from '../utils/api'

/**
 * Central graph state hook, scoped to a single project.
 *
 * Fetches from /api/projects/{projectUid}/graph and
 * /api/projects/{projectUid}/risk/summary so all data is already
 * filtered to this project on the server side.
 *
 * Automatically injects project_id into every node created via addNode()
 * so new nodes are linked to this project in Neo4j.
 *
 * @param {string} projectUid  UID of the active project (required)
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
 *   exportGraph: Function,
 * }}
 */
export function useGraph(projectUid) {
  const [nodes,       setNodes]       = useState([])
  const [edges,       setEdges]       = useState([])
  const [riskSummary, setRiskSummary] = useState(null)
  const [loading,     setLoading]     = useState(true)
  const [error,       setError]       = useState(null)

  const [selectedNode, setSelectedNode] = useState(null)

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
      const [graph, summary] = await Promise.all([
        fetchProjectGraph(projectUid),
        fetchProjectRiskSummary(projectUid),
      ])
      setNodes(graph.nodes)
      setEdges(graph.edges)
      setRiskSummary(summary)
    } catch {
      setError('Cannot reach the backend. Is it running on :8000?')
    } finally {
      setLoading(false)
    }
  }, [projectUid])

  useEffect(() => { refreshGraph() }, [refreshGraph])

  // ------------------------------------------------------------------
  // Filtering  (pure derived state — no extra fetch)
  // ------------------------------------------------------------------

  const filteredNodes = nodes.filter(n => {
    if (search      && !n.label.toLowerCase().includes(search.toLowerCase())) return false
    if (activeTypes.length && !activeTypes.includes(n.type))                  return false
    if (activeRisk  && n.risk !== activeRisk)                                 return false
    return true
  })

  const visibleUids   = new Set(filteredNodes.map(n => n.uid))
  const filteredEdges = edges.filter(
    e => visibleUids.has(e.source_uid) && visibleUids.has(e.target_uid)
  )

  // ------------------------------------------------------------------
  // Node CRUD
  // ------------------------------------------------------------------

  /** Create a node and link it to this project via project_id. */
  const addNode = useCallback(async (data) => {
    const node = await apiCreateNode({ ...data, project_id: projectUid })
    setNodes(prev => [...prev, node])
    return node
  }, [projectUid])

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

  /** Recalculate risk for this project and refresh the graph. */
  const propagateRisk = useCallback(async () => {
    const summary = await apiPropagateRisk(projectUid)
    setRiskSummary(summary)
    const graph = await fetchProjectGraph(projectUid)
    setNodes(graph.nodes)
    setEdges(graph.edges)
    return summary
  }, [projectUid])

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
    exportGraph,
  }
}
