import { useEffect, useRef, useCallback } from 'react'
import * as d3 from 'd3'
import { NODE_CONFIG, RISK_CONFIG, EDGE_CONFIG, THEME } from '../utils/constants'

const NODE_RADIUS    = 22
const CLUSTER_RADIUS = 36
const LABEL_MAX      = 20

const trunc = (s, maxLen = LABEL_MAX) =>
  s.length > maxLen ? s.slice(0, maxLen - 1) + '…' : s

function nodeRadius(d) {
  return d._isCluster ? CLUSTER_RADIUS : NODE_RADIUS
}

/** Curved path between two nodes using per-node radius offsets. */
function linkArc(d) {
  const dx   = d.target.x - d.source.x
  const dy   = d.target.y - d.source.y
  const dist = Math.sqrt(dx * dx + dy * dy) || 1
  const srcR = nodeRadius(d.source) + 2
  const tgtR = nodeRadius(d.target) + 8
  const sx = d.source.x + (dx / dist) * srcR
  const sy = d.source.y + (dy / dist) * srcR
  const tx = d.target.x - (dx / dist) * tgtR
  const ty = d.target.y - (dy / dist) * tgtR
  const mx = (sx + tx) / 2 - (dy / dist) * 30
  const my = (sy + ty) / 2 + (dx / dist) * 30
  return `M${sx},${sy} Q${mx},${my} ${tx},${ty}`
}

/**
 * Graph — D3 force-directed graph with collapsible cluster support.
 *
 * @param {{
 *   nodes:            object[],
 *   edges:            object[],
 *   clusters:         object[],
 *   expandedClusters: Set<string>,
 *   selectedId:       string|null,
 *   onSelectNode:     (node: object|null) => void,
 *   onToggleCluster:  (clusterId: string) => void,
 * }} props
 */
