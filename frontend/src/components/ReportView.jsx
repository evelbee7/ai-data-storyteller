import DataPreview from './DataPreview.jsx'

const KIND_ICONS = { line: '📈', bar: '📊', scatter: '🔵', histogram: '📶' }

export default function ReportView({ report, Plot, onReset }) {
  const { facts, narrative, charts, preview, llm_meta: meta } = report
  const schema = facts.schema

  return (
    <div className="space-y-6">
      {/* Заголовок звіту */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">Звіт: {report.filename}</h2>
          <p className="text-xs text-slate-400">
            {report.elapsed_s != null && ` ${Math.round(report.elapsed_s)} с · `}
            {meta?.provider === 'llm' ? 'AI-наратив (Qwen)' : 'шаблонний звіт (LLM недоступний)'}
            {meta?.attempts?.length > 0 && ` · спроб LLM: ${meta.attempts.length + 1}`}
          </p>
        </div>
        <button
          className="rounded-lg border border-slate-200 bg-white px-4 py-2 text-sm text-slate-600 hover:bg-slate-50"
          onClick={onReset}
        >
          ← новий аналіз
        </button>
      </div>

      {/* KPI */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Kpi label="рядків" value={schema.n_rows} />
        <Kpi label="колонок" value={schema.n_columns} />
        <Kpi label="дублікатів" value={schema.duplicate_rows} warn={schema.duplicate_rows > 0} />
        <Kpi
          label="аномалій"
          value={facts.outliers.length}
          warn={facts.outliers.length > 0}
        />
      </div>

      {preview.warnings?.map((w) => (
        <p key={w} className="rounded-lg bg-amber-50 px-4 py-2 text-sm text-amber-800">
          {w}
        </p>
      ))}

      {/* Executive summary */}
      <section className="rounded-2xl border border-indigo-100 bg-indigo-50/60 p-6">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-indigo-500">
          Головне
        </h3>
        <p className="mt-2 text-lg leading-relaxed">{narrative.executive_summary}</p>
      </section>

      {/* Графіки */}
      {charts.length > 0 && (
        <section className="grid gap-4 md:grid-cols-2">
          {charts.map((chart) => (
            <div
              key={chart.id}
              className="rounded-2xl border border-slate-200 bg-white p-4"
            >
              <h3 className="mb-1 text-sm font-medium text-slate-600">
                {KIND_ICONS[chart.kind] || '📊'} {chart.title}
              </h3>
              {narrative.chart_captions?.[chart.id] && (
                <p className="mb-2 text-xs italic text-slate-400">
                  {narrative.chart_captions[chart.id]}
                </p>
              )}
              <Plot
                data={chart.plotly.data}
                layout={chart.plotly.layout}
                config={{ displayModeBar: false, responsive: true }}
                style={{ width: '100%', height: 320 }}
                useResizeHandler
              />
            </div>
          ))}
        </section>
      )}

      {/* Секції наративу */}
      <div className="grid gap-4 md:grid-cols-2">
        {narrative.sections.map((section, i) => (
          <section key={i} className="rounded-2xl border border-slate-200 bg-white p-5">
            <h3 className="font-semibold">{section.title}</h3>
            <p className="mt-2 leading-relaxed text-slate-700">{section.text}</p>
          </section>
        ))}
      </div>

      {/* Рекомендації */}
      {narrative.recommendations.length > 0 && (
        <section className="rounded-2xl border border-emerald-200 bg-emerald-50/60 p-6">
          <h3 className="font-semibold text-emerald-800">Що робити далі</h3>
          <ol className="mt-3 space-y-2">
            {narrative.recommendations.map((rec, i) => (
              <li key={i} className="flex gap-2 text-sm leading-relaxed text-emerald-900">
                <span className="font-semibold">{i + 1}.</span>
                {rec}
              </li>
            ))}
          </ol>
        </section>
      )}

      {/* Вихідні дані */}
      <DataPreview
        columns={preview.columns}
        rows={preview.rows}
        nRows={preview.n_rows}
        duplicateRows={preview.duplicate_rows}
        encoding={preview.encoding}
      />
    </div>
  )
}

function Kpi({ label, value, warn }) {
  return (
    <div
      className={`rounded-2xl border p-4 ${
        warn ? 'border-amber-200 bg-amber-50' : 'border-slate-200 bg-white'
      }`}
    >
      <div className="text-2xl font-semibold">{value}</div>
      <div className="text-xs text-slate-500">{label}</div>
    </div>
  )
}
