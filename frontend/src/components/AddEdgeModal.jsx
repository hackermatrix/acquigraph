import { useState } from 'react'
import { EDGE_TYPES, EDGE_CONFIG, NODE_CONFIG } from '../utils/constants'
import { Overlay, Field, inputCls, primaryCls, secondaryCls } from './AddNodeModal'

const INITIAL = { source_uid: '', target_uid: '', type: 'owns' }

/**
 * @param {{
 *   nodes: object[],
 *   onSubmit: (data: object) => Promise<void>,
 *   onClose: () => void,
 * }} props
 */
export default function AddEdgeModal({ nodes, onSubmit, onClose }) {
  const [form, setForm]       = useState(INITIAL)
  const [loading, setLoading] = useState(false)
  const [error, setError]     = useState('')

  const set = (k, v) => setForm(f => ({ ...f, [k]: v }))

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (!form.source_uid || !form.target_uid) { setError('Select both source and target.'); return }
    if (form.source_uid === form.target_uid)  { setError('Source and target must differ.'); return }
    setLoading(true); setError('')
    try {
      await onSubmit(form)
      onClose()
    } catch {
      setError('Failed to create edge. Check the backend.')
    } finally {
      setLoading(false)
    }
  }

  const NodeOption = ({ uid }) => {
    const n = nodes.find(n => n.uid === uid)
    return n ? `${NODE_CONFIG[n.type]?.icon ?? ''} ${n.label}` : ''
  }

  return (
    <Overlay onClose={onClose}>
      <h2 className="text-base font-semibold text-white mb-4">Add Edge</h2>

      <form onSubmit={handleSubmit} className="space-y-3">
        <Field label="Source Node">
          <select value={form.source_uid} onChange={e => set('source_uid', e.target.value)} className={inputCls}>
            <option value="">— select source —</option>
            {nodes.map(n => (
              <option key={n.uid} value={n.uid}>
                {NODE_CONFIG[n.type]?.icon ?? ''} {n.label}
              </option>
            ))}
          </select>
        </Field>

        <Field label="Target Node">
          <select value={form.target_uid} onChange={e => set('target_uid', e.target.value)} className={inputCls}>
            <option value="">— select target —</option>
            {nodes.filter(n => n.uid !== form.source_uid).map(n => (
              <option key={n.uid} value={n.uid}>
                {NODE_CONFIG[n.type]?.icon ?? ''} {n.label}
              </option>
            ))}
          </select>
        </Field>

        <Field label="Edge Type">
          <select value={form.type} onChange={e => set('type', e.target.value)} className={inputCls}>
            {EDGE_TYPES.map(t => (
              <option key={t} value={t}>{EDGE_CONFIG[t].label}</option>
            ))}
          </select>
        </Field>

        {error && <p className="text-xs text-red-400">{error}</p>}

        <div className="flex gap-2 pt-1">
          <button type="button" onClick={onClose} className={secondaryCls}>Cancel</button>
          <button type="submit" disabled={loading} className={primaryCls}>
            {loading ? 'Creating…' : 'Create Edge'}
          </button>
        </div>
      </form>
    </Overlay>
  )
}