export default function Graph({
  nodes = [],
  edges = [],
  clusters = [],
  expandedClusters = new Set(),
  selectedId,
  onSelectNode,
  onToggleCluster,
}) {
  const svgRef       = useRef(null)
  const simRef       = useRef(null)
  const zoomRef      = useRef(null)
  const gRef         = useRef(null)
  // Persists node positions across re-renders for smooth transitions
  const positionsRef = useRef({})

  // ------------------------------------------------------------------
  // Build / rebuild the simulation whenever data changes
  // ------------------------------------------------------------------
  useEffect(() => {
    if (!svgRef.current) return

    const svg    = d3.select(svgRef.current)
    const width  = svgRef.current.clientWidth  || 900
    const height = svgRef.current.clientHeight || 600

    // Snapshot positions before wiping — used to seed the new simulation
    const prevPos      = { ...positionsRef.current }
    const isTransition = Object.keys(prevPos).length > 0

    svg.selectAll('*').remove()

    // ---- Defs: arrowheads, glow filter, grid pattern ----
    const defs = svg.append('defs')

    Object.entries(EDGE_CONFIG).forEach(([type, cfg]) => {
      defs.append('marker')
        .attr('id', `arrow-${type}`)
        .attr('viewBox', '0 -5 10 10')
        .attr('refX', 10).attr('refY', 0)
        .attr('markerWidth', 6).attr('markerHeight', 6)
        .attr('orient', 'auto')
        .append('path')
        .attr('d', 'M0,-5L10,0L0,5')
        .attr('fill', cfg.color)
    })

    const glow = defs.append('filter').attr('id', 'glow')
    glow.append('feGaussianBlur').attr('stdDeviation', '4').attr('result', 'blur')
    const feMerge = glow.append('feMerge')
    feMerge.append('feMergeNode').attr('in', 'blur')
    feMerge.append('feMergeNode').attr('in', 'SourceGraphic')

    defs.append('pattern')
      .attr('id', 'grid').attr('width', 40).attr('height', 40)
      .attr('patternUnits', 'userSpaceOnUse')
      .append('path')
      .attr('d', 'M 40 0 L 0 0 0 40')
      .attr('fill', 'none')
      .attr('stroke', THEME.borderSubtle).attr('stroke-width', 0.5)

    // ---- Zoom + pan ----
    const zoom = d3.zoom()
      .scaleExtent([0.15, 4])
      .on('zoom', (event) => { g.attr('transform', event.transform) })
    zoomRef.current = zoom
    svg.call(zoom)
    svg.on('click', (event) => {
      if (event.target === svgRef.current) onSelectNode(null)
    })

    svg.append('rect').attr('width', '100%').attr('height', '100%')
      .attr('fill', 'url(#grid)')

    const g = svg.append('g')
    gRef.current = g

    if (nodes.length === 0) {
      svg.append('text')
        .attr('x', width / 2).attr('y', height / 2)
        .attr('text-anchor', 'middle').attr('fill', '#4b5563').attr('font-size', 14)
        .text('No graph data — seed the database or import a graph.')
      return
    }

    // ---- Build cluster → child lookup for position seeding ----
    const clusterOfChild = {}
    for (const cluster of clusters) {
      for (const uid of cluster.child_uids) {
        clusterOfChild[uid] = cluster.id
      }
    }

    // ---- Simulation nodes with warm-start positions ----
    const simNodes = nodes.map(n => {
      const saved = prevPos[n.uid]
      if (saved) return { ...n, x: saved.x, y: saved.y, vx: 0, vy: 0 }

      // Newly-expanded child: start in a ring around the cluster node's position
      const parentId = clusterOfChild[n.uid]
      if (parentId) {
        const cp = prevPos[parentId]
        // Fall back to SVG centre only if the cluster was never ticked
        const baseX = cp ? cp.x : width / 2
        const baseY = cp ? cp.y : height / 2
        const angle = Math.random() * 2 * Math.PI
        const r     = 30 + Math.random() * 50   // 30–80 px from cluster
        return { ...n, x: baseX + Math.cos(angle) * r, y: baseY + Math.sin(angle) * r, vx: 0, vy: 0 }
      }

      // Newly-collapsed cluster: start at centroid of its children
      if (n._isCluster) {
        const childPos = n._clusterData.child_uids
          .map(uid => prevPos[uid]).filter(Boolean)
        if (childPos.length > 0) {
          const cx = childPos.reduce((s, p) => s + p.x, 0) / childPos.length
          const cy = childPos.reduce((s, p) => s + p.y, 0) / childPos.length
          return { ...n, x: cx, y: cy, vx: 0, vy: 0 }
        }
      }

      // Brand-new node (no prior position): place near SVG centre so D3
      // doesn't default to (0, 0) which can appear off-screen after zoom
      return { ...n, x: width / 2 + (Math.random() - 0.5) * 80, y: height / 2 + (Math.random() - 0.5) * 80 }
    })

    const uidIndex = Object.fromEntries(simNodes.map(n => [n.uid, n]))
    const simLinks = edges
      .map(e => ({
        ...e,
        source: uidIndex[e.source_uid],
        target: uidIndex[e.target_uid],
      }))
      .filter(e => e.source && e.target)

    const sim = d3.forceSimulation(simNodes)
      .alpha(isTransition ? 0.3 : 1.0)
      .force('link',    d3.forceLink(simLinks).id(d => d.uid)
        .distance(d => (d.source._isCluster || d.target._isCluster) ? 160 : 120))
      .force('charge',  d3.forceManyBody()
        .strength(d => d._isCluster ? -600 : -300))
      .force('center',  d3.forceCenter(width / 2, height / 2))
      .force('collide', d3.forceCollide(d => nodeRadius(d) + 18))
    simRef.current = sim

    // ---- Edges ----
    const linkEl = g.append('g').attr('class', 'links')
      .selectAll('path').data(simLinks).join('path')
      .attr('fill', 'none')
      .attr('stroke',       d => EDGE_CONFIG[d.type]?.color ?? '#6b7280')
      .attr('stroke-width', d => d.properties?.clustered ? 2 : 1.5)
      .attr('stroke-dasharray', d => {
        if (d.properties?.clustered) return '8,4'
        return EDGE_CONFIG[d.type]?.dashed ? '5,4' : null
      })
      .attr('marker-end', d => `url(#arrow-${d.type})`)
      .attr('opacity', 0.7)

    // ---- Edge labels ----
    const edgeLabelEl = g.append('g').attr('class', 'edge-labels')
      .selectAll('text').data(simLinks).join('text')
      .attr('text-anchor', 'middle').attr('font-size', 9)
      .attr('fill', d => EDGE_CONFIG[d.type]?.color ?? '#6b7280')
      .attr('opacity', 0.75)
      .text(d => EDGE_CONFIG[d.type]?.label ?? d.type)

    // ---- Node groups ----
    const nodeEl = g.append('g').attr('class', 'nodes')
      .selectAll('g').data(simNodes, d => d.uid).join('g')
      .attr('class', 'node')
      .style('cursor', 'pointer')
      .on('click', (event, d) => {
        event.stopPropagation()
        onSelectNode(d)
      })
      .on('dblclick', (event, d) => {
        event.stopPropagation()
        if (d._isCluster && onToggleCluster) onToggleCluster(d.uid)
      })

    const drag = d3.drag()
      .on('start', (event, d) => {
        if (!event.active) sim.alphaTarget(0.15).restart()
        d.fx = d.x; d.fy = d.y
      })
      .on('drag', (event, d) => { d.fx = event.x; d.fy = event.y })
      .on('end',  (event, d) => {
        if (!event.active) sim.alphaTarget(0)
        d.fx = null; d.fy = null
      })
    nodeEl.call(drag)

    // ---- Regular node rendering (non-cluster) ----
    const regularEl = nodeEl.filter(d => !d._isCluster)

    regularEl.filter(d => d.risk === 'critical')
      .append('circle')
      .attr('r', NODE_RADIUS + 6).attr('fill', 'none')
      .attr('stroke', RISK_CONFIG.critical.color)
      .attr('stroke-width', 1.5).attr('opacity', 0.4)
      .attr('stroke-dasharray', '4,3')

    regularEl.append('circle')
      .attr('r', NODE_RADIUS)
      .attr('fill', d => NODE_CONFIG[d.type]?.color ?? '#6b7280')
      .attr('fill-opacity', 0.2)
      .attr('stroke', d => RISK_CONFIG[d.risk]?.color ?? '#6b7280')
      .attr('stroke-width', d => d.risk === 'critical' ? 2.5 : 1.5)
      .attr('stroke-dasharray', d => d.risk === 'critical' ? '5,3' : null)

    regularEl.append('text')
      .attr('text-anchor', 'middle').attr('dominant-baseline', 'central')
      .attr('font-size', 14).attr('y', 1).attr('pointer-events', 'none')
      .text(d => NODE_CONFIG[d.type]?.icon ?? '?')

    regularEl.append('text')
      .attr('text-anchor', 'middle').attr('y', NODE_RADIUS + 13)
      .attr('font-size', 10).attr('fill', '#d1d5db').attr('pointer-events', 'none')
      .text(d => trunc(d.label))

    regularEl.append('text')
      .attr('text-anchor', 'middle')
      .attr('x', NODE_RADIUS - 4).attr('y', -NODE_RADIUS + 8)
      .attr('font-size', 8).attr('font-weight', 'bold')
      .attr('fill', d => RISK_CONFIG[d.risk]?.color ?? '#6b7280')
      .attr('pointer-events', 'none')
      .text(d => d.risk_score != null ? d.risk_score.toFixed(1) : '')

    // ---- Cluster node rendering ----
    const clusterEl = nodeEl.filter(d => d._isCluster)

    // Outer dashed ring — dimmer when acting as hub (expanded)
    clusterEl.append('circle')
      .attr('r', CLUSTER_RADIUS + 10)
      .attr('fill', 'none')
      .attr('stroke', d => RISK_CONFIG[d.risk]?.color ?? NODE_CONFIG.subsidiary.color)
      .attr('stroke-width', 1.5)
      .attr('stroke-opacity', d => d._isExpanded ? 0.2 : 0.5)
      .attr('stroke-dasharray', '6,4')

    // Body fill — more transparent when acting as a hub
    clusterEl.append('circle')
      .attr('r', CLUSTER_RADIUS)
      .attr('fill', NODE_CONFIG.subsidiary.color)
      .attr('fill-opacity', d => d._isExpanded ? 0.08 : 0.18)
      .attr('stroke', d => RISK_CONFIG[d.risk]?.color ?? '#6b7280')
      .attr('stroke-width', 2)
      .attr('stroke-dasharray', d => d._isExpanded ? '5,3' : null)

    // Stack icon
    clusterEl.append('text')
      .attr('text-anchor', 'middle').attr('dominant-baseline', 'central')
      .attr('font-size', 20).attr('y', -2).attr('pointer-events', 'none')
      .text('🏗️')

    // Count badge — top-right corner
    const badge = clusterEl.append('g')
      .attr('transform', `translate(${CLUSTER_RADIUS - 4}, ${-CLUSTER_RADIUS + 4})`)

    badge.append('circle')
      .attr('r', 12)
      .attr('fill', THEME.bgBase)
      .attr('stroke', d => RISK_CONFIG[d.risk]?.color ?? '#6b7280')
      .attr('stroke-width', 1.5)

    badge.append('text')
      .attr('text-anchor', 'middle').attr('dominant-baseline', 'central')
      .attr('font-size', 9).attr('font-weight', 'bold').attr('pointer-events', 'none')
      .attr('fill', d => RISK_CONFIG[d.risk]?.color ?? '#6b7280')
      .text(d => d._clusterData?.count ?? '')

    // Label
    clusterEl.append('text')
      .attr('text-anchor', 'middle').attr('y', CLUSTER_RADIUS + 14)
      .attr('font-size', 10).attr('fill', '#d1d5db').attr('pointer-events', 'none')
      .text(d => trunc(d.label, 24))

    // Expand / collapse hint
    clusterEl.append('text')
      .attr('text-anchor', 'middle').attr('y', CLUSTER_RADIUS + 26)
      .attr('font-size', 8).attr('fill', '#4b5563').attr('pointer-events', 'none')
      .text(d => d._isExpanded ? 'dbl-click to collapse' : 'dbl-click to expand')

    // ---- Selection ring group (rendered on top) ----
    g.append('g').attr('class', 'selection')

    // ---- Tick ----
    sim.on('tick', () => {
      simNodes.forEach(n => {
        positionsRef.current[n.uid] = { x: n.x, y: n.y }
      })

      linkEl.attr('d', linkArc)

      edgeLabelEl
        .attr('x', d => {
          const mx  = (d.source.x + d.target.x) / 2
          const ddy = d.target.y - d.source.y
          const dist = Math.sqrt((d.target.x - d.source.x) ** 2 + ddy ** 2) || 1
          return mx - (ddy / dist) * 30
        })
        .attr('y', d => {
          const my  = (d.source.y + d.target.y) / 2
          const ddx = d.target.x - d.source.x
          const dist = Math.sqrt(ddx ** 2 + (d.target.y - d.source.y) ** 2) || 1
          return my + (ddx / dist) * 30
        })

      nodeEl.attr('transform', d => `translate(${d.x},${d.y})`)
    })

    // Zoom-to-fit on fresh (non-transition) loads only
    if (!isTransition) {
      sim.on('end', () => {
        const bounds = g.node().getBBox()
        if (!bounds.width) return
        const padding = 60
        const scale = Math.min(
          (width  - padding * 2) / bounds.width,
          (height - padding * 2) / bounds.height,
          1.5,
        )
        const tx = width  / 2 - scale * (bounds.x + bounds.width  / 2)
        const ty = height / 2 - scale * (bounds.y + bounds.height / 2)
        svg.transition().duration(600)
          .call(zoom.transform, d3.zoomIdentity.translate(tx, ty).scale(scale))
      })
    }

    return () => { sim.stop() }
  }, [nodes, edges, clusters]) // eslint-disable-line react-hooks/exhaustive-deps

  // ------------------------------------------------------------------
  // Selection ring — updated without rebuilding the whole graph
  // ------------------------------------------------------------------
  useEffect(() => {
    if (!gRef.current) return
    const selGroup = gRef.current.select('.selection')
    selGroup.selectAll('*').remove()
    if (!selectedId) return

    const simNode = gRef.current.select('.nodes')
      .selectAll('g.node')
      .filter(d => d.uid === selectedId)
    if (simNode.empty()) return

    const d = simNode.datum()
    const r = nodeRadius(d) + 9

    selGroup.append('circle')
      .attr('cx', d.x).attr('cy', d.y).attr('r', r)
      .attr('fill', 'none')
      .attr('stroke', '#ffffff').attr('stroke-width', 2)
      .attr('opacity', 0.9).attr('filter', 'url(#glow)')
      .attr('class', 'selection-ring')

    simRef.current?.on('tick.selection', () => {
      selGroup.select('.selection-ring').attr('cx', d.x).attr('cy', d.y)
    })
  }, [selectedId])

  // ------------------------------------------------------------------
  // Zoom controls
  // ------------------------------------------------------------------
  const zoomIn    = useCallback(() => {
    d3.select(svgRef.current).transition().duration(250)
      .call(zoomRef.current.scaleBy, 1.4)
  }, [])

  const zoomOut   = useCallback(() => {
    d3.select(svgRef.current).transition().duration(250)
      .call(zoomRef.current.scaleBy, 1 / 1.4)
  }, [])

  const zoomReset = useCallback(() => {
    d3.select(svgRef.current).transition().duration(400)
      .call(zoomRef.current.transform, d3.zoomIdentity)
  }, [])

  return (
    <div className="relative w-full h-full">
      <svg
        ref={svgRef}
        className="w-full h-full"
        style={{ background: THEME.bgBase }}
      />

      {/* Zoom controls */}
      <div className="absolute bottom-4 right-4 flex flex-col gap-1">
        {[
          { label: '+', title: 'Zoom in',  fn: zoomIn    },
          { label: '−', title: 'Zoom out', fn: zoomOut   },
          { label: '⊙', title: 'Reset',    fn: zoomReset },
        ].map(({ label, title, fn }) => (
          <button
            key={label}
            title={title}
            onClick={fn}
            className="w-8 h-8 flex items-center justify-center rounded
                       text-gray-300 hover:text-white
                       bg-[#13151f] hover:bg-[#1a1d2e]
                       border border-[#2d3048] hover:border-[#4a4f7a]
                       text-sm font-mono transition-colors select-none"
          >
            {label}
          </button>
        ))}
      </div>
    </div>
  )
}
