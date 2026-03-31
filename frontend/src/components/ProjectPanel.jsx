import { useState } from 'react'

/**
 * ProjectPanel — sidebar list of projects with switch / delete.
 *
 * @param {{
 *   projects: object[],
 *   activeProject: object|null,
 *   onSwitch: (project: object|null) => void,
 *   onDelete: (uid: string) => void,
 * }} props
 */
export default function ProjectPanel({ projects, activeProject, onSwitch, onDelete }) {
  const [confirmDelete, setConfirmDelete] = useState(null)

  const handleDelete = (e, uid) => {
    e.stopPropagation()
    if (confirmDelete === uid) {
      onDelete(uid)
      setConfirmDelete(null)
    } else {
      setConfirmDelete(uid)
    }
  }

  return (
    <div className="space-y-1">
      {/* "All projects" option */}
      <button
        onClick={() => { onSwitch(null); setConfirmDelete(null) }}
        className={`
          w-full text-left px-2.5 py-1.5 rounded text-xs transition-colors flex items-center gap-2
          ${!activeProject
            ? 'bg-indigo-600/30 border border-indigo-500/50 text-indigo-200'
            : 'text-gray-400 hover:bg-[#1a1d2e] hover:text-gray-200 border border-transparent'}
        `}
      >
        <span className="text-[11px]">🌐</span>
        <span className="font-medium">All Projects</span>
      </button>

      {projects.length === 0 && (
        <p className="text-[10px] text-gray-600 px-2 py-1">
          No projects yet. Import a company from SEC EDGAR to create one.
        </p>
      )}

      {projects.map(p => {
        const isActive = activeProject?.uid === p.uid
        const isPending = confirmDelete === p.uid
        return (
          <div
            key={p.uid}
            onClick={() => { onSwitch(p); setConfirmDelete(null) }}
            className={`
              w-full text-left px-2.5 py-1.5 rounded text-xs transition-colors
              flex items-center gap-2 cursor-pointer group
              ${isActive
                ? 'bg-indigo-600/30 border border-indigo-500/50'
                : 'hover:bg-[#1a1d2e] border border-transparent'}
            `}
          >
            <span className="text-[11px] flex-shrink-0">🏢</span>
            <div className="flex-1 min-w-0">
              <div className={`truncate font-medium ${isActive ? 'text-indigo-200' : 'text-gray-300'}`}>
                {p.name}
              </div>
              <div className="text-[9px] text-gray-600 flex gap-1.5">
                {p.cik && <span>CIK {p.cik}</span>}
                <span>{p.node_count} node{p.node_count !== 1 ? 's' : ''}</span>
              </div>
            </div>
            <button
              onClick={e => handleDelete(e, p.uid)}
              onBlur={() => setConfirmDelete(null)}
              title={isPending ? 'Click again to confirm' : 'Delete project'}
              className={`
                flex-shrink-0 text-[10px] px-1 py-0.5 rounded transition-colors
                opacity-0 group-hover:opacity-100
                ${isPending
                  ? 'bg-red-900/60 text-red-300 border border-red-700 opacity-100'
                  : 'text-gray-600 hover:text-red-400'}
              `}
            >
              {isPending ? 'sure?' : '✕'}
            </button>
          </div>
        )
      })}
    </div>
  )
}
