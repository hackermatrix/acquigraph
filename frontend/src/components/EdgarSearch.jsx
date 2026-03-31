import { useState, useEffect, useRef, useCallback } from 'react'
import { edgarSearch, edgarImport } from '../utils/api'

// ---------------------------------------------------------------------------
// Debounce hook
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
 * EdgarSearch — sidebar EDGAR company search with import modal.
 *
 * @param {{ onImportSuccess: () => void }} props
 *   onImportSuccess is called after a successful import so the parent
 *   can refresh the graph (pass refreshGraph from useGraph).
 */
export default function EdgarSearch({ onImportSuccess }) {
  const [query,       setQuery]       = useState('')
  const [results,     setResults]     = useState([])
  const [searching,   setSearching]   = useState(false)
  const [searchErr,   setSearchErr]   = useState('')
  const [showDropdown, setShowDropdown] = useState(false)
  const [selected,    setSelected]    = useState(null)   // company to confirm
  const containerRef = useRef(null)

  const debouncedQuery = useDebounce(query.trim(), 300)

  // ---- Fetch search results when debounced query changes ----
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
        setSearchErr('EDGAR search failed. Is the backend running?')
        setShowDropdown(false)
      })
      .finally(() => { if (!cancelled) setSearching(false) })

    return () => { cancelled = true }
  }, [debouncedQuery])

  // ---- Close dropdown when clicking outside ----
  useEffect(() => {
    const handler = (e) => {
      if (containerRef.current && !containerRef.current.contains(e.target)) {
        setShowDropdown(false)
      }
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [])

  const handleSelect = (company) => {
    setSelected(company)
    setShowDropdown(false)
    setQuery('')
  }

  return (
    <div ref={containerRef} className="relative">
      {/* Search input */}
      <div className="relative">
        <span className="absolute inset-y-0 left-2.5 flex items-center text-indigo-400 pointer-events-none text-sm">
          🏛
        </span>
        <input
          type="text"
          value={query}
          onChange={e => setQuery(e.target.value)}
          onFocus={() => results.length > 0 && setShowDropdown(true)}
          placeholder="Search SEC EDGAR…"
          className="
            w-full bg-[#1a1d2e] border border-[#2d3048] rounded
            pl-8 pr-8 py-1.5 text-sm text-gray-200 placeholder-gray-600
            focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500
            transition-colors
          "
        />
        {/* Spinner / clear */}
        <span className="absolute inset-y-0 right-2 flex items-center">
          {searching
            ? <Spinner />
            : query && (
              <button
                onClick={() => { setQuery(''); setResults([]); setShowDropdown(false) }}
                className="text-gray-500 hover:text-gray-300 text-xs"
              >✕</button>
            )
          }
        </span>
      </div>

      {/* Error */}
      {searchErr && (
        <p className="text-[10px] text-red-400 mt-1 px-1">{searchErr}</p>
      )}

      {/* Dropdown results */}
      {showDropdown && (
        <div className="absolute z-30 w-full mt-1 bg-[#13151f] border border-[#2d3048] rounded-md shadow-2xl max-h-64 overflow-y-auto">
          {results.map(r => (
            <button
              key={r.cik}
              onClick={() => handleSelect(r)}
              className="w-full text-left px-3 py-2 hover:bg-[#1a1d2e] transition-colors border-b border-[#1e2130] last:border-0"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm text-gray-200 truncate font-medium">{r.company_name}</span>
                {r.ticker && (
                  <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-indigo-900/50 text-indigo-300 flex-shrink-0">
                    {r.ticker}
                  </span>
                )}
              </div>
              {r.sic_description && (
                <div className="text-[10px] text-gray-500 mt-0.5 truncate">{r.sic_description}</div>
              )}
              <div className="text-[9px] text-gray-600 mt-0.5 font-mono">CIK {r.cik}</div>
            </button>
          ))}
        </div>
      )}

      {/* Confirmation / import modal */}
      {selected && (
        <ImportModal
          company={selected}
          onClose={() => setSelected(null)}
          onSuccess={(result) => {
            setSelected(null)
            onImportSuccess(result)
          }}
        />
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Import modal
// ---------------------------------------------------------------------------

/**
 * @param {{
 *   company: object,
 *   onClose: () => void,
 *   onSuccess: (result: object) => void,
 * }} props
 */
function ImportModal({ company, onClose, onSuccess }) {
  const [phase,   setPhase]   = useState('confirm')  // confirm | loading | success | error
  const [result,  setResult]  = useState(null)
  const [errMsg,  setErrMsg]  = useState('')

  const handleImport = async () => {
    setPhase('loading')
    try {
      const data = await edgarImport(company.cik)
      setResult(data)
      setPhase('success')
    } catch (e) {
      setErrMsg(
        e?.response?.data?.detail
          ?? 'Import failed. The EDGAR API may be unavailable or the filing has no Exhibit 21.'
      )
      setPhase('error')
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-black/60 backdrop-blur-sm"
        onClick={phase === 'loading' ? undefined : onClose}
      />

      <div className="relative bg-[#13151f] border border-[#2d3048] rounded-lg p-5 w-full max-w-sm shadow-2xl">

        {/* ---- Confirm ---- */}
        {phase === 'confirm' && (
          <>
            <div className="flex items-start justify-between mb-4">
              <div>
                <h2 className="text-sm font-semibold text-white">Import from SEC EDGAR</h2>
                <p className="text-[10px] text-gray-500 mt-0.5">
                  Fetches subsidiaries from the latest 10-K Exhibit 21
                </p>
              </div>
              <button onClick={onClose} className="text-gray-500 hover:text-gray-300 text-lg leading-none ml-2">✕</button>
            </div>

            {/* Company card */}
            <div className="bg-[#1a1d2e] rounded-lg p-3 border border-[#2d3048] mb-4 space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm font-semibold text-white truncate">{company.company_name}</span>
                {company.ticker && (
                  <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-indigo-900/50 text-indigo-300 flex-shrink-0">
                    {company.ticker}
                  </span>
                )}
              </div>
              <InfoRow label="CIK"      value={company.cik} mono />
              {company.sic_description && (
                <InfoRow label="Industry" value={company.sic_description} />
              )}
            </div>

            <p className="text-[10px] text-gray-500 mb-4 leading-relaxed">
              AcquiGraph will create a <span className="text-indigo-400">Company</span> node and
              one <span className="text-amber-400">Subsidiary</span> node per entry found in
              Exhibit 21. Risk scores are recalculated automatically.
            </p>

            <div className="flex gap-2">
              <button onClick={onClose}
                className="flex-1 bg-[#1a1d2e] hover:bg-[#21253a] text-gray-300 text-xs py-1.5 px-4 rounded border border-[#2d3048] transition-colors">
                Cancel
              </button>
              <button onClick={handleImport}
                className="flex-1 bg-indigo-600 hover:bg-indigo-500 text-white text-xs py-1.5 px-4 rounded transition-colors font-medium">
                Import Subsidiaries
              </button>
            </div>
          </>
        )}

        {/* ---- Loading ---- */}
        {phase === 'loading' && (
          <div className="flex flex-col items-center py-8 gap-4">
            <div className="relative">
              <div className="w-12 h-12 rounded-full border-2 border-[#2d3048]" />
              <div className="absolute inset-0 w-12 h-12 rounded-full border-2 border-indigo-500 border-t-transparent animate-spin" />
            </div>
            <div className="text-center">
              <p className="text-sm text-gray-300 font-medium">Importing from EDGAR…</p>
              <p className="text-[10px] text-gray-500 mt-1">Fetching 10-K → finding Exhibit 21 → creating nodes</p>
            </div>
          </div>
        )}

        {/* ---- Success ---- */}
        {phase === 'success' && result && (
          <>
            <div className="flex items-center gap-3 mb-4">
              <div className="w-9 h-9 rounded-full bg-green-900/40 border border-green-700 flex items-center justify-center text-lg flex-shrink-0">
                ✓
              </div>
              <div>
                <p className="text-sm font-semibold text-white">Import complete</p>
                <p className="text-[10px] text-gray-400 mt-0.5">
                  Found <span className="text-green-400 font-semibold">{result.subsidiaries_created}</span> subsidiaries
                  for <span className="text-white">{result.company_name}</span>
                </p>
              </div>
            </div>

            {/* Warnings */}
            {result.warnings?.length > 0 && (
              <div className="bg-amber-950/30 border border-amber-800/40 rounded p-2 mb-3 max-h-24 overflow-y-auto">
                <p className="text-[10px] text-amber-400 font-medium mb-1">Warnings</p>
                {result.warnings.map((w, i) => (
                  <p key={i} className="text-[10px] text-amber-300/70 leading-relaxed">{w}</p>
                ))}
              </div>
            )}

            {/* Sample subsidiaries */}
            {result.subsidiaries?.length > 0 && (
              <div className="bg-[#1a1d2e] rounded border border-[#2d3048] divide-y divide-[#1e2130] max-h-36 overflow-y-auto mb-4">
                {result.subsidiaries.slice(0, 8).map(s => (
                  <div key={s.node_uid} className="flex items-center justify-between px-2.5 py-1.5 gap-2">
                    <span className="text-xs text-gray-300 truncate">🏗️ {s.name}</span>
                    {s.jurisdiction && (
                      <span className="text-[9px] text-gray-500 flex-shrink-0">{s.jurisdiction}</span>
                    )}
                  </div>
                ))}
                {result.subsidiaries.length > 8 && (
                  <div className="px-2.5 py-1.5 text-[10px] text-gray-500 text-center">
                    +{result.subsidiaries.length - 8} more
                  </div>
                )}
              </div>
            )}

            <button
              onClick={() => onSuccess(result)}
              className="w-full bg-indigo-600 hover:bg-indigo-500 text-white text-xs py-1.5 rounded transition-colors font-medium"
            >
              View Graph
            </button>
          </>
        )}

        {/* ---- Error ---- */}
        {phase === 'error' && (
          <>
            <div className="flex items-center gap-3 mb-4">
              <div className="w-9 h-9 rounded-full bg-red-900/40 border border-red-700 flex items-center justify-center text-lg flex-shrink-0">
                ✕
              </div>
              <div>
                <p className="text-sm font-semibold text-white">Import failed</p>
                <p className="text-[10px] text-gray-400 mt-0.5">{errMsg}</p>
              </div>
            </div>

            <div className="bg-[#1a1d2e] border border-[#2d3048] rounded p-3 mb-4">
              <p className="text-[10px] text-gray-400 leading-relaxed">
                You can still add <span className="text-amber-400">{company.company_name}</span> manually
                using the <span className="text-indigo-400">Add Node</span> button in the sidebar.
              </p>
            </div>

            <div className="flex gap-2">
              <button onClick={onClose}
                className="flex-1 bg-[#1a1d2e] hover:bg-[#21253a] text-gray-300 text-xs py-1.5 px-4 rounded border border-[#2d3048] transition-colors">
                Close
              </button>
              <button onClick={handleImport}
                className="flex-1 bg-[#1a1d2e] hover:bg-[#21253a] text-amber-400 text-xs py-1.5 px-4 rounded border border-amber-800/50 hover:border-amber-600 transition-colors">
                Retry
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Tiny shared sub-components
// ---------------------------------------------------------------------------

function Spinner() {
  return (
    <span className="w-3.5 h-3.5 rounded-full border-2 border-[#2d3048] border-t-indigo-400 animate-spin inline-block" />
  )
}

function InfoRow({ label, value, mono = false }) {
  return (
    <div className="flex items-center justify-between gap-2">
      <span className="text-[10px] text-gray-500 flex-shrink-0">{label}</span>
      <span className={`text-[10px] text-gray-300 truncate text-right ${mono ? 'font-mono' : ''}`}>{value}</span>
    </div>
  )
}
