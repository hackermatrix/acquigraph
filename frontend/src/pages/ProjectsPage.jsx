import { useState } from 'react'
import NewProjectModal from '../components/NewProjectModal'

/**
 * Landing page — lists all projects and lets the user open or create one.
 *
 * @param {{
 *   projects: object[],
 *   loading: boolean,
 *   onOpen: (project: object) => void,
 *   onDelete: (uid: string) => Promise<void>,
 *   onCreateProject: (data: {name: string}) => Promise<object>,
 * }} props
 */
export default function ProjectsPage({ projects, loading, onOpen, onDelete, onCreateProject }) {
  const [showModal, setShowModal]     = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(null)
  const [deleting, setDeleting]       = useState(null)

  const handleCreate = async (data) => {
    const project = await onCreateProject(data)
    // Auto-open the newly created project
    onOpen(project)
  }

  const handleDelete = async (e, uid) => {
    e.stopPropagation()
    if (confirmDelete === uid) {
      setDeleting(uid)
      try {
        await onDelete(uid)
      } finally {
        setDeleting(null)
        setConfirmDelete(null)
      }
    } else {
      setConfirmDelete(uid)
    }
  }

  const handleCardClick = (project) => {
    setConfirmDelete(null)
    onOpen(project)
  }

  return (
    <div className="min-h-screen bg-[#0f1117] text-gray-200 flex flex-col items-center px-4 py-16">

      {/* Logo */}
      <div className="flex items-center gap-3 mb-12">
        <span className="text-4xl">🕸️</span>
        <div>
          <div className="text-2xl font-bold text-white tracking-tight">AcquiGraph</div>
          <div className="text-xs text-gray-500">M&A Attack Surface Visualizer</div>
        </div>
      </div>

      {/* Container */}
      <div className="w-full max-w-[640px]">

        <div className="flex items-center justify-between mb-4">
          <h1 className="text-sm font-semibold text-gray-300 uppercase tracking-widest">
            Your projects
          </h1>
          {projects.length > 0 && (
            <span className="text-xs text-gray-600">{projects.length} project{projects.length !== 1 ? 's' : ''}</span>
          )}
        </div>

        {/* Project list */}
        {loading ? (
          <div className="flex flex-col items-center py-16 text-gray-600">
            <span className="text-2xl animate-pulse mb-2">🕸️</span>
            <span className="text-xs">Loading…</span>
          </div>
        ) : projects.length === 0 ? (
          <EmptyState onNew={() => setShowModal(true)} />
        ) : (
          <ul className="space-y-2 mb-6">
            {projects.map(project => (
              <ProjectCard
                key={project.uid}
                project={project}
                confirmDelete={confirmDelete}
                deleting={deleting}
                onClick={() => handleCardClick(project)}
                onDelete={(e) => handleDelete(e, project.uid)}
                onCancelDelete={(e) => { e.stopPropagation(); setConfirmDelete(null) }}
              />
            ))}
          </ul>
        )}

        {/* New project button — always visible when list is shown */}
        {!loading && projects.length > 0 && (
          <button
            onClick={() => setShowModal(true)}
            className="
              w-full py-2.5 rounded-lg border border-dashed border-[#2d3048]
              text-sm text-gray-500 hover:text-gray-300 hover:border-indigo-600/50
              hover:bg-indigo-600/5 transition-colors flex items-center justify-center gap-2
            "
          >
            <span className="text-base">+</span>
            New project
          </button>
        )}
      </div>

      {showModal && (
        <NewProjectModal
          onSubmit={handleCreate}
          onClose={() => setShowModal(false)}
        />
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Sub-components
// ---------------------------------------------------------------------------

/**
 * @param {{
 *   project: object,
 *   confirmDelete: string|null,
 *   deleting: string|null,
 *   onClick: () => void,
 *   onDelete: (e: Event) => void,
 *   onCancelDelete: (e: Event) => void,
 * }} props
 */
function ProjectCard({ project, confirmDelete, deleting, onClick, onDelete, onCancelDelete }) {
  const isPending  = confirmDelete === project.uid
  const isDeleting = deleting === project.uid

  return (
    <li
      onClick={onClick}
      className="
        group relative flex items-center gap-4 px-4 py-3.5 rounded-lg cursor-pointer
        bg-[#13151f] border border-[#1e2130]
        hover:border-indigo-600/40 hover:bg-[#15172a]
        transition-all duration-150
      "
    >
      {/* Icon */}
      <span className="text-xl flex-shrink-0 select-none">🏢</span>

      {/* Content */}
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2 mb-0.5">
          <span className="font-semibold text-sm text-white truncate">
            {project.name}
          </span>
          {project.ticker && (
            <span className="
              flex-shrink-0 text-[10px] font-mono px-1.5 py-0.5 rounded
              bg-indigo-900/40 text-indigo-300 border border-indigo-800/50
            ">
              {project.ticker}
            </span>
          )}
        </div>
        <div className="flex items-center gap-3 text-[11px] text-gray-600">
          <span>{project.node_count ?? 0} node{(project.node_count ?? 0) !== 1 ? 's' : ''}</span>
          <span className="text-gray-700">·</span>
          <span>{timeAgo(project.updated_at)}</span>
          {project.industry && (
            <>
              <span className="text-gray-700">·</span>
              <span className="truncate max-w-[200px]">{project.industry}</span>
            </>
          )}
        </div>
      </div>

      {/* Delete control */}
      <div className="flex-shrink-0 flex items-center gap-1.5" onClick={e => e.stopPropagation()}>
        {isPending ? (
          <>
            <button
              onClick={onDelete}
              disabled={isDeleting}
              className="
                text-[11px] px-2 py-1 rounded
                bg-red-900/50 text-red-300 border border-red-700/60
                hover:bg-red-900 transition-colors disabled:opacity-50
              "
            >
              {isDeleting ? '…' : 'Delete'}
            </button>
            <button
              onClick={onCancelDelete}
              className="text-[11px] px-2 py-1 rounded text-gray-500 hover:text-gray-300 transition-colors"
            >
              Cancel
            </button>
          </>
        ) : (
          <button
            onClick={onDelete}
            title="Delete project"
            className="
              text-[11px] px-2 py-1 rounded
              text-gray-700 hover:text-red-400 hover:bg-red-900/20
              opacity-0 group-hover:opacity-100
              transition-all duration-100
            "
          >
            ✕
          </button>
        )}
      </div>
    </li>
  )
}

function EmptyState({ onNew }) {
  return (
    <div className="flex flex-col items-center py-16 text-center">
      <span className="text-4xl mb-4 opacity-30">🕸️</span>
      <p className="text-sm text-gray-500 mb-6">
        No projects yet. Create one to get started.
      </p>
      <button
        onClick={onNew}
        className="
          px-5 py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-500
          text-white text-sm font-medium transition-colors
        "
      >
        Create your first project
      </button>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/**
 * Convert an ISO date string to a human-readable relative time string.
 * @param {string|null|undefined} dateStr
 * @returns {string}
 */
function timeAgo(dateStr) {
  if (!dateStr) return 'never updated'
  const seconds = Math.floor((Date.now() - new Date(dateStr).getTime()) / 1000)
  if (seconds < 5)   return 'just now'
  if (seconds < 60)  return `${seconds}s ago`
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60)  return `${minutes} minute${minutes !== 1 ? 's' : ''} ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24)    return `${hours} hour${hours !== 1 ? 's' : ''} ago`
  const days = Math.floor(hours / 24)
  if (days < 30)     return `${days} day${days !== 1 ? 's' : ''} ago`
  const months = Math.floor(days / 30)
  return `${months} month${months !== 1 ? 's' : ''} ago`
}
