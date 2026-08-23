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

export default function DataPreview({ columns, rows, nRows, duplicateRows, encoding }) {
  if (!columns?.length) return null
  const headers = columns.map((c) => c.name)

  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <h3 className="font-semibold">Вихідні дані</h3>
        <Badge>{nRows ?? rows.length} рядків</Badge>
        {duplicateRows > 0 && (
          <Badge warn>
            {duplicateRows} {duplicateRows === 1 ? 'дублікат' : 'дублікати'}
          </Badge>
        )}
        {encoding && <Badge>{encoding}</Badge>}
      </div>

      <div className="flex flex-wrap gap-1.5">
        {columns.map((c) => (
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
          <tbody>
            {rows.map((row, i) => (
              <tr key={i} className="border-t border-slate-100">
                {headers.map((h) => (
                  <td key={h} className="whitespace-nowrap px-3 py-1.5 text-slate-700">
                    {row[h] ?? <span className="text-slate-300">—</span>}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {nRows > rows.length && (
        <p className="text-xs text-slate-400">
          показано перші {rows.length} з {nRows} рядків
        </p>
      )}
    </section>
  )
}

function Badge({ children, warn }) {
  return (
    <span
      className={`rounded-lg px-2.5 py-1 text-xs ${
        warn ? 'bg-amber-100 text-amber-800' : 'border border-slate-200 bg-white text-slate-500'
      }`}
    >
      {children}
    </span>
  )
}
