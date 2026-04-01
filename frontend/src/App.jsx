import { useState, useEffect, useCallback } from 'react'
import { fetchProjects, createProject, deleteProject } from './utils/api'
import ProjectsPage  from './pages/ProjectsPage'
import WorkspacePage from './pages/WorkspacePage'

/**
 * App — top-level router.
 *
 * Manages two pages:
 *   "projects"  → ProjectsPage (landing, project list)
 *   "workspace" → WorkspacePage (graph editor for one project)
 *
 * App owns the projects list so it can be passed to ProjectsPage without
 * that page needing to fetch it itself.  WorkspacePage owns its own graph
 * state via useGraph(project.uid) and is isolated from the rest.
 *
 * Navigation callbacks:
 *   onOpenProject(project)  — navigate to the workspace for that project
 *   onBackToProjects()      — return to landing and refresh the list
 */
export default function App() {
  const [currentPage,    setCurrentPage]    = useState('projects')
  const [currentProject, setCurrentProject] = useState(null)   // full ProjectResponse object
  const [projects,       setProjects]       = useState([])
  const [projectsLoading, setProjectsLoading] = useState(true)

  // ------------------------------------------------------------------
  // Projects list management
  // ------------------------------------------------------------------

  const loadProjects = useCallback(async () => {
    setProjectsLoading(true)
    try {
      const projs = await fetchProjects()
      setProjects(projs)
    } catch {
      // silently degrade — ProjectsPage renders an empty state
    } finally {
      setProjectsLoading(false)
    }
  }, [])

  useEffect(() => { loadProjects() }, [loadProjects])

  const handleCreateProject = useCallback(async (data) => {
    const project = await createProject(data)
    setProjects(prev => [project, ...prev])
    return project
  }, [])

  const handleDeleteProject = useCallback(async (uid) => {
    await deleteProject(uid)
    setProjects(prev => prev.filter(p => p.uid !== uid))
  }, [])

  // ------------------------------------------------------------------
  // Navigation
  // ------------------------------------------------------------------

  const handleOpenProject = useCallback((project) => {
    setCurrentProject(project)
    setCurrentPage('workspace')
  }, [])

  const handleBackToProjects = useCallback(async () => {
    setCurrentPage('projects')
    // Refresh the list — node/edge counts may have changed during the session
    await loadProjects()
  }, [loadProjects])

  // ------------------------------------------------------------------
  // Render
  // ------------------------------------------------------------------

  if (currentPage === 'projects') {
    return (
      <ProjectsPage
        projects={projects}
        loading={projectsLoading}
        onOpen={handleOpenProject}
        onDelete={handleDeleteProject}
        onCreateProject={handleCreateProject}
      />
    )
  }

  return (
    <WorkspacePage
      project={currentProject}
      onBackToProjects={handleBackToProjects}
    />
  )
}
