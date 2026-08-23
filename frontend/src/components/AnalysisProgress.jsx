const STAGES = [
  { key: 'parse', label: 'Читаємо файл' },
  { key: 'facts', label: 'Рахуємо метрики' },
  { key: 'charts', label: 'Будуємо графіки' },
  { key: 'llm', label: 'Пишемо історію (LLM)' },
]

export default function AnalysisProgress({ task, onCancel }) {
  const currentIdx = STAGES.findIndex((s) => s.key === task?.stage)

  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-10">
      <div className="mx-auto max-w-xl">
        <div className="flex items-center gap-3">
          <span className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-indigo-600 border-t-transparent" />
          <h2 className="text-lg font-semibold">Аналізуємо «{task?.filename || 'файл'}»</h2>
        </div>
        <p className="mt-1 text-sm text-slate-500">
          {task?.message || 'Стартуємо…'}
          {task?.elapsed_s != null && ` · ${Math.round(task.elapsed_s)} с`}
        </p>

        <ol className="mt-6 space-y-3">
          {STAGES.map((stage, i) => {
            const done = currentIdx > i
            const active = currentIdx === i
            return (
              <li key={stage.key} className="flex items-center gap-3 text-sm">
                <span
                  className={`flex h-6 w-6 items-center justify-center rounded-full text-xs font-medium ${
                    done
                      ? 'bg-emerald-100 text-emerald-700'
                      : active
                        ? 'bg-indigo-100 text-indigo-700'
                        : 'bg-slate-100 text-slate-400'
                  }`}
                >
                  {done ? '✓' : i + 1}
                </span>
                <span className={done ? 'text-slate-500' : active ? 'font-medium' : 'text-slate-400'}>
                  {stage.label}
                </span>
              </li>
            )
          })}
        </ol>

        <div className="mt-6 h-1.5 overflow-hidden rounded-full bg-slate-100">
          <div
            className="h-full rounded-full bg-indigo-600 transition-all duration-500"
            style={{ width: `${((currentIdx + 1) / STAGES.length) * 100}%` }}
          />
        </div>

        <button className="mt-6 text-sm text-slate-400 hover:text-slate-600" onClick={onCancel}>
          скасувати перегляд
        </button>
      </div>
    </section>
  )
}
