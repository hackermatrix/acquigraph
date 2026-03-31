import { useEffect, useRef, useCallback } from 'react'
import * as d3 from 'd3'
import { NODE_CONFIG, RISK_CONFIG, EDGE_CONFIG, THEME } from '../utils/constants'

const NODE_RADIUS = 22
const LABEL_MAX   = 20

/** Truncate a string to maxLen chars with ellipsis */
const trunc = (s, maxLen = LABEL_MAX) =>
  s.length > maxLen ? s.slice(0, maxLen - 1) + '…' : s

/** Curved path between two nodes, offset so overlapping edges don't stack */
function linkArc(d) {
  const dx = d.target.x - d.source.x
  const dy = d.target.y - d.source.y
  const dist = Math.sqrt(dx * dx + dy * dy) || 1
  // Shorten path so arrow tip sits at node edge, not centre
  const offsetSrc = NODE_RADIUS + 2
  const offsetTgt = NODE_RADIUS + 8
  const sx = d.source.x + (dx / dist) * offsetSrc
  const sy = d.source.y + (dy / dist) * offsetSrc
  const tx = d.target.x - (dx / dist) * offsetTgt
  const ty = d.target.y - (dy / dist) * offsetTgt
  const mx = (sx + tx) / 2 - (dy / dist) * 30
  const my = (sy + ty) / 2 + (dx / dist) * 30
  return `M${sx},${sy} Q${mx},${my} ${tx},${ty}`
}

/**
 * Graph — D3 force-directed graph visualization.
 *
 * @param {{
 *   nodes: object[],
 *   edges: object[],
 *   selectedId: string|null,
 *   onSelectNode: (node: object|null) => void,
 * }} props
 */
