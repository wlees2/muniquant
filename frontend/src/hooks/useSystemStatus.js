import { useState, useEffect } from 'react'

const HEALTH_URL = 'https://app.muni-quant.com/health'
const GH_RUNS_URL = 'https://api.github.com/repos/wlees2/muniquant/actions/workflows/daily_push.yml/runs?per_page=1'

export function useSystemStatus() {
  const [statuses, setStatuses] = useState({
    cefconnect: 'unknown',
    'github-actions': 'loading',
    railway: 'loading',
    fastapi: 'loading',
    database: 'loading',
    auth: 'loading',
    zscore: 'loading',
    dashboard: 'ok',
    cloudflare: 'ok',
  })

  useEffect(() => {
    fetch(HEALTH_URL)
      .then(r => {
        const s = r.ok ? 'ok' : 'error'
        setStatuses(prev => ({ ...prev, railway: s, fastapi: s, database: s, auth: s, zscore: s }))
      })
      .catch(() => {
        setStatuses(prev => ({ ...prev, railway: 'error', fastapi: 'error', database: 'error', auth: 'error', zscore: 'error' }))
      })

    fetch(GH_RUNS_URL, { headers: { Accept: 'application/vnd.github+json' } })
      .then(r => r.json())
      .then(data => {
        const run = data.workflow_runs?.[0]
        const s = !run ? 'unknown' : run.conclusion === 'success' ? 'ok' : run.status === 'in_progress' ? 'loading' : 'error'
        setStatuses(prev => ({ ...prev, 'github-actions': s }))
      })
      .catch(() => setStatuses(prev => ({ ...prev, 'github-actions': 'unknown' })))
  }, [])

  return statuses
}
