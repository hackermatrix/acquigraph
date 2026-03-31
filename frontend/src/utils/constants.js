/**
 * Centralised display constants for AcquiGraph.
 * All color values match the dark theme defined in CLAUDE.md.
 */

/** @type {Record<string, {color: string, icon: string, label: string}>} */
export const NODE_CONFIG = {
  company:    { color: '#6366f1', icon: '🏢', label: 'Company' },
  subsidiary: { color: '#f59e0b', icon: '🏗️', label: 'Subsidiary' },
  domain:     { color: '#10b981', icon: '🌐', label: 'Domain' },
  ip_range:   { color: '#3b82f6', icon: '🔗', label: 'IP Range' },
  cloud:      { color: '#8b5cf6', icon: '☁️', label: 'Cloud Asset' },
  vendor:     { color: '#ec4899', icon: '🤝', label: 'Vendor' },
}

/** @type {Record<string, {color: string, label: string, description: string}>} */
export const RISK_CONFIG = {
  critical: { color: '#ef4444', label: 'Critical', description: 'Immediate action required' },
  high:     { color: '#f97316', label: 'High',     description: 'Significant exposure' },
  medium:   { color: '#eab308', label: 'Medium',   description: 'Moderate concern' },
  low:      { color: '#22c55e', label: 'Low',      description: 'Acceptable risk' },
}

/** @type {Record<string, {color: string, label: string, dashed: boolean}>} */
export const EDGE_CONFIG = {
  acquired:         { color: '#f59e0b', label: 'Acquired',         dashed: false },
  owns:             { color: '#6366f1', label: 'Owns',             dashed: false },
  resolves_to:      { color: '#10b981', label: 'Resolves To',      dashed: true  },
  depends_on:       { color: '#ec4899', label: 'Depends On',       dashed: true  },
  provides_service: { color: '#8b5cf6', label: 'Provides Service', dashed: true  },
}

// Theme background values (mirror tailwind.config.js)
export const THEME = {
  bgBase:    '#0f1117',
  bgCard:    '#13151f',
  bgRaised:  '#1a1d2e',
  borderSubtle: '#1e2130',
  borderStrong: '#2d3048',
}

/** Risk levels ordered by severity (highest first) */
export const RISK_ORDER = ['critical', 'high', 'medium', 'low']

/** Node types available in the add-node form */
export const NODE_TYPES = Object.keys(NODE_CONFIG)

/** Edge types available in the add-edge form */
export const EDGE_TYPES = Object.keys(EDGE_CONFIG)
