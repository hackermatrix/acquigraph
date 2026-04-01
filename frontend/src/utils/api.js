import axios from 'axios'

const api = axios.create({
  baseURL: '/api',
  headers: { 'Content-Type': 'application/json' },
})

// ---------------------------------------------------------------------------
// Graph
// ---------------------------------------------------------------------------

/** @param {string|null} projectId @returns {Promise<{nodes: object[], edges: object[]}>} */
export const fetchGraph = (projectId) =>
  api.get('/graph', { params: projectId ? { project_id: projectId } : {} }).then(r => r.data)

/**
 * Fetch the graph for a specific project via the project-scoped endpoint.
 * Preferred over fetchGraph(projectId) for workspace views.
 * @param {string} projectUid
 * @returns {Promise<{nodes: object[], edges: object[]}>}
 */
export const fetchProjectGraph = (projectUid) =>
  api.get(`/projects/${projectUid}/graph`).then(r => r.data)

/**
 * Fetch the graph with subsidiary clustering applied for large projects.
 * @param {string} projectUid
 * @returns {Promise<{clusters: object[], unclustered_nodes: object[], edges: object[], is_clustered: boolean}>}
 */
export const fetchClusteredProjectGraph = (projectUid) =>
  api.get(`/projects/${projectUid}/graph/clustered`).then(r => r.data)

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

/** @returns {Promise<RiskSummary>} */
export const fetchRiskSummary = (projectUid) =>
  api.get('/risk/summary', {
    params: projectUid ? { project_uid: projectUid } : {},
  }).then(r => r.data)

/**
 * Fetch risk summary scoped to a specific project via the project endpoint.
 * @param {string} projectUid
 * @returns {Promise<RiskSummary>}
 */
export const fetchProjectRiskSummary = (projectUid) =>
  api.get(`/projects/${projectUid}/risk/summary`).then(r => r.data)

/**
 * Trigger full risk recalculation, optionally scoped to one project.
 * @param {string|null} [projectUid]
 * @returns {Promise<RiskSummary>}
 */
export const propagateRisk = (projectUid) =>
  api.post('/risk/propagate', null, {
    params: projectUid ? { project_uid: projectUid } : {},
  }).then(r => r.data)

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

/**
 * Run the full EDGAR import pipeline for an existing project.
 * @param {string} projectUid
 * @param {string} cik
 * @returns {Promise<{company: object, subsidiaries_found: number, subsidiaries_imported: number, filing_date: string|null, errors: string[]}>}
 */
export const importEdgarToProject = (projectUid, cik) =>
  api.post(`/edgar/import/${projectUid}`, { cik }).then(r => r.data)

/** @param {string} cik @returns {Promise<object[]>} */
export const edgarGetAcquisitions  = (cik) => api.get(`/edgar/acquisitions/${cik}`).then(r => r.data)
export const getEdgarAcquisitions  = edgarGetAcquisitions

// ---------------------------------------------------------------------------
// Projects
// ---------------------------------------------------------------------------

/** @returns {Promise<object[]>} */
export const fetchProjects = () =>
  api.get('/projects').then(r => r.data)

/** Alias matching the spec naming. */
export const listProjects = fetchProjects

/** @param {{name: string, company_name?: string, cik?: string}} data */
export const createProject = (data) =>
  api.post('/projects', data).then(r => r.data)

/** @param {string} uid */
export const deleteProject = (uid) =>
  api.delete(`/projects/${uid}`).then(r => r.data)

export default api