export default function Graph({ nodes = [], edges = [], selectedId, onSelectNode }) {
  const svgRef     = useRef(null)
  const simRef     = useRef(null)
  const zoomRef    = useRef(null)
  const gRef       = useRef(null)   // root <g> that zoom transforms

  // ------------------------------------------------------------------
  // Build / rebuild the simulation whenever data changes
  // ------------------------------------------------------------------
  useEffect(() => {
    if (!svgRef.current) return

    const svg    = d3.select(svgRef.current)
    const width  = svgRef.current.clientWidth  || 900
    const height = svgRef.current.clientHeight || 600

    // Wipe previous render
    svg.selectAll('*').remove()

    // ---- Defs: arrowhead markers + grid pattern ----
    const defs = svg.append('defs')

    // One arrowhead per edge type colour
    Object.entries(EDGE_CONFIG).forEach(([type, cfg]) => {
      defs.append('marker')
        .attr('id', `arrow-${type}`)
        .attr('viewBox', '0 -5 10 10')
        .attr('refX', 10)
        .attr('refY', 0)
        .attr('markerWidth', 6)
        .attr('markerHeight', 6)
        .attr('orient', 'auto')
        .append('path')
        .attr('d', 'M0,-5L10,0L0,5')
        .attr('fill', cfg.color)
    })

    // Glow filter for selected node
    const glow = defs.append('filter').attr('id', 'glow')
    glow.append('feGaussianBlur').attr('stdDeviation', '4').attr('result', 'blur')
    const feMerge = glow.append('feMerge')
    feMerge.append('feMergeNode').attr('in', 'blur')
    feMerge.append('feMergeNode').attr('in', 'SourceGraphic')

    // Grid background pattern
    defs.append('pattern')
      .attr('id', 'grid')
      .attr('width', 40)
      .attr('height', 40)
      .attr('patternUnits', 'userSpaceOnUse')
      .append('path')
      .attr('d', 'M 40 0 L 0 0 0 40')
      .attr('fill', 'none')
      .attr('stroke', THEME.borderSubtle)
      .attr('stroke-width', 0.5)

    // ---- Zoom + pan ----
    const zoom = d3.zoom()
      .scaleExtent([0.15, 4])
      .on('zoom', (event) => {
        g.attr('transform', event.transform)
      })
    zoomRef.current = zoom
    svg.call(zoom)

    // Click on blank SVG to deselect
    svg.on('click', (event) => {
      if (event.target === svgRef.current) onSelectNode(null)
    })

    // Grid rect (fills the SVG viewport in user-space, survives zoom)
    svg.append('rect')
      .attr('width', '100%')
      .attr('height', '100%')
      .attr('fill', 'url(#grid)')

    // Root transform group
    const g = svg.append('g')
    gRef.current = g

    if (nodes.length === 0) {
      svg.append('text')
        .attr('x', width / 2).attr('y', height / 2)
        .attr('text-anchor', 'middle')
        .attr('fill', '#4b5563')
        .attr('font-size', 14)
        .text('No graph data — seed the database or import a graph.')
      return
    }

    // ---- Simulation ----
    const simNodes = nodes.map(n => ({ ...n }))
    const uidIndex = Object.fromEntries(simNodes.map(n => [n.uid, n]))
    const simLinks = edges
      .map(e => ({
        ...e,
        source: uidIndex[e.source_uid],
        target: uidIndex[e.target_uid],
      }))
      .filter(e => e.source && e.target)

    const sim = d3.forceSimulation(simNodes)
      .force('link',    d3.forceLink(simLinks).id(d => d.uid).distance(120))
      .force('charge',  d3.forceManyBody().strength(-300))
      .force('center',  d3.forceCenter(width / 2, height / 2))
      .force('collide', d3.forceCollide(40))
    simRef.current = sim

    // ---- Edges ----
    const linkGroup = g.append('g').attr('class', 'links')
    const linkEl = linkGroup.selectAll('path')
      .data(simLinks)
      .join('path')
      .attr('fill', 'none')
      .attr('stroke',       d => EDGE_CONFIG[d.type]?.color ?? '#6b7280')
      .attr('stroke-width', 1.5)
      .attr('stroke-dasharray', d => EDGE_CONFIG[d.type]?.dashed ? '5,4' : null)
      .attr('marker-end',   d => `url(#arrow-${d.type})`)
      .attr('opacity', 0.7)

    // ---- Edge labels ----
    const edgeLabelEl = g.append('g').attr('class', 'edge-labels')
      .selectAll('text')
      .data(simLinks)
      .join('text')
      .attr('text-anchor', 'middle')
      .attr('font-size', 9)
      .attr('fill', d => EDGE_CONFIG[d.type]?.color ?? '#6b7280')
      .attr('opacity', 0.75)
      .text(d => EDGE_CONFIG[d.type]?.label ?? d.type)

    // ---- Nodes ----
    const nodeGroup = g.append('g').attr('class', 'nodes')
    const nodeEl = nodeGroup.selectAll('g')
      .data(simNodes, d => d.uid)
      .join('g')
      .attr('class', 'node')
      .style('cursor', 'pointer')
      .on('click', (event, d) => {
        event.stopPropagation()
        onSelectNode(d)
      })

    // Drag behaviour
    const drag = d3.drag()
      .on('start', (event, d) => {
        if (!event.active) sim.alphaTarget(0.3).restart()
        d.fx = d.x; d.fy = d.y
      })
      .on('drag', (event, d) => {
        d.fx = event.x; d.fy = event.y
      })
      .on('end', (event, d) => {
        if (!event.active) sim.alphaTarget(0)
        d.fx = null; d.fy = null
      })
    nodeEl.call(drag)

    // Outer glow ring for critical nodes
    nodeEl.filter(d => d.risk === 'critical')
      .append('circle')
      .attr('r', NODE_RADIUS + 6)
      .attr('fill', 'none')
      .attr('stroke', RISK_CONFIG.critical.color)
      .attr('stroke-width', 1.5)
      .attr('opacity', 0.4)
      .attr('stroke-dasharray', '4,3')

    // Node body circle
    nodeEl.append('circle')
      .attr('r', NODE_RADIUS)
      .attr('fill', d => NODE_CONFIG[d.type]?.color ?? '#6b7280')
      .attr('fill-opacity', 0.2)
      .attr('stroke', d => RISK_CONFIG[d.risk]?.color ?? '#6b7280')
      .attr('stroke-width', d => d.risk === 'critical' ? 2.5 : 1.5)
      .attr('stroke-dasharray', d => d.risk === 'critical' ? '5,3' : null)

    // Emoji icon
    nodeEl.append('text')
      .attr('text-anchor', 'middle')
      .attr('dominant-baseline', 'central')
      .attr('font-size', 14)
      .attr('y', 1)
      .attr('pointer-events', 'none')
      .text(d => NODE_CONFIG[d.type]?.icon ?? '?')

    // Node label below circle
    nodeEl.append('text')
      .attr('text-anchor', 'middle')
      .attr('y', NODE_RADIUS + 13)
      .attr('font-size', 10)
      .attr('fill', '#d1d5db')
      .attr('pointer-events', 'none')
      .text(d => trunc(d.label))

    // Risk score badge (small, top-right of circle)
    nodeEl.append('text')
      .attr('text-anchor', 'middle')
      .attr('x', NODE_RADIUS - 4)
      .attr('y', -NODE_RADIUS + 8)
      .attr('font-size', 8)
      .attr('font-weight', 'bold')
      .attr('fill', d => RISK_CONFIG[d.risk]?.color ?? '#6b7280')
      .attr('pointer-events', 'none')
      .text(d => d.risk_score != null ? d.risk_score.toFixed(1) : '')

    // ---- Selection ring (updated reactively via separate effect) ----
    // Drawn last so it renders on top
    const selectionRing = g.append('g').attr('class', 'selection')

    // ---- Tick ----
    sim.on('tick', () => {
      linkEl.attr('d', linkArc)

      edgeLabelEl
        .attr('x', d => {
          const mx = (d.source.x + d.target.x) / 2
          const dy = d.target.y - d.source.y
          const dist = Math.sqrt(
            (d.target.x - d.source.x) ** 2 + dy ** 2
          ) || 1
          return mx - (dy / dist) * 30
        })
        .attr('y', d => {
          const my = (d.source.y + d.target.y) / 2
          const dx = d.target.x - d.source.x
          const dist = Math.sqrt(
            dx ** 2 + (d.target.y - d.source.y) ** 2
          ) || 1
          return my + (dx / dist) * 30
        })

      nodeEl.attr('transform', d => `translate(${d.x},${d.y})`)
    })

    // Initial zoom-to-fit after simulation settles
    sim.on('end', () => {
      const bounds = g.node().getBBox()
      if (!bounds.width) return
      const padding = 60
      const scale = Math.min(
        (width  - padding * 2) / bounds.width,
        (height - padding * 2) / bounds.height,
        1.5
      )
      const tx = width  / 2 - scale * (bounds.x + bounds.width  / 2)
      const ty = height / 2 - scale * (bounds.y + bounds.height / 2)
      svg.transition().duration(600)
        .call(zoom.transform, d3.zoomIdentity.translate(tx, ty).scale(scale))
    })

    return () => { sim.stop() }
  }, [nodes, edges]) // eslint-disable-line react-hooks/exhaustive-deps

  // ------------------------------------------------------------------
  // Selection ring — update without rebuilding the whole graph
  // ------------------------------------------------------------------
  useEffect(() => {
    if (!gRef.current) return
    const selGroup = gRef.current.select('.selection')
    selGroup.selectAll('*').remove()

    if (!selectedId) return

    // Find the live sim node so we have its position
    const simNode = gRef.current.select('.nodes')
      .selectAll('g.node')
      .filter(d => d.uid === selectedId)

    if (simNode.empty()) return

    const d = simNode.datum()

    selGroup.append('circle')
      .attr('cx', d.x).attr('cy', d.y)
      .attr('r', NODE_RADIUS + 9)
      .attr('fill', 'none')
      .attr('stroke', '#ffffff')
      .attr('stroke-width', 2)
      .attr('opacity', 0.9)
      .attr('filter', 'url(#glow)')
      .attr('class', 'selection-ring')

    // Re-draw on every tick so ring follows dragged node
    simRef.current?.on('tick.selection', () => {
      selGroup.select('.selection-ring')
        .attr('cx', d.x)
        .attr('cy', d.y)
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

      {/* Zoom controls — bottom right */}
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
