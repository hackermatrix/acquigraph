import { useState, useEffect, useRef } from 'react'
import { edgarSearch, createProject } from '../utils/api'
import ImportProgress from './ImportProgress'

// ---------------------------------------------------------------------------
// Debounce hook (local — avoids a shared-hooks dependency for one use)
// ---------------------------------------------------------------------------
function useDebounce(value, delay) {
  const [debounced, setDebounced] = useState(value)
  useEffect(() => {
    const id = setTimeout(() => setDebounced(value), delay)
    return () => clearTimeout(id)
  }, [value, delay])
  return debounced
}

// ---------------------------------------------------------------------------
// Main component
// ---------------------------------------------------------------------------

/**
 * Two-step modal for creating a new project.
 *
 * Step 1 — Search:
 *   Debounced EDGAR full-text search as the user types. Dropdown shows
 *   company name, ticker, and industry. "Or create manually" skips EDGAR
 *   and creates an empty project with whatever is in the input box.
 *
 * Step 2 — Confirm + Import:
 *   Shows the selected company card and a "Create & Import" CTA. On click:
 *     a. POST /api/projects  → creates the project record
 *     b. Renders <ImportProgress> which fires POST /api/edgar/import/{uid}
 *
 * @param {{
 *   onCreateProject: (data: object) => Promise<object>,
 *   onOpen:          (project: object) => void,
 *   onClose:         () => void,
 * }} props
 */
