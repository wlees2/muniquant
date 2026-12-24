import { useState, useEffect } from 'react'
import TabInfo from '../components/TabInfo.jsx'
import Badge from '../components/Badge.jsx'
import { usePageContext } from '../contexts/ChatContext.jsx'

const mono = "'SF Mono','Fira Code','Cascadia Code',ui-monospace,monospace"

function trendBadge(trend) {
  if (!trend) return null
  const cfg = {
    stable:  { color: '#8b949e', bg: '#21262d', label: 'STABLE' },
    raised:  { color: '#3fb950', bg: '#0d2818', label: '▲ RAISED' },
    cut:     { color: '#f85149', bg: '#2d1216', label: '▼ CUT' },
  }
  const c = cfg[trend] || cfg.stable
  return <Badge color={c.color} bg={c.bg} label={c.label} />
}

function fmtAmt(v) {
  return v != null ? '$' + v.toFixed(4) : '—'
}

function fmtRate(v) {
  return v != null ? v.toFixed(2) + '%' : '—'
}

function fmtUnii(v) {
  if (v == null) return <span style={{ color: '#8b949e' }}>—</span>
  const color = v >= 0 ? '#3fb950' : '#f85149'
  return <span style={{ color }}>${v.toFixed(4)}</span>
}

function fmtLeverage(v) {
  if (v == null) return <span style={{ color: '#8b949e' }}>—</span>
  // Effective leverage = (total_assets - net_assets) / total_assets = 1 - 1/ratio
  const pct = (1 - 1 / v) * 100
  const color = pct < 30 ? '#3fb950' : pct < 40 ? '#e3b341' : '#f85149'
  return <span style={{ color }}>{pct.toFixed(1)}%</span>
}

function fmtCoverage(v, asOf) {
  if (v == null) return <span style={{ color: '#8b949e' }}>—</span>
  const color = v >= 1.0 ? '#3fb950' : v >= 0.9 ? '#e3b341' : '#f85149'
  const stale = asOf && (new Date() - new Date(asOf)) / (1000 * 60 * 60 * 24 * 30) > 8
  return (
    <span>
      <span style={{ color }}>{(v * 100).toFixed(1)}%</span>
      {stale && <span style={{ color: '#e3b341', fontSize: 10, marginLeft: 4 }}>(stale)</span>}
    </span>
  )
}

