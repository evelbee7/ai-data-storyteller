import { useRef, useState } from 'react'

export default function Uploader({ onFile }) {
  const inputRef = useRef(null)
  const [busy, setBusy] = useState(false)
  const [dragging, setDragging] = useState(false)

  function handle(file) {
    if (!file) return
    setBusy(true)
    Promise.resolve(onFile(file)).finally(() => setBusy(false))
  }

  return (
    <section
      className={`rounded-2xl border-2 border-dashed bg-white p-12 text-center transition-colors ${
        dragging ? 'border-indigo-400 bg-indigo-50' : 'border-slate-300'
      }`}
      onDragOver={(e) => {
        e.preventDefault()
        setDragging(true)
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault()
        setDragging(false)
        handle(e.dataTransfer.files?.[0])
      }}
    >
      <input
        ref={inputRef}
        type="file"
        accept=".csv,.tsv,.xlsx"
        className="hidden"
        onChange={(e) => handle(e.target.files?.[0])}
      />
      <p className="text-lg font-medium">Перетягніть таблицю сюди</p>
      <p className="mt-1 text-sm text-slate-500">
        CSV або XLSX, до 50 МБ — далі все зробимо самі: метрики, графіки й історія даних
      </p>
      <button
        className="mt-5 rounded-lg bg-indigo-600 px-6 py-2.5 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
        disabled={busy}
        onClick={() => inputRef.current?.click()}
      >
        {busy ? 'Починаємо…' : 'Обрати файл'}
      </button>
      <p className="mt-4 text-xs text-slate-400">
        з локальним LLM на CPU аналіз може тривати кілька хвилин — це нормально
      </p>
    </section>
  )
}
