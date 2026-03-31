import axios from 'axios'

const api = axios.create({
  baseURL: '/api',
  headers: { 'Content-Type': 'application/json' },
})

// ---------------------------------------------------------------------------
// Graph
// ---------------------------------------------------------------------------

/** @returns {Promise<{nodes: object[], edges: object[]}>} */
export const fetchGraph = () =>
  api.get('/graph').then(r => r.data)

/**
 * Clear the database and import the supplied graph payload.
 * @param {{nodes: object[], edges: object[]}} payload
 */
export const importGraph = (payload) =>
  api.post('/graph/import', payload).then(r => r.data)

/** @returns {Promise<{nodes: object[], edges: object[]}>} */
export const exportGraph = () =>
  api.get('/graph/export').then(r => r.data)

// ---------------------------------------------------------------------------
// Nodes
// ---------------------------------------------------------------------------

/**
 * @param {{label: string, type: string, risk: string, details?: string, metadata?: object}} data
 */
export const createNode = (data) =>
  api.post('/nodes', data).then(r => r.data)

/** @param {string} uid */
export const getNode = (uid) =>
  api.get(`/nodes/${uid}`).then(r => r.data)

/**
 * @param {string} uid
 * @param {{label?: string, type?: string, risk?: string, details?: string, metadata?: object}} data
 */
export const updateNode = (uid, data) =>
  api.put(`/nodes/${uid}`, data).then(r => r.data)

/** @param {string} uid */
export const deleteNode = (uid) =>
  api.delete(`/nodes/${uid}`).then(r => r.data)

// ---------------------------------------------------------------------------
// Edges
// ---------------------------------------------------------------------------

/**
 * @param {{source_uid: string, target_uid: string, type: string, properties?: object}} data
 */
export const createEdge = (data) =>
  api.post('/edges', data).then(r => r.data)

/** @param {string} uid */
export const deleteEdge = (uid) =>
  api.delete(`/edges/${uid}`).then(r => r.data)

// ---------------------------------------------------------------------------
// Risk
// ---------------------------------------------------------------------------

/** @returns {Promise<{total_nodes, critical_count, high_count, medium_count, low_count, top_risks}>} */
export const fetchRiskSummary = () =>
  api.get('/risk/summary').then(r => r.data)

/** Trigger full risk recalculation. @returns {Promise<RiskSummary>} */
export const propagateRisk = () =>
  api.post('/risk/propagate').then(r => r.data)

/** @param {string} uid */
export const fetchNodeRisk = (uid) =>
  api.get(`/risk/node/${uid}`).then(r => r.data)

/** @param {string} uid */
export const fetchAttackPaths = (uid) =>
  api.get(`/risk/attack-paths/${uid}`).then(r => r.data)

// ---------------------------------------------------------------------------
// EDGAR
// ---------------------------------------------------------------------------

/** @param {string} q @returns {Promise<object[]>} */
export const edgarSearch    = (q)   => api.get('/edgar/search', { params: { q } }).then(r => r.data)
export const searchEdgar    = edgarSearch

/** @param {string} cik @returns {Promise<object>} */
export const edgarGetCompany  = (cik) => api.get(`/edgar/company/${cik}`).then(r => r.data)
export const getEdgarCompany  = edgarGetCompany

/** @param {string} cik @returns {Promise<object>} */
export const edgarImport      = (cik) => api.post(`/edgar/import/${cik}`).then(r => r.data)
export const importFromEdgar  = edgarImport

/** @param {string} cik @returns {Promise<object[]>} */
export const edgarGetAcquisitions  = (cik) => api.get(`/edgar/acquisitions/${cik}`).then(r => r.data)
export const getEdgarAcquisitions  = edgarGetAcquisitions

export default api