export default function DistSustainability() {
  usePageContext('distribution')
  const [funds, setFunds] = useState([])
  const [loading, setLoading] = useState(true)
  const [sortKey, setSortKey] = useState('trend')
  const [sortDir, setSortDir] = useState('asc')
  const [showHistory, setShowHistory] = useState(false)

  useEffect(() => {
    fetch('/api/v1/signals/distribution-sustainability')
      .then(r => r.json())
      .then(setFunds)
      .catch(() => setFunds([]))
      .finally(() => setLoading(false))
  }, [])

  const TREND_ORDER = { cut: 0, stable: 1, raised: 2, null: 3 }

  const sorted = [...funds].sort((a, b) => {
    let av, bv
    if (sortKey === 'trend') {
      av = TREND_ORDER[a.trend] ?? 3
      bv = TREND_ORDER[b.trend] ?? 3
    } else if (sortKey === 'dist_count_12m') {
      av = a.dist_count_12m; bv = b.dist_count_12m
    } else if (sortKey === 'annual_total') {
      av = a.annual_total ?? -1; bv = b.annual_total ?? -1
    } else if (sortKey === 'last_distribution_amount') {
      av = a.last_distribution_amount ?? -1; bv = b.last_distribution_amount ?? -1
    } else if (sortKey === 'distribution_rate_pct') {
      av = a.distribution_rate_pct ?? -1; bv = b.distribution_rate_pct ?? -1
    } else if (sortKey === 'unii_per_share') {
      av = a.unii_per_share ?? -999; bv = b.unii_per_share ?? -999
    } else if (sortKey === 'coverage_ratio') {
      av = a.coverage_ratio ?? -1; bv = b.coverage_ratio ?? -1
    } else if (sortKey === 'leverage_ratio') {
      av = a.leverage_ratio ?? -1; bv = b.leverage_ratio ?? -1
    } else {
      return 0
    }
    return sortDir === 'asc' ? av - bv : bv - av
  })

  function SortTh({ label, sKey }) {
    const active = sortKey === sKey
    return (
      <th
        onClick={() => { if (sortKey === sKey) setSortDir(d => d === 'asc' ? 'desc' : 'asc'); else { setSortKey(sKey); setSortDir('asc') } }}
        style={{ textAlign: 'left', padding: '8px 12px', color: active ? '#58a6ff' : '#8b949e', fontWeight: 600, letterSpacing: '0.06em', whiteSpace: 'nowrap', cursor: 'pointer', userSelect: 'none' }}
      >
        {label.toUpperCase()}{active ? (sortDir === 'asc' ? ' ↑' : ' ↓') : ''}
      </th>
    )
  }

  // All history events across all funds, sorted desc
  const allHistory = funds
    .flatMap(f => f.recent_history.map(h => ({ ...h, name: f.name })))
    .sort((a, b) => b.ex_date.localeCompare(a.ex_date))

  const cuts = funds.filter(f => f.trend === 'cut').length
  const raised = funds.filter(f => f.trend === 'raised').length

  return (
    <div style={{ padding: '28px 32px', fontFamily: mono }}>
      <div style={{ marginBottom: 24 }}>
        <h2 style={{ fontSize: 13, fontWeight: 700, letterSpacing: '0.1em', color: '#e6edf3', margin: 0, marginBottom: 4, display: 'flex', alignItems: 'center' }}>
          DISTRIBUTION SUSTAINABILITY
          <TabInfo>
            <strong style={{ color: '#e6edf3' }}>Distribution Sustainability</strong> tracks whether each fund is earning enough income to keep paying its monthly distribution.<br /><br />
            <strong style={{ color: '#58a6ff' }}>Trend</strong> — compares the most recent distribution amount to one year ago. A cut means the fund lowered its payout; raised means it increased it.<br /><br />
            <strong style={{ color: '#58a6ff' }}>NII/Share</strong> — Net Investment Income per share for the most recent semi-annual or annual reporting period, sourced from SEC EDGAR N-CSR filings. This is what the fund actually <em>earned</em> in income (interest from its bond holdings minus expenses).<br /><br />
            <strong style={{ color: '#58a6ff' }}>Coverage</strong> — annualized NII divided by annual distributions. Coverage below 100% means the fund is paying out more than it earns — the gap is funded by return of capital or gains, which is not sustainable long-term. Coverage above 100% means distributions are fully earned. <em>Note: true UNII (undistributed NII balance) would be a more precise measure but requires additional balance-sheet data not yet extracted.</em><br /><br />
            <strong style={{ color: '#58a6ff' }}>Leverage</strong> — borrowed capital as a percentage of net assets, sourced from N-PORT monthly filings (total assets ÷ net assets − 1). CEFs borrow to amplify income; leverage above 37% significantly increases interest-rate and redemption risk. Green &lt; 30% · Yellow 30–40% · Red &gt; 40%.<br /><br />
            <strong style={{ color: '#58a6ff' }}>Dist Rate</strong> — annual distribution yield as a percentage of current market price.<br /><br />
            Data sources: distributions via yfinance; NII and coverage via SEC EDGAR N-CSR/N-CSRS; leverage via SEC EDGAR N-PORT (all updated monthly on the 1st).
          </TabInfo>
        </h2>
        <p style={{ color: '#8b949e', fontSize: 12, margin: 0 }}>
          Distribution history, frequency, and trend vs. prior year. Source: yfinance.
          {cuts > 0 && <span style={{ color: '#f85149', marginLeft: 12 }}>{cuts} cut{cuts > 1 ? 's' : ''} detected</span>}
          {raised > 0 && <span style={{ color: '#3fb950', marginLeft: 12 }}>{raised} raised</span>}
        </p>
      </div>

      {loading ? (
        <div style={{ color: '#8b949e', fontSize: 12 }}>Loading...</div>
      ) : (
        <>
          {/* Summary table */}
          <div style={{ overflowX: 'auto', marginBottom: 32 }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
              <thead>
                <tr style={{ borderBottom: '1px solid #21262d' }}>
                  <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8b949e', fontWeight: 600, letterSpacing: '0.06em', whiteSpace: 'nowrap' }}>TICKER</th>
                  <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8b949e', fontWeight: 600, letterSpacing: '0.06em', whiteSpace: 'nowrap' }}>FUND</th>
                  <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8b949e', fontWeight: 600, letterSpacing: '0.06em', whiteSpace: 'nowrap' }}>ST</th>
                  <SortTh label="Trend" sKey="trend" />
                  <SortTh label="NII/Sh" sKey="unii_per_share" />
                  <SortTh label="Coverage" sKey="coverage_ratio" />
                  <SortTh label="Leverage" sKey="leverage_ratio" />
                  <SortTh label="Dist Rate" sKey="distribution_rate_pct" />
                  <SortTh label="Last Amount" sKey="last_distribution_amount" />
                  <SortTh label="Annual Total" sKey="annual_total" />
                  <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8b949e', fontWeight: 600, letterSpacing: '0.06em', whiteSpace: 'nowrap' }}>FREQUENCY</th>
                  <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8b949e', fontWeight: 600, letterSpacing: '0.06em', whiteSpace: 'nowrap' }}>LAST EX-DATE</th>
                  <SortTh label="12M Count" sKey="dist_count_12m" />
                </tr>
              </thead>
              <tbody>
                {sorted.map((f, i) => (
                  <tr key={f.ticker} style={{ borderBottom: '1px solid #161b22', background: i % 2 === 0 ? 'transparent' : '#0d1117' }}>
                    <td style={{ padding: '10px 12px', color: '#58a6ff', fontWeight: 700 }}>{f.ticker}</td>
                    <td style={{ padding: '10px 12px', color: '#e6edf3', maxWidth: 220, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{f.name}</td>
                    <td style={{ padding: '10px 12px', color: '#8b949e' }}>{f.state}</td>
                    <td style={{ padding: '10px 12px' }}>{trendBadge(f.trend) ?? <span style={{ color: '#8b949e' }}>—</span>}</td>
                    <td style={{ padding: '10px 12px' }}>{fmtUnii(f.unii_per_share)}</td>
                    <td style={{ padding: '10px 12px' }}>{fmtCoverage(f.coverage_ratio, f.unii_as_of)}</td>
                    <td style={{ padding: '10px 12px' }}>{fmtLeverage(f.leverage_ratio)}</td>
                    <td style={{ padding: '10px 12px', color: '#e6edf3' }}>{fmtRate(f.distribution_rate_pct)}</td>
                    <td style={{ padding: '10px 12px', color: '#e6edf3' }}>{fmtAmt(f.last_distribution_amount)}</td>
                    <td style={{ padding: '10px 12px', color: '#e6edf3' }}>{fmtAmt(f.annual_total)}</td>
                    <td style={{ padding: '10px 12px', color: '#8b949e' }}>{f.distribution_frequency ?? '—'}</td>
                    <td style={{ padding: '10px 12px', color: '#8b949e' }}>{f.last_ex_date ?? '—'}</td>
                    <td style={{ padding: '10px 12px', color: f.dist_count_12m === 0 ? '#f85149' : '#8b949e' }}>{f.dist_count_12m}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Distribution history toggle */}
          <div style={{ marginBottom: 12 }}>
            <button
              onClick={() => setShowHistory(h => !h)}
              style={{
                background: 'none', border: '1px solid #30363d', color: '#8b949e',
                padding: '5px 14px', borderRadius: 6, cursor: 'pointer', fontSize: 12, fontFamily: mono,
              }}
            >
              {showHistory ? 'Hide' : 'Show'} Distribution History (last 12 months)
            </button>
          </div>

          {showHistory && (
            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid #21262d' }}>
                    {['Ex-Date', 'Ticker', 'Fund', 'Amount', 'Frequency'].map(h => (
                      <th key={h} style={{ textAlign: 'left', padding: '6px 12px', color: '#8b949e', fontWeight: 600, letterSpacing: '0.06em', whiteSpace: 'nowrap' }}>
                        {h.toUpperCase()}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {allHistory.map((h, i) => (
                    <tr key={`${h.ticker}-${h.ex_date}`} style={{ borderBottom: '1px solid #161b22', background: i % 2 === 0 ? 'transparent' : '#0d1117' }}>
                      <td style={{ padding: '7px 12px', color: '#8b949e' }}>{h.ex_date}</td>
                      <td style={{ padding: '7px 12px', color: '#58a6ff', fontWeight: 700 }}>{h.ticker}</td>
                      <td style={{ padding: '7px 12px', color: '#e6edf3', maxWidth: 220, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{h.name}</td>
                      <td style={{ padding: '7px 12px', color: '#e6edf3' }}>{fmtAmt(h.amount)}</td>
                      <td style={{ padding: '7px 12px', color: '#8b949e' }}>{h.frequency ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <div style={{ marginTop: 20, color: '#8b949e', fontSize: 11, lineHeight: 1.6 }}>
            Trend compares most recent distribution amount to the oldest in the 13-month window. NII/Coverage sourced from SEC EDGAR N-CSR/N-CSRS filings. Leverage sourced from N-PORT monthly filings. All EDGAR data updated on the 1st of each month.
          </div>
        </>
      )}
    </div>
  )
}
