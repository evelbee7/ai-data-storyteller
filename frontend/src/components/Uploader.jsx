import { useRef, useState } from 'react'

export default function Uploader({ onUploaded }) {
  const inputRef = useRef(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [dragging, setDragging] = useState(false)

  async function upload(file) {
    if (!file) return
    setBusy(true)
    setError(null)
    try {
      const body = new FormData()
      body.append('file', file)
      const resp = await fetch('/api/upload', { method: 'POST', body })
      const data = await resp.json()
      if (!resp.ok) throw new Error(data.detail || 'Не вдалося прочитати файл')
      onUploaded(data)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section
      className={`rounded-2xl border-2 border-dashed bg-white p-10 text-center transition-colors ${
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
        upload(e.dataTransfer.files?.[0])
      }}
    >
      <input
        ref={inputRef}
        type="file"
        accept=".csv,.tsv,.xlsx"
        className="hidden"
        onChange={(e) => upload(e.target.files?.[0])}
      />
      <p className="text-lg font-medium">Перетягніть таблицю сюди</p>
      <p className="mt-1 text-sm text-slate-500">CSV або XLSX, до 50 МБ</p>
      <button
        className="mt-4 rounded-lg bg-indigo-600 px-5 py-2.5 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
        disabled={busy}
        onClick={() => inputRef.current?.click()}
      >
        {busy ? 'Читаємо файл…' : 'Обрати файл'}
      </button>
      {error && (
        <p className="mt-4 rounded-lg bg-rose-50 px-4 py-2 text-sm text-rose-700">{error}</p>
      )}
    </section>
  )
}
