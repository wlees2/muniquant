import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import TabInfo from '../components/TabInfo.jsx'
import { Line } from 'react-chartjs-2'
import {
  Chart as ChartJS,
  CategoryScale, LinearScale, PointElement, LineElement, Filler, Tooltip, Legend,
} from 'chart.js'
import { useAuth } from '../contexts/AuthContext.jsx'
import Badge from '../components/Badge.jsx'
import { ZSCORE_THRESHOLD } from '../constants.js'
import { usePageContext } from '../contexts/ChatContext.jsx'

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, Filler, Tooltip, Legend)

// ── Helpers ──────────────────────────────────────────────────────────────────

function zColor(z) {
  if (z == null) return '#8b949e'
  if (z <= -2 || z >= 2) return '#f85149'
  if (z <= -1 || z >= 1) return '#f0883e'
  return '#3fb950'
}

function zPct(z) {
  const c = Math.max(-3, Math.min(3, z ?? 0))
  return ((c + 3) / 6 * 100).toFixed(1) + '%'
}

function fmtDisc(d) {
  if (d == null) return '—'
  return (d >= 0 ? '+' : '') + d.toFixed(2) + '%'
}

function fmtDate(iso) {
  if (!iso) return '—'
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number)
  return new Date(y, m - 1, d).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })
}