export default function NewProjectModal({ onCreateProject, onOpen, onClose }) {
  const [step, setStep] = useState('search')  // 'search' | 'confirm' | 'importing'

  // Search step state
  const [query,        setQuery]        = useState('')
  const [results,      setResults]      = useState([])
  const [searching,    setSearching]    = useState(false)
  const [searchErr,    setSearchErr]    = useState('')
  const [showDropdown, setShowDropdown] = useState(false)

  // Confirm + import state
  const [selected,        setSelected]        = useState(null)   // EDGAR result
  const [createdProject,  setCreatedProject]  = useState(null)
  const [creating,        setCreating]        = useState(false)
  const [createErr,       setCreateErr]       = useState('')

  const debouncedQuery = useDebounce(query.trim(), 300)
  const inputRef       = useRef(null)
  const containerRef   = useRef(null)

  // ---- EDGAR search -------------------------------------------------------
  useEffect(() => {
    if (debouncedQuery.length < 2) {
      setResults([]); setShowDropdown(false); setSearchErr(''); return
    }
    let cancelled = false
    setSearching(true); setSearchErr('')

    edgarSearch(debouncedQuery)
      .then(data => {
        if (cancelled) return
        setResults(data)
        setShowDropdown(data.length > 0)
      })
      .catch(() => {
        if (cancelled) return
        setSearchErr('Search failed — is the backend running?')
        setShowDropdown(false)
      })
      .finally(() => { if (!cancelled) setSearching(false) })

    return () => { cancelled = true }
  }, [debouncedQuery])

  // ---- Close dropdown on outside click ------------------------------------
  useEffect(() => {
    const handler = (e) => {
      if (containerRef.current && !containerRef.current.contains(e.target))
        setShowDropdown(false)
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [])

  // ---- Step 1 actions -----------------------------------------------------
  const handleSelectResult = (company) => {
    setSelected(company)
    setShowDropdown(false)
    setStep('confirm')
  }

  const handleManual = async () => {
    const name = query.trim() || 'New Project'
    try {
      const project = await onCreateProject({ name })
      onOpen(project)
      onClose()
    } catch {
      setSearchErr('Failed to create project. Check the backend.')
    }
  }

  // ---- Step 2 action ------------------------------------------------------
  const handleCreateAndImport = async () => {
    setCreating(true); setCreateErr('')
    try {
      const project = await onCreateProject({
        name:     selected.name,
        cik:      selected.cik,
        ticker:   selected.ticker    || undefined,
        industry: selected.industry  || undefined,
      })
      setCreatedProject(project)
      setStep('importing')
    } catch {
      setCreateErr('Failed to create project. Please try again.')
    } finally {
      setCreating(false)
    }
  }

  const handleDone = () => {
    onOpen(createdProject)
    onClose()
  }

  // =========================================================================
  // Render
  // =========================================================================
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center px-4">
      {/* Backdrop — blocked during import so user can't accidentally dismiss */}
      <div
        className="absolute inset-0 bg-black/65 backdrop-blur-sm"
        onClick={step === 'importing' ? undefined : onClose}
      />

      <div className="relative bg-[#13151f] border border-[#2d3048] rounded-xl shadow-2xl w-full max-w-md">

        {/* ---------------------------------------------------------------- */}
        {/* Step 1 — Search                                                  */}
        {/* ---------------------------------------------------------------- */}
        {step === 'search' && (
          <div className="p-5">
            <div className="flex items-start justify-between mb-4">
              <div>
                <h2 className="text-sm font-semibold text-white">New project</h2>
                <p className="text-[11px] text-gray-500 mt-0.5">
                  Search SEC EDGAR to auto-import subsidiaries
                </p>
              </div>
              <button
                onClick={onClose}
                className="text-gray-600 hover:text-gray-300 text-lg leading-none ml-3 mt-0.5 flex-shrink-0"
              >
                ✕
              </button>
            </div>

            {/* Search input + dropdown */}
            <div ref={containerRef} className="relative mb-1">
              <div className="relative">
                <span className="absolute inset-y-0 left-3 flex items-center text-gray-500 pointer-events-none text-sm">
                  🏛
                </span>
                <input
                  ref={inputRef}
                  autoFocus
                  type="text"
                  value={query}
                  onChange={e => setQuery(e.target.value)}
                  onFocus={() => results.length > 0 && setShowDropdown(true)}
                  placeholder="Enter company name or ticker…"
                  className="
                    w-full bg-[#1a1d2e] border border-[#2d3048] rounded-lg
                    pl-9 pr-9 py-2.5 text-sm text-gray-200 placeholder-gray-600
                    focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500
                    transition-colors
                  "
                />
                <span className="absolute inset-y-0 right-3 flex items-center">
                  {searching
                    ? <Spinner />
                    : query.trim() && (
                      <button
                        onClick={() => { setQuery(''); setResults([]); setShowDropdown(false) }}
                        className="text-gray-500 hover:text-gray-300 text-xs transition-colors"
                        tabIndex={-1}
                      >
                        ✕
                      </button>
                    )
                  }
                </span>
              </div>

              {/* Results dropdown */}
              {showDropdown && results.length > 0 && (
                <div className="absolute z-10 w-full mt-1.5 bg-[#1a1d2e] border border-[#2d3048] rounded-lg shadow-2xl max-h-64 overflow-y-auto">
                  {results.map(r => (
                    <button
                      key={r.cik}
                      onClick={() => handleSelectResult(r)}
                      className="
                        w-full text-left px-3.5 py-2.5
                        hover:bg-[#21253a] transition-colors
                        border-b border-[#1e2130] last:border-0
                      "
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm text-white truncate font-medium">{r.name}</span>
                        {r.ticker && (
                          <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-indigo-900/50 text-indigo-300 flex-shrink-0 border border-indigo-800/40">
                            {r.ticker}
                          </span>
                        )}
                      </div>
                      {r.industry && (
                        <p className="text-[11px] text-gray-500 mt-0.5 truncate">{r.industry}</p>
                      )}
                      <p className="text-[10px] text-gray-600 mt-0.5 font-mono">CIK {r.cik}</p>
                    </button>
                  ))}
                </div>
              )}

              {/* No results hint */}
              {!searching && debouncedQuery.length >= 2 && results.length === 0 && !searchErr && (
                <p className="text-[11px] text-gray-600 mt-2 px-1">
                  No results — try a different name or ticker.
                </p>
              )}
            </div>

            {searchErr && (
              <p className="text-[11px] text-red-400 mt-1.5 px-1">{searchErr}</p>
            )}

            {/* Manual fallback */}
            <div className="mt-4 pt-3 border-t border-[#1e2130] flex items-center justify-between">
              <span className="text-[11px] text-gray-600">
                Don't need EDGAR data?
              </span>
              <button
                onClick={handleManual}
                disabled={!query.trim()}
                className="
                  text-[11px] text-indigo-400 hover:text-indigo-300
                  disabled:text-gray-600 disabled:cursor-not-allowed
                  transition-colors underline underline-offset-2
                "
              >
                Create "{query.trim() || '…'}" manually
              </button>
            </div>
          </div>
        )}

        {/* ---------------------------------------------------------------- */}
        {/* Step 2 — Confirm                                                 */}
        {/* ---------------------------------------------------------------- */}
        {step === 'confirm' && selected && (
          <div className="p-5">
            <div className="flex items-start justify-between mb-4">
              <div>
                <h2 className="text-sm font-semibold text-white">Confirm import</h2>
                <p className="text-[11px] text-gray-500 mt-0.5">
                  This will search SEC EDGAR for subsidiaries
                </p>
              </div>
              <button
                onClick={onClose}
                className="text-gray-600 hover:text-gray-300 text-lg leading-none ml-3 mt-0.5 flex-shrink-0"
              >
                ✕
              </button>
            </div>

            {/* Selected company card */}
            <div className="bg-[#1a1d2e] border border-[#2d3048] rounded-lg p-4 mb-4">
              <div className="flex items-start justify-between gap-2 mb-2">
                <span className="text-base font-semibold text-white leading-tight">{selected.name}</span>
                {selected.ticker && (
                  <span className="flex-shrink-0 text-[11px] font-mono px-2 py-0.5 rounded-md bg-indigo-900/50 text-indigo-300 border border-indigo-800/40">
                    {selected.ticker}
                  </span>
                )}
              </div>
              <div className="space-y-1">
                <InfoRow label="CIK"      value={selected.cik} mono />
                {selected.industry && (
                  <InfoRow label="Industry" value={selected.industry} />
                )}
              </div>
            </div>

            <p className="text-[11px] text-gray-500 leading-relaxed mb-4">
              AcquiGraph will fetch the latest 10-K filing, extract the{' '}
              <span className="text-gray-300">Exhibit 21</span> subsidiary list, and create a{' '}
              <span className="text-indigo-400">Company</span> node and one{' '}
              <span className="text-amber-400">Subsidiary</span> node per entry found.
              Risk scores are recalculated automatically.
            </p>

            {createErr && (
              <p className="text-[11px] text-red-400 mb-3">{createErr}</p>
            )}

            <div className="flex gap-2">
              <button
                onClick={() => setStep('search')}
                className="
                  flex-1 py-2 rounded-lg border border-[#2d3048]
                  bg-[#1a1d2e] hover:bg-[#21253a]
                  text-gray-300 text-xs transition-colors
                "
              >
                ← Back
              </button>
              <button
                onClick={handleCreateAndImport}
                disabled={creating}
                className="
                  flex-1 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500
                  text-white text-xs font-medium transition-colors disabled:opacity-60
                "
              >
                {creating ? 'Creating…' : 'Create & Import'}
              </button>
            </div>
          </div>
        )}

        {/* ---------------------------------------------------------------- */}
        {/* Step 3 — Import in progress                                      */}
        {/* ---------------------------------------------------------------- */}
        {step === 'importing' && createdProject && (
          <ImportProgress
            projectUid={createdProject.uid}
            cik={selected.cik}
            companyName={selected.name}
            onDone={handleDone}
            onClose={onClose}
          />
        )}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Shared sub-components
// ---------------------------------------------------------------------------

function Spinner() {
  return (
    <span className="w-4 h-4 rounded-full border-2 border-[#2d3048] border-t-indigo-400 animate-spin inline-block" />
  )
}

function InfoRow({ label, value, mono = false }) {
  return (
    <div className="flex items-center justify-between gap-2">
      <span className="text-[11px] text-gray-500 flex-shrink-0">{label}</span>
      <span className={`text-[11px] text-gray-300 truncate text-right ${mono ? 'font-mono' : ''}`}>
        {value}
      </span>
    </div>
  )
}
