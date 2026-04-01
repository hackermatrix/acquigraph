import { useState, useEffect, useRef } from 'react'
import { importEdgarToProject } from '../utils/api'

/** Pipeline steps shown to the user during import. */
const STEPS = [
  'Company found in SEC EDGAR',
  'Latest 10-K filing located',
  'Exhibit 21 found',
  'Parsing subsidiaries…',
  'Creating graph nodes',
  'Calculating risk scores',
]

/** Progress bar width (%) at each animation phase. */
const PROGRESS = [8, 22, 40, 60, 78, 92, 100]

/**
 * ImportProgress — animated step display while the EDGAR import runs.
 *
 * Because the import is a single server-side HTTP call (3–8 s), this
 * component simulates early steps automatically then waits on step 3
 * ("Parsing subsidiaries") until the API responds.  When the response
 * arrives it advances through the remaining steps quickly.
 *
 * @param {{
 *   projectUid:  string,
 *   cik:         string,
 *   companyName: string,
 *   onDone:      () => void,   called when user clicks "Open Project" or "Open anyway"
 *   onClose:     () => void,
 * }} props
 */
export default function ImportProgress({ projectUid, cik, companyName, onDone, onClose }) {
  /** 0–5 = index of the step currently in progress (previous steps complete). */
  const [phase,  setPhase]  = useState(0)
  /** 'loading' | 'done' | 'error' */
  const [status, setStatus] = useState('loading')
  const [result, setResult] = useState(null)
  const [error,  setError]  = useState('')

  // We need to read the current phase value inside the API .then() callback
  // without the callback being stale.  A ref avoids a dependency on phase.
  const phaseRef          = useRef(0)
  const pendingAdvanceRef = useRef(null)   // fn to call once phase >= 3

  // Keep ref in sync
  useEffect(() => {
    phaseRef.current = phase

    // If the API resolved while we were still animating through the first
    // steps, fire the queued completion now that we've caught up to step 3.
    if (phase >= 3 && pendingAdvanceRef.current) {
      const advance = pendingAdvanceRef.current
      pendingAdvanceRef.current = null
      advance()
    }
  }, [phase])

  // Auto-advance through phases 0 → 1 → 2 → 3 (simulated progress)
  useEffect(() => {
    const ids = [
      setTimeout(() => setPhase(1), 700),
      setTimeout(() => setPhase(2), 1500),
      setTimeout(() => setPhase(3), 2700),
    ]
    return () => ids.forEach(clearTimeout)
  }, [])

  // Fire the actual API call once on mount
  useEffect(() => {
    const advance = (data) => {
      // Rapid completion: 4 → 5 → done
      setPhase(4)
      setTimeout(() => setPhase(5), 420)
      setTimeout(() => {
        setResult(data)
        setStatus('done')
      }, 820)
    }

    importEdgarToProject(projectUid, cik)
      .then(data => {
        if (phaseRef.current >= 3) {
          advance(data)
        } else {
          // Animation hasn't reached step 3 yet — queue up completion
          pendingAdvanceRef.current = () => advance(data)
        }
      })
      .catch(err => {
        const msg =
          err?.response?.data?.detail ??
          'Import failed. SEC EDGAR may be unavailable, or this company has no Exhibit 21.'
        setError(msg)
        setStatus('error')
      })
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const progressPct = status === 'done' ? 100 : PROGRESS[phase] ?? 8

  return (
    <div className="p-5">
      {/* Header */}
      <div className="flex items-start justify-between mb-5">
        <div>
          <h2 className="text-sm font-semibold text-white">Importing from SEC EDGAR</h2>
          <p className="text-[11px] text-gray-500 mt-0.5 truncate max-w-[300px]">{companyName}</p>
        </div>
        {status !== 'loading' && (
          <button
            onClick={onClose}
            className="text-gray-600 hover:text-gray-300 text-lg leading-none ml-3 flex-shrink-0"
          >
            ✕
          </button>
        )}
      </div>

      {/* Step list */}
      <ul className="space-y-2.5 mb-5">
        {STEPS.map((label, i) => {
          const icon = stepIcon(i, phase, status)
          const isActive = i === phase && status === 'loading'
          const isDone   = i < phase || status === 'done'

          return (
            <li key={i} className="flex items-center gap-3">
              <span className="text-base w-5 flex-shrink-0 text-center select-none">
                {icon}
              </span>
              <span className={`text-xs transition-colors ${
                isDone    ? 'text-gray-300' :
                isActive  ? 'text-white font-medium' :
                status === 'error' && i === phase ? 'text-red-400' :
                'text-gray-600'
              }`}>
                {label}
                {isActive && <PulseDots />}
              </span>
            </li>
          )
        })}
      </ul>

      {/* Progress bar */}
      <div className="w-full h-1 bg-[#1e2130] rounded-full overflow-hidden mb-5">
        <div
          className={`h-full rounded-full transition-all duration-500 ease-out ${
            status === 'error' ? 'bg-red-600' : 'bg-indigo-500'
          }`}
          style={{ width: `${status === 'error' ? phaseRef.current / STEPS.length * 100 : progressPct}%` }}
        />
      </div>

      {/* Done state */}
      {status === 'done' && result && (
        <div className="space-y-3">
          <div className="bg-[#1a1d2e] border border-[#2d3048] rounded-lg p-3 space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-xs text-gray-400">Subsidiaries imported</span>
              <span className="text-sm font-semibold text-green-400">
                {result.subsidiaries_imported}
                {result.subsidiaries_found > result.subsidiaries_imported && (
                  <span className="text-[10px] text-gray-500 font-normal ml-1">
                    / {result.subsidiaries_found} found
                  </span>
                )}
              </span>
            </div>
            {result.filing_date && (
              <div className="flex items-center justify-between">
                <span className="text-xs text-gray-400">Filing date</span>
                <span className="text-xs text-gray-300">{result.filing_date}</span>
              </div>
            )}
          </div>

          {/* Non-fatal warnings */}
          {result.errors?.length > 0 && (
            <div className="bg-amber-950/30 border border-amber-800/40 rounded p-2.5 max-h-20 overflow-y-auto">
              <p className="text-[10px] text-amber-400 font-medium mb-1">
                {result.errors.length} warning{result.errors.length !== 1 ? 's' : ''}
              </p>
              {result.errors.map((w, i) => (
                <p key={i} className="text-[10px] text-amber-300/70 leading-relaxed">{w}</p>
              ))}
            </div>
          )}

          <button
            onClick={onDone}
            className="w-full bg-indigo-600 hover:bg-indigo-500 text-white text-sm font-medium py-2 rounded-lg transition-colors"
          >
            Open Project →
          </button>
        </div>
      )}

      {/* Error state */}
      {status === 'error' && (
        <div className="space-y-3">
          <div className="bg-red-950/30 border border-red-800/40 rounded-lg p-3">
            <p className="text-xs text-red-300 leading-relaxed">{error}</p>
          </div>
          <p className="text-[11px] text-gray-500 leading-relaxed">
            The project was created. You can add nodes manually or retry the import later.
          </p>
          <div className="flex gap-2">
            <button
              onClick={onClose}
              className="flex-1 py-2 rounded-lg border border-[#2d3048] bg-[#1a1d2e] hover:bg-[#21253a] text-gray-300 text-xs transition-colors"
            >
              Close
            </button>
            <button
              onClick={onDone}
              className="flex-1 py-2 rounded-lg border border-indigo-800/50 bg-indigo-900/30 hover:bg-indigo-900/60 text-indigo-300 text-xs transition-colors"
            >
              Open anyway
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/**
 * Return the icon for a single step row.
 * @param {number} stepIdx   0-based step index
 * @param {number} phase     current animation phase (= index of active step)
 * @param {string} status    'loading' | 'done' | 'error'
 */
function stepIcon(stepIdx, phase, status) {
  if (status === 'done')                       return '✅'
  if (status === 'error' && stepIdx === phase) return '❌'
  if (stepIdx < phase)                         return '✅'
  if (stepIdx === phase)                       return '⏳'
  return '○'
}

/** Three animated dots appended to an in-progress step label. */
function PulseDots() {
  return (
    <span className="inline-flex gap-0.5 ml-1 align-middle">
      {[0, 1, 2].map(i => (
        <span
          key={i}
          className="w-1 h-1 rounded-full bg-indigo-400 inline-block animate-bounce"
          style={{ animationDelay: `${i * 150}ms` }}
        />
      ))}
    </span>
  )
}
