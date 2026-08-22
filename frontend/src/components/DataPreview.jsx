const ROLE_LABELS = {
  numeric: 'числова',
  datetime: 'дата',
  categorical: 'категорія',
  text: 'текст',
  empty: 'порожня',
}

const ROLE_STYLES = {
  numeric: 'bg-emerald-100 text-emerald-700',
  datetime: 'bg-amber-100 text-amber-700',
  categorical: 'bg-sky-100 text-sky-700',
  text: 'bg-slate-200 text-slate-600',
  empty: 'bg-rose-100 text-rose-600',
}

export default function DataPreview({ result }) {
  const headers = result.columns.map((c) => c.name)
  const rows = result.preview.map((row, i) => (
    <tr key={i} className="border-t border-slate-100">
      {headers.map((h) => (
        <td key={h} className="whitespace-nowrap px-3 py-1.5 text-slate-700">
          {row[h] ?? <span className="text-slate-300">—</span>}
        </td>
      ))}
    </tr>
  ))

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2 text-sm">
        <Stat label="рядків" value={result.n_rows} />
        <Stat label="колонок" value={result.n_columns} />
        {result.duplicate_rows > 0 && (
          <Stat label="дублікатів" value={result.duplicate_rows} warn />
        )}
        {result.encoding && <Stat label="кодування" value={result.encoding} />}
      </div>

      {result.warnings.map((w) => (
        <p key={w} className="rounded-lg bg-amber-50 px-4 py-2 text-sm text-amber-800">
          {w}
        </p>
      ))}

      <div className="flex flex-wrap gap-1.5">
        {result.columns.map((c) => (
          <span
            key={c.name}
            className={`rounded-full px-2.5 py-0.5 text-xs ${
              ROLE_STYLES[c.role] || 'bg-slate-200 text-slate-600'
            }`}
            title={`${c.missing_pct}% пропусків, ${c.unique_count} унікальних`}
          >
            {c.name} · {ROLE_LABELS[c.role] || c.role}
            {c.missing_pct > 0 && ` · ${c.missing_pct}% пропусків`}
          </span>
        ))}
      </div>

      <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
              {headers.map((h) => (
                <th key={h} className="whitespace-nowrap px-3 py-2 font-medium">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>{rows}</tbody>
        </table>
      </div>
      {result.n_rows > result.preview.length && (
        <p className="text-xs text-slate-400">
          показано перші {result.preview.length} з {result.n_rows} рядків
        </p>
      )}
    </div>
  )
}

function Stat({ label, value, warn }) {
  return (
    <span
      className={`rounded-lg px-3 py-1.5 ${
        warn ? 'bg-amber-100 text-amber-800' : 'bg-white border border-slate-200 text-slate-600'
      }`}
    >
      <b className="font-semibold">{value}</b> {label}
    </span>
  )
}
