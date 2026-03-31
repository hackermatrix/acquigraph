/**
 * @param {{
 *   value: string,
 *   onChange: (v: string) => void,
 * }} props
 */
export default function SearchBar({ value, onChange }) {
  return (
    <div className="relative">
      <span className="absolute inset-y-0 left-2.5 flex items-center text-gray-500 pointer-events-none text-sm">
        🔍
      </span>
      <input
        type="text"
        value={value}
        onChange={e => onChange(e.target.value)}
        placeholder="Search nodes…"
        className="
          w-full bg-[#1a1d2e] border border-[#2d3048] rounded
          pl-8 pr-8 py-1.5 text-sm text-gray-200 placeholder-gray-600
          focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500
          transition-colors
        "
      />
      {value && (
        <button
          onClick={() => onChange('')}
          className="absolute inset-y-0 right-2 flex items-center text-gray-500 hover:text-gray-300 text-xs"
        >
          ✕
        </button>
      )}
    </div>
  )
}
