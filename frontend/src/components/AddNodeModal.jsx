import { useState } from 'react'
import { NODE_TYPES, RISK_ORDER, NODE_CONFIG, RISK_CONFIG } from '../utils/constants'

const INITIAL = { label: '', type: 'company', risk: 'low', details: '' }

/**
 * @param {{
 *   onSubmit: (data: object) => Promise<void>,
 *   onClose: () => void,
 * }} props
 */
export default function AddNodeModal({ onSubmit, onClose }) {
  const [form, setForm]       = useState(INITIAL)
  const [loading, setLoading] = useState(false)
  const [error, setError]     = useState('')

  const set = (k, v) => setForm(f => ({ ...f, [k]: v }))

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (!form.label.trim()) { setError('Label is required.'); return }
    setLoading(true); setError('')
    try {
      await onSubmit({ ...form, label: form.label.trim() })
      onClose()
    } catch {
      setError('Failed to create node. Check the backend.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <Overlay onClose={onClose}>
      <h2 className="text-base font-semibold text-white mb-4">Add Node</h2>

      <form onSubmit={handleSubmit} className="space-y-3">
        <Field label="Label *">
          <input
            autoFocus
            value={form.label}
            onChange={e => set('label', e.target.value)}
            placeholder="e.g. Apex Corp"
            className={inputCls}
          />
        </Field>

        <Field label="Type">
          <select value={form.type} onChange={e => set('type', e.target.value)} className={inputCls}>
            {NODE_TYPES.map(t => (
              <option key={t} value={t}>{NODE_CONFIG[t].icon} {NODE_CONFIG[t].label}</option>
            ))}
          </select>
        </Field>

        <Field label="Risk Level">
          <select value={form.risk} onChange={e => set('risk', e.target.value)} className={inputCls}>
            {RISK_ORDER.map(r => (
              <option key={r} value={r}>{RISK_CONFIG[r].label}</option>
            ))}
          </select>
        </Field>

        <Field label="Details">
          <textarea
            value={form.details}
            onChange={e => set('details', e.target.value)}
            rows={3}
            placeholder="Optional description…"
            className={inputCls + ' resize-none'}
          />
        </Field>

        {error && <p className="text-xs text-red-400">{error}</p>}

        <div className="flex gap-2 pt-1">
          <button type="button" onClick={onClose} className={secondaryCls}>Cancel</button>
          <button type="submit" disabled={loading} className={primaryCls}>
            {loading ? 'Creating…' : 'Create Node'}
          </button>
        </div>
      </form>
    </Overlay>
  )
}

// ---- shared sub-components & styles ----

function Overlay({ onClose, children }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      <div className="absolute inset-0 bg-black/60 backdrop-blur-sm" onClick={onClose} />
      <div className="relative bg-[#13151f] border border-[#2d3048] rounded-lg p-5 w-full max-w-sm shadow-2xl">
        {children}
      </div>
    </div>
  )
}

function Field({ label, children }) {
  return (
    <div>
      <label className="block text-xs text-gray-400 mb-1">{label}</label>
      {children}
    </div>
  )
}

const inputCls = `
  w-full bg-[#1a1d2e] border border-[#2d3048] rounded px-3 py-1.5
  text-sm text-gray-200 focus:outline-none focus:border-indigo-500
  focus:ring-1 focus:ring-indigo-500 transition-colors
`

const primaryCls = `
  flex-1 bg-indigo-600 hover:bg-indigo-500 text-white text-sm
  py-1.5 px-4 rounded transition-colors disabled:opacity-50
`

const secondaryCls = `
  flex-1 bg-[#1a1d2e] hover:bg-[#21253a] text-gray-300 text-sm
  py-1.5 px-4 rounded border border-[#2d3048] transition-colors
`

export { Overlay, Field, inputCls, primaryCls, secondaryCls }
