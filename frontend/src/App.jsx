import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import Uploader from './components/Uploader.jsx'
import AnalysisProgress from './components/AnalysisProgress.jsx'
import ReportView from './components/ReportView.jsx'

const Plot = lazy(() => import('react-plotly.js'))

export default function App() {
  const [phase, setPhase] = useState('idle') // idle | analyzing | report | error
  const [task, setTask] = useState(null)
  const [report, setReport] = useState(null)
  const [error, setError] = useState(null)
  const timerRef = useRef(null)

  useEffect(() => () => clearTimeout(timerRef.current), [])

  const poll = useCallback((taskId, attempt = 0) => {
    timerRef.current = setTimeout(async () => {
      try {
        const resp = await fetch(`/api/status/${taskId}`)
        const data = await resp.json()
        if (!resp.ok) throw new Error(data.detail || 'Статус недоступний')
        setTask(data)
        if (data.status === 'done') {
          const reportResp = await fetch(`/api/report/${taskId}`)
          const reportData = await reportResp.json()
          if (!reportResp.ok) throw new Error(reportData.detail || 'Звіт недоступний')
          setReport(reportData)
          setPhase('report')
        } else if (data.status === 'error') {
          setError(data.message || 'Аналіз завершився помилкою')
          setPhase('error')
        } else {
          poll(taskId, attempt + 1)
        }
      } catch (err) {
        if (attempt > 100) {
          setError(err.message)
          setPhase('error')
        } else {
          poll(taskId, attempt + 1)
        }
      }
    }, 2000)
  }, [])

  // deep-link /?task=<id> — шерінг або повернення до звіту
  useEffect(() => {
    const taskParam = new URLSearchParams(window.location.search).get('task')
    if (!taskParam) return
    setPhase('analyzing')
    setTask({ status: 'queued', filename: 'звіт', message: 'Відновлюємо звіт…' })
    poll(taskParam)
  }, [poll])

  const startAnalysis = useCallback(
    async (file) => {
      if (!file) return
      setPhase('analyzing')
      setTask({ status: 'queued', filename: file.name, message: 'Стартуємо…', elapsed_s: 0 })
      setError(null)
      try {
        const body = new FormData()
        body.append('file', file)
        const resp = await fetch('/api/analyze', { method: 'POST', body })
        const data = await resp.json()
        if (!resp.ok) throw new Error(data.detail || 'Не вдалося почати аналіз')
        setTask((t) => ({ ...t, task_id: data.task_id }))
        poll(data.task_id)
      } catch (err) {
        setError(err.message)
        setPhase('error')
      }
    },
    [poll],
  )

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <h1 className="text-xl font-semibold">
            AI Data Storyteller
            <span className="ml-2 rounded bg-indigo-100 px-2 py-0.5 text-xs font-medium text-indigo-700">
              таблиця → історія з інсайтами
            </span>
          </h1>
          <span className="text-xs text-slate-400">усі цифри рахує код, LLM лише пише</span>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-6 px-6 py-8">
        {phase === 'idle' && <Uploader onFile={startAnalysis} />}

        {phase === 'analyzing' && (
          <AnalysisProgress task={task} onCancel={() => { setPhase('idle'); setTask(null) }} />
        )}

        {phase === 'error' && (
          <div className="rounded-2xl border border-rose-200 bg-rose-50 p-8 text-center">
            <p className="text-lg font-medium text-rose-800">Не вийшло</p>
            <p className="mt-2 text-sm text-rose-700">{error}</p>
            <button
              className="mt-4 rounded-lg bg-rose-600 px-5 py-2 text-sm font-medium text-white hover:bg-rose-700"
              onClick={() => setPhase('idle')}
            >
              Спробувати ще раз
            </button>
          </div>
        )}

        {phase === 'report' && (
          <Suspense fallback={<p className="text-sm text-slate-400">графіки завантажуються…</p>}>
            <ReportView report={report} Plot={Plot} onReset={() => setPhase('idle')} />
          </Suspense>
        )}
      </main>

      <footer className="border-t border-slate-200 bg-white py-4 text-center text-xs text-slate-400">
        FastAPI · pandas · Ollama + Qwen · plotly — детерміновані факти, перевірений наратив
      </footer>
    </div>
  )
}
