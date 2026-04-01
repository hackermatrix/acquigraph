import { useState } from 'react'
import { Overlay, Field, inputCls, primaryCls, secondaryCls } from './AddNodeModal'

/**
 * Modal for creating a new empty project.
 *
 * @param {{
 *   onSubmit: (data: {name: string}) => Promise<void>,
 *   onClose: () => void,
 * }} props
 */
export default function NewProjectModal({ onSubmit, onClose }) {
  const [name, setName]       = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError]     = useState('')

  const handleSubmit = async (e) => {
    e.preventDefault()
    const trimmed = name.trim()
    if (!trimmed) { setError('Project name is required.'); return }
    setLoading(true); setError('')
    try {
      await onSubmit({ name: trimmed })
      onClose()
    } catch {
      setError('Failed to create project. Check the backend.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <Overlay onClose={onClose}>
      <h2 className="text-base font-semibold text-white mb-1">New project</h2>
      <p className="text-xs text-gray-500 mb-4">
        Give your project a name. You can import companies from SEC EDGAR once it's created.
      </p>

      <form onSubmit={handleSubmit} className="space-y-3">
        <Field label="Project name *">
          <input
            autoFocus
            value={name}
            onChange={e => setName(e.target.value)}
            placeholder="e.g. Apex Corp M&A Analysis"
            className={inputCls}
          />
        </Field>

        {error && <p className="text-xs text-red-400">{error}</p>}

        <div className="flex gap-2 pt-1">
          <button type="button" onClick={onClose} className={secondaryCls}>
            Cancel
          </button>
          <button type="submit" disabled={loading} className={primaryCls}>
            {loading ? 'Creating…' : 'Create project'}
          </button>
        </div>
      </form>
    </Overlay>
  )
}