function fmtDT(iso) {
  if (!iso) return '—'
  return new Date(iso).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

function discColorClass(d) {
  if (d == null) return '#8b949e'
  if (d > 0) return '#f85149'
  if (d < -9) return '#f0883e'
  return '#3fb950'
}

function buildChartData(labels, discounts, stats) {
  const datasets = []
  const mean = stats?.mean_52w
  const std = stats?.std_52w

  if (mean != null && std != null) {
    datasets.push({
      label: 'Upper (μ+2σ)',
      data: labels.map(() => +(mean + 2 * std).toFixed(3)),
      borderColor: 'rgba(88,166,255,0.2)',
      borderWidth: 1,
      borderDash: [4, 4],
      pointRadius: 0,
      fill: '+1',
      backgroundColor: 'rgba(56,139,253,0.07)',
      tension: 0,
      order: 2,
    })
    datasets.push({
      label: 'Lower (μ-2σ)',
      data: labels.map(() => +(mean - 2 * std).toFixed(3)),
      borderColor: 'rgba(88,166,255,0.2)',
      borderWidth: 1,
      borderDash: [4, 4],
      pointRadius: 0,
      fill: false,
      tension: 0,
      order: 2,
    })
    datasets.push({
      label: 'Mean',
      data: labels.map(() => +mean.toFixed(3)),
      borderColor: 'rgba(139,148,158,0.35)',
      borderWidth: 1,
      borderDash: [2, 5],
      pointRadius: 0,
      fill: false,
      tension: 0,
      order: 2,
    })
  }

  datasets.push({
    label: 'Discount %',
    data: discounts,
    borderColor: '#58a6ff',
    borderWidth: 2,
    pointRadius: 0,
    pointHoverRadius: 5,
    fill: false,
    tension: 0.15,
    order: 1,
  })

  return { labels, datasets }
}

const chartOptions = {
  responsive: true,
  maintainAspectRatio: false,
  interaction: { mode: 'index', intersect: false },
  plugins: {
    legend: { display: false },
    tooltip: {
      backgroundColor: '#1c2333',
      borderColor: '#30363d',
      borderWidth: 1,
      titleColor: '#8b949e',
      bodyColor: '#e6edf3',
      padding: 10,
      filter: item => item.dataset.label === 'Discount %',
      callbacks: {
        title: items => fmtDate(items[0].label),
        label: item => ` ${fmtDisc(item.parsed.y)}`,
      },
    },
  },
  scales: {
    x: {
      grid: { color: 'rgba(33,38,45,0.8)' },
      ticks: {
        color: '#8b949e',
        maxTicksLimit: 9,
        maxRotation: 0,
        callback: function(val) {
          const label = this.getLabelForValue(val)
          const d = new Date(label)
          return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
        },
      },
    },
    y: {
      grid: { color: 'rgba(33,38,45,0.8)' },
      ticks: {
        color: '#8b949e',
        callback: v => v.toFixed(1) + '%',
      },
    },
  },
}

// ── Component ─────────────────────────────────────────────────────────────────

export default function Dashboard() {
  const [overview, setOverview] = useState([])
  const [activeTicker, setActiveTicker] = useState(null)
  const [activeStats, setActiveStats] = useState(null)
  const [chartData, setChartData] = useState(null)
  const [chartLabel, setChartLabel] = useState('Discount History')
  const [chartStatStr, setChartStatStr] = useState('')
  const [alerts, setAlerts] = useState([])
  const [lastUpdated, setLastUpdated] = useState(null)
  const [runState, setRunState] = useState('idle')

  // Tell the AI drawer where we are, so "why is this one rich?" resolves
  usePageContext('dashboard', activeTicker)
  const [runError, setRunError] = useState(null)
  const [ackError, setAckError] = useState(false)
  const navigate = useNavigate()
  const { isAdmin } = useAuth()

  function apiFetch(url, opts = {}) {
    return fetch(url, opts).then(res => {
      if (res.status === 401) { navigate('/login'); return null }
      return res
    })
  }

  async function fetchSnapshots(ticker, stats) {
    const res = await apiFetch(`/api/v1/signals/snapshots?ticker=${ticker}&limit=365`)
    if (!res) return
    const snaps = await res.json()
    snaps.reverse()
    const labels = snaps.map(s => s.snapshot_date)
    const discounts = snaps.map(s => s.discount_pct)
    setChartData(buildChartData(labels, discounts, stats))
    setActiveStats(stats)
    if (stats) {
      setChartStatStr(
        `52w mean ${fmtDisc(stats.mean_52w)}  ±2σ [${fmtDisc(stats.mean_52w - 2 * stats.std_52w)}, ${fmtDisc(stats.mean_52w + 2 * stats.std_52w)}]`
      )
    } else {
      setChartStatStr('')
    }
  }

  async function selectFund(ticker, ov = overview) {
    setActiveTicker(ticker)
    const fund = ov.find(f => f.ticker === ticker)
    setChartLabel(`${fund?.name ?? ticker} (${ticker}) — Discount History`)
    await fetchSnapshots(ticker, fund?.stats)
  }

  async function loadAlerts() {
    // Every open alert first, then recent acknowledged ones for context
    const [openRes, recentRes] = await Promise.all([
      apiFetch('/api/v1/signals/alerts?unacknowledged_only=true&limit=200'),
      apiFetch('/api/v1/signals/alerts?limit=20'),
    ])
    if (!openRes?.ok || !recentRes?.ok) return
    const open = await openRes.json()
    const recent = await recentRes.json()
    setAlerts([...open, ...recent.filter(a => a.acknowledged)])
  }

  async function ackAlerts(ids) {
    setAckError(false)
    const res = await apiFetch('/api/v1/signals/alerts/acknowledge', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ids }),
    }).catch(() => null)
    if (!res?.ok) { setAckError(true); return }
    await loadAlerts()
    // The fund cards show open-alert counts and a red border
    const ov = await apiFetch('/api/v1/signals/overview')
    if (ov?.ok) setOverview(await ov.json())
  }

  function ackAll() {
    const ids = alerts.filter(a => !a.acknowledged).map(a => a.id)
    if (window.confirm(`Mark ${ids.length} open alert${ids.length === 1 ? '' : 's'} as reviewed? This can't be undone.`)) ackAlerts(ids)
  }

  async function refreshOverview() {
    const res = await apiFetch('/api/v1/signals/overview')
    if (!res) return
    const ov = await res.json()
    setOverview(ov)
    const latest = ov.find(f => f.latest_date)
    if (latest?.latest_date) setLastUpdated('Last snapshot: ' + fmtDate(latest.latest_date))
    if (activeTicker) await selectFund(activeTicker, ov)
    await loadAlerts()
  }

  async function triggerRun() {
    setRunState('running')
    setRunError(null)
    try {
      const res = await apiFetch('/api/v1/signals/run', { method: 'POST' })
      if (!res) { setRunState('error'); return }
      if (!res.ok) {
        const body = await res.json().catch(() => null)
        setRunError(body?.detail || `HTTP ${res.status}`)
        setRunState('error')
      } else {
        // Dispatch queued a GitHub Actions run; data lands in ~2 min
        setRunState('queued')
        setTimeout(refreshOverview, 150000)
      }
    } catch {
      setRunState('error')
    }
    setTimeout(() => setRunState('idle'), 4000)
  }

  useEffect(() => {
    async function init() {
      const res = await apiFetch('/api/v1/signals/overview')
      if (!res) return
      const ov = await res.json()
      setOverview(ov)
      const latest = ov.find(f => f.latest_date)
      if (latest?.latest_date) setLastUpdated('Last snapshot: ' + fmtDate(latest.latest_date))
      if (ov.length) await selectFund(ov[0].ticker, ov)
      await loadAlerts()
    }
    init()
  }, [])

  const unacked = alerts.filter(a => !a.acknowledged).length

  const runLabel = runState === 'running' ? 'Queuing…'
    : runState === 'queued' ? '✓ Refresh queued (~2 min)'
    : runState === 'error' ? (runError || 'Error')
    : 'Refresh Data'

  return (
    <main style={{ maxWidth: 1280, margin: '0 auto', padding: 24, display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <span style={{ fontSize: 13, fontWeight: 700, letterSpacing: '0.1em', color: '#e6edf3' }}>DISLOCATION MONITOR</span>
        <TabInfo>
          <strong style={{ color: '#e6edf3' }}>Dislocation Monitor</strong> shows how far each fund's market price has drifted from its Net Asset Value (NAV).<br /><br />
          <strong style={{ color: '#58a6ff' }}>Discount / Premium</strong> — a negative number means the fund trades <em>below</em> its NAV (a discount), which is typical for muni CEFs. A positive number means it trades above NAV (a premium). Wider-than-usual discounts may represent buying opportunities; unusually narrow discounts or premiums suggest overvaluation.<br /><br />
          <strong style={{ color: '#58a6ff' }}>Z-score</strong> — how unusual today's discount is relative to its own 1-year history. A z-score of −{ZSCORE_THRESHOLD} or below means the discount is historically wide (fund is cheap relative to its own norm) and triggers a wide-discount alert. +{ZSCORE_THRESHOLD} or above means it is historically narrow or at a premium and triggers a narrow-discount alert. The bar below each card visualizes this on a scale.<br /><br />
          <strong style={{ color: '#58a6ff' }}>Z (3Y)</strong> — the same measure over a ~3-year window (weekly history pre-2025). A 1-year z-score on a trending discount flags "further along the trend than usual," not "likely to revert" — a fund cheap on <em>both</em> windows is cheap versus its long-run norm, not just a 1-year anomaly.<br /><br />
          <strong style={{ color: '#58a6ff' }}>vs fair value</strong> — the residual from a pooled regression of discounts on tax-equivalent yield spread, distribution coverage, leverage, and volume. Fair value is what the fund <em>should</em> trade at given its fundamentals; a negative residual means it trades cheaper than fundamentals justify (rank #1 = cheapest). This separates "unusual vs. its own history" (z-score) from "mispriced vs. what it should trade at."<br /><br />
          <strong style={{ color: '#58a6ff' }}>Alerts</strong> — fire when |Z| ≥ {ZSCORE_THRESHOLD} on <em>two consecutive snapshots</em> (a single stale print can't trigger), then tier by how many independent metrics agree: <em>WATCH</em> (dislocation only), <em>ACTIONABLE</em> (2+ confirmations from fair value, flow, long-window Z, or coverage), <em>HIGH CONVICTION</em> (|Z| ≥ 2 with multiple confirmations and no cautions). Peer-set outliers are capped at WATCH until the print is verified.<br /><br />
          <strong style={{ color: '#d29922' }}>OUTLIER</strong> — the fund's discount/premium sits more than 2 standard deviations outside the current peer set. Verify the print isn't stale or thin before acting on the signal.<br /><br />
          <strong style={{ color: '#8b949e' }}>THIN</strong> — average daily dollar volume is under $250k. One off-market trade can move the discount on funds this small.<br /><br />
          Data refreshed daily from yfinance.
        </TabInfo>
        {lastUpdated && <span style={{ fontSize: 12, color: '#8b949e', marginLeft: 8 }}>{lastUpdated}</span>}
      </div>

      {/* Fund grid */}
      <div style={{
        display: 'grid',
        gridTemplateColumns: `repeat(${Math.min(overview.length || 1, 5)}, 1fr)`,
        gap: 12,
      }}>
        {!overview.length
          ? <div style={{ ...emptyMsg, gridColumn: '1/-1' }}>Loading…</div>
          : overview.map(f => {
            const disc = f.discount_pct
            const z = f.stats?.zscore
            const isActive = f.ticker === activeTicker
            const hasAlert = f.unacked_alerts > 0

            return (
              <div
                key={f.ticker}
                onClick={() => selectFund(f.ticker)}
                style={{
                  background: isActive ? '#1c2333' : '#161b22',
                  border: `1px solid ${hasAlert ? '#f85149' : isActive ? '#58a6ff' : '#21262d'}`,
                  borderRadius: 8, padding: 16, cursor: 'pointer',
                  transition: 'border-color 0.15s, background 0.15s', userSelect: 'none',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                  <span style={{ fontSize: 17, fontWeight: 700, letterSpacing: '0.04em' }}>{f.ticker}</span>
                  <span style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                    {f.peer_outlier && (
                      <Badge color="#d29922" bg="#2b2111" label="OUTLIER"
                        title={`Discount is ${f.peer_zscore > 0 ? '+' : ''}${f.peer_zscore?.toFixed(1)} SD vs the peer set — check for a stale or thin print`} />
                    )}
                    {f.thin_liquidity && (
                      <Badge color="#8b949e" bg="#21262d" label="THIN"
                        title="Avg daily dollar volume below $250k — closing-price discounts may be print noise" />
                    )}
                    <span style={{ fontSize: 10, padding: '2px 7px', borderRadius: 10, background: '#21262d', color: '#8b949e' }}>{f.state}</span>
                  </span>
                </div>
                <div style={{ fontSize: 10, color: '#8b949e', marginBottom: 14, lineHeight: 1.4, minHeight: 28 }}>{f.name}</div>
                <div style={{ fontSize: 26, fontWeight: 700, lineHeight: 1, marginBottom: 4, color: discColorClass(disc) }}>
                  {fmtDisc(disc)}
                </div>
                <div style={{ fontSize: 11, color: '#8b949e', marginBottom: 12 }}>
                  {f.market_price != null ? '$' + f.market_price.toFixed(2) : '—'}&nbsp;price &nbsp;/&nbsp;
                  {f.nav != null ? '$' + f.nav.toFixed(2) : '—'}&nbsp;NAV
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 11, color: '#8b949e', marginBottom: 5 }}>
                  <span>Z-score</span>
                  <span style={{ fontWeight: 700, fontSize: 12, color: zColor(z) }}>
                    {z != null ? (z >= 0 ? '+' : '') + z.toFixed(2) : '—'}
                  </span>
                </div>
                {z != null && (
                  <div style={{ position: 'relative', height: 3, background: '#30363d', borderRadius: 2, marginBottom: 6 }}>
                    <div style={{
                      position: 'absolute', height: '100%', borderRadius: 2, width: '100%',
                      background: 'linear-gradient(90deg,#f85149 0%,#f0883e 25%,#30363d 42%,#30363d 58%,#f0883e 75%,#f85149 100%)',
                      opacity: 0.3,
                    }} />
                    <div style={{
                      position: 'absolute', width: 9, height: 9, borderRadius: '50%',
                      top: -3, left: zPct(z), transform: 'translateX(-50%)',
                      background: zColor(z), border: '1px solid #0d1117',
                    }} />
                  </div>
                )}
                {f.zscore_3y != null && (
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 11, color: '#8b949e', marginBottom: 5 }}>
                    <span>Z ({f.window_3y_years >= 2.9 ? '3Y' : `${f.window_3y_years?.toFixed(1)}Y`})</span>
                    <span style={{ fontWeight: 700, fontSize: 12, color: zColor(f.zscore_3y) }}>
                      {(f.zscore_3y >= 0 ? '+' : '') + f.zscore_3y.toFixed(2)}
                    </span>
                  </div>
                )}
                {f.residual_pp != null && (
                  <div
                    title={`Fair value ${fmtDisc(f.fitted_discount)} from pooled regression on TEY spread / coverage / leverage / flow — negative residual = cheaper than fundamentals justify`}
                    style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 11, color: '#8b949e', marginBottom: 5 }}
                  >
                    <span>vs fair value</span>
                    <span style={{ fontWeight: 700, fontSize: 12, color: f.residual_pp <= -1 ? '#3fb950' : f.residual_pp >= 1 ? '#f85149' : '#8b949e' }}>
                      {(f.residual_pp >= 0 ? '+' : '') + f.residual_pp.toFixed(1)}pp
                      {f.residual_rank != null && ` (#${f.residual_rank})`}
                    </span>
                  </div>
                )}
                {hasAlert && (
                  <div style={{ fontSize: 10, color: '#f85149', marginTop: 6 }}>
                    ⚠ {f.unacked_alerts} alert{f.unacked_alerts > 1 ? 's' : ''}
                  </div>
                )}
              </div>
            )
          })}
      </div>

      {/* Chart panel */}
      <div style={panel}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
          <span style={panelTitle}>{chartLabel}</span>
          <span style={{ fontSize: 11, color: '#8b949e' }}>{chartStatStr}</span>
        </div>
        <div style={{ position: 'relative', height: 290 }}>
          {chartData
            ? <Line data={chartData} options={chartOptions} />
            : <div style={{ ...emptyMsg, paddingTop: 80 }}>Select a fund to view history</div>}
        </div>
      </div>

      {/* Alerts panel */}
      <div style={panel}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
          <span style={panelTitle}>Alerts</span>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <span style={{ fontSize: 11, color: '#8b949e' }}>
              {unacked > 0 ? `${unacked} unacknowledged` : 'All clear'}
            </span>
            {ackError && <span style={{ fontSize: 11, color: '#f85149' }}>Could not acknowledge. Try again.</span>}
            {isAdmin && unacked > 0 && (
              <button onClick={ackAll} style={{ ...ackBtn, padding: '5px 14px', fontSize: 12 }}>Acknowledge all</button>
            )}
            {isAdmin && (
              <button
                onClick={triggerRun}
                disabled={runState === 'running'}
                style={{
                  background: runState === 'idle' ? '#238636' : 'none',
                  border: `1px solid ${runState === 'idle' ? '#2ea043' : '#30363d'}`,
                  color: runState === 'idle' ? '#fff' : '#8b949e',
                  padding: '5px 14px', borderRadius: 6, cursor: runState === 'running' ? 'default' : 'pointer',
                  fontSize: 12, fontFamily: 'inherit', transition: 'background 0.15s',
                }}
              >
                {runLabel}
              </button>
            )}
          </div>
        </div>
        <table style={{ width: '100%', borderCollapse: 'collapse' }}>
          <thead>
            <tr>
              {['Fund', 'Type', 'Severity', 'Discount', 'Z-Score', 'Description', 'Triggered', ''].map(h => (
                <th key={h} style={alertTh}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {!alerts.length
              ? (
                <tr><td colSpan={8}>
                  <div style={emptyMsg}>
                    No alerts yet.<br />Alerts fire when |Z| ≥ {ZSCORE_THRESHOLD} on two consecutive snapshots, then tier by how many independent metrics agree.
                  </div>
                </td></tr>
              )
              : alerts.map(a => (
                <tr key={a.id} style={{ opacity: a.acknowledged ? 0.4 : 1 }}>
                  <td style={{ ...alertTd, whiteSpace: 'nowrap' }}>
                    <strong>{a.ticker}</strong> <span style={{ color: '#8b949e' }}>{a.state}</span>
                  </td>
                  <td style={alertTd}>
                    <span style={{ display: 'inline-block', fontSize: 10, padding: '2px 8px', borderRadius: 10, fontWeight: 600, whiteSpace: 'nowrap', ...alertTypeStyle(a.alert_type) }}>
                      {a.alert_type.replace(/_/g, ' ')}
                    </span>
                  </td>
                  <td style={alertTd}>
                    {a.severity
                      ? <Badge {...severityBadge(a.severity)} />
                      : <span style={{ color: '#8b949e' }}>—</span>}
                  </td>
                  <td style={{ ...alertTd, whiteSpace: 'nowrap', color: a.discount_pct < 0 ? '#3fb950' : '#f85149' }}>
                    {fmtDisc(a.discount_pct)}
                  </td>
                  <td style={{ ...alertTd, whiteSpace: 'nowrap', color: zColor(a.discount_zscore) }}>
                    {a.discount_zscore != null ? (a.discount_zscore >= 0 ? '+' : '') + a.discount_zscore.toFixed(2) : '—'}
                  </td>
                  <td style={{ ...alertTd, maxWidth: 380, lineHeight: 1.5, fontSize: 12 }}>{a.description}</td>
                  <td style={{ ...alertTd, whiteSpace: 'nowrap', color: '#8b949e' }}>{fmtDT(a.triggered_at)}</td>
                  <td style={alertTd}>
                    {a.acknowledged
                      ? <span style={{ color: '#8b949e' }}>✓</span>
                      : isAdmin && <button onClick={() => ackAlerts([a.id])} style={ackBtn}>Acknowledge</button>}
                  </td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>
    </main>
  )
}

function alertTypeStyle(type) {
  if (type === 'discount_wide') return { background: 'rgba(63,185,80,0.15)', color: '#3fb950' }
  if (type === 'discount_narrow') return { background: 'rgba(248,81,73,0.15)', color: '#f85149' }
  return { background: 'rgba(210,153,34,0.15)', color: '#d29922' }
}

function severityBadge(severity) {
  const cfg = {
    watch:           { color: '#8b949e', bg: '#21262d', label: 'WATCH' },
    actionable:      { color: '#f0883e', bg: '#2b1d11', label: 'ACTIONABLE' },
    high_conviction: { color: '#f85149', bg: '#2d1216', label: 'HIGH CONVICTION' },
  }
  return cfg[severity] || cfg.watch
}

const panel = { background: '#161b22', border: '1px solid #21262d', borderRadius: 8, padding: 20 }
const panelTitle = { fontSize: 11, fontWeight: 600, color: '#8b949e', textTransform: 'uppercase', letterSpacing: '0.1em' }
const emptyMsg = { textAlign: 'center', padding: 36, color: '#8b949e', fontSize: 12, lineHeight: 1.6 }
const alertTh = { textAlign: 'left', padding: '6px 12px', borderBottom: '1px solid #21262d', color: '#8b949e', fontSize: 10, textTransform: 'uppercase', letterSpacing: '0.08em', fontWeight: 600 }
const alertTd = { padding: '10px 12px', borderBottom: '1px solid #21262d', verticalAlign: 'top' }
const ackBtn = { background: 'rgba(88,166,255,0.12)', border: '1px solid #58a6ff', color: '#58a6ff', fontWeight: 600, padding: '5px 10px', borderRadius: 6, cursor: 'pointer', fontSize: 11, fontFamily: 'inherit', whiteSpace: 'nowrap' }
