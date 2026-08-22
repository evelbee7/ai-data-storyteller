import { useState } from 'react'
import Uploader from './components/Uploader.jsx'
import DataPreview from './components/DataPreview.jsx'

export default function App() {
  const [result, setResult] = useState(null)

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-6 py-4">
          <h1 className="text-xl font-semibold">
            AI Data Storyteller
            <span className="ml-2 rounded bg-indigo-100 px-2 py-0.5 text-xs font-medium text-indigo-700">
              MVP
            </span>
          </h1>
          <a
            href="/api/health"
            className="text-sm text-slate-500 hover:text-slate-800"
            onClick={(e) => e.preventDefault()}
          >
            етапи 1–2: парсинг і preview
          </a>
        </div>
      </header>

      <main className="mx-auto max-w-5xl space-y-6 px-6 py-8">
        {!result && <Uploader onUploaded={setResult} />}
        {result && (
          <>
            <DataPreview result={result} />
            <button
              className="text-sm text-indigo-600 hover:underline"
              onClick={() => setResult(null)}
            >
              ← завантажити інший файл
            </button>
          </>
        )}
      </main>
    </div>
  )
}
