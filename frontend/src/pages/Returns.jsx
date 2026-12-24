import { useState, useEffect } from 'react'
import TabInfo from '../components/TabInfo.jsx'
import { usePageContext } from '../contexts/ChatContext.jsx'

const mono = "'SF Mono','Fira Code','Cascadia Code',ui-monospace,monospace"
const PERIODS = ['1W', '1M', '3M', '1Y']
const PERIOD_KEYS = { '1W': 'w1', '1M': 'm1', '3M': 'm3', '1Y': 'y1' }

function fmtRet(v) {
  if (v == null) return '—'
  return (v >= 0 ? '+' : '') + v.toFixed(2) + '%'
}

function fmtDisc(v) {
  if (v == null) return '—'
  return (v >= 0 ? '+' : '') + v.toFixed(2) + 'pp'
}

function fmtPrice(v) {
  if (v == null) return '—'
  return '$' + v.toFixed(2)
}

function retColor(v) {
  if (v == null) return '#8b949e'
  return v >= 0 ? '#3fb950' : '#f85149'
}

function discColor(v) {
  if (v == null) return '#8b949e'
  // positive = discount narrowed (good for holders), negative = widened
  return v > 0 ? '#3fb950' : v < 0 ? '#f85149' : '#8b949e'
}

export default function Returns() {
  usePageContext('returns')
  const [funds, setFunds] = useState([])
  const [loading, setLoading] = useState(true)
  const [period, setPeriod] = useState('1M')
  const [sortKey, setSortKey] = useState('price_return')
  const [sortDir, setSortDir] = useState('desc')

  useEffect(() => {
    fetch('/api/v1/signals/returns')
      .then(r => r.json())
      .then(setFunds)
      .catch(() => setFunds([]))
      .finally(() => setLoading(false))
  }, [])

  function handleSort(key) {
    if (sortKey === key) {
      setSortDir(d => d === 'desc' ? 'asc' : 'desc')
    } else {
      setSortKey(key)
      setSortDir('desc')
    }
  }

  const pKey = PERIOD_KEYS[period]

  const sorted = [...funds].sort((a, b) => {
    let av, bv
    if (sortKey === 'price_52w_high' || sortKey === 'price_52w_low' || sortKey === 'discount_52w_high' || sortKey === 'discount_52w_low') {
      av = a[sortKey]
      bv = b[sortKey]
    } else {
      av = a[pKey]?.[sortKey]
      bv = b[pKey]?.[sortKey]
    }
    if (av == null && bv == null) return 0
    if (av == null) return 1
    if (bv == null) return -1
    return sortDir === 'desc' ? bv - av : av - bv
  })

  function SortTh({ label, sKey, style = {} }) {
    const active = sortKey === sKey
    return (
      <th
        onClick={() => handleSort(sKey)}
        style={{
          textAlign: 'left', padding: '8px 12px', color: active ? '#58a6ff' : '#8b949e',
          fontWeight: 600, letterSpacing: '0.06em', whiteSpace: 'nowrap',
          cursor: 'pointer', userSelect: 'none', ...style,
        }}
      >
        {label.toUpperCase()}{active ? (sortDir === 'desc' ? ' ↓' : ' ↑') : ''}
      </th>
    )
  }

  return (
    <div style={{ padding: '28px 32px', fontFamily: mono }}>
      <div style={{ marginBottom: 24 }}>
        <h2 style={{ fontSize: 13, fontWeight: 700, letterSpacing: '0.1em', color: '#e6edf3', margin: 0, marginBottom: 4, display: 'flex', alignItems: 'center' }}>
          RETURNS MONITOR
          <TabInfo>
            <strong style={{ color: '#e6edf3' }}>Returns Monitor</strong> tracks price performance, NAV performance, and how the discount/premium has shifted over a selected period.<br /><br />
            <strong style={{ color: '#58a6ff' }}>Price Return</strong> — how much the fund's market price has changed, <em>excluding distributions</em>. This is the raw price move you'd see on a chart.<br /><br />
            <strong style={{ color: '#58a6ff' }}>Total Return (TR)</strong> — price (or NAV) change <em>plus distributions paid during the period</em>. Since muni CEFs pay out most of their return as monthly income, total return is the better measure of what a holder actually earned.<br /><br />
            <strong style={{ color: '#58a6ff' }}>NAV Return</strong> — how much the fund's underlying bond portfolio has changed in value. If NAV return is strong but price return is weak, the discount is widening (fund getting cheaper relative to its assets).<br /><br />
            <strong style={{ color: '#58a6ff' }}>Disc Δ (discount change)</strong> — how many percentage points the discount has widened or narrowed over the period. A positive number means the discount narrowed (price rose faster than NAV). A negative number means it widened (price fell faster than NAV).<br /><br />
            Use the period buttons (1W / 1M / 3M / 1Y) to change the lookback window.
          </TabInfo>
        </h2>
        <p style={{ color: '#8b949e', fontSize: 12, margin: 0 }}>
          Price and NAV returns with discount change over selected period. Click column headers to sort.
        </p>
      </div>

      {/* Period selector */}
      <div style={{ display: 'flex', gap: 8, marginBottom: 24 }}>
        {PERIODS.map(p => (
          <button
            key={p}
            onClick={() => { setPeriod(p); setSortKey('price_return'); setSortDir('desc') }}
            style={{
              background: period === p ? '#1f6feb' : 'none',
              border: '1px solid ' + (period === p ? '#1f6feb' : '#30363d'),
              color: period === p ? '#ffffff' : '#8b949e',
              padding: '5px 14px', borderRadius: 6, cursor: 'pointer',
              fontSize: 12, fontFamily: mono,
            }}
          >
            {p}
          </button>
        ))}
      </div>

      {loading ? (
        <div style={{ color: '#8b949e', fontSize: 12 }}>Loading...</div>
      ) : (
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
            <thead>
              <tr style={{ borderBottom: '1px solid #21262d' }}>
                <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8b949e', fontWeight: 600, letterSpacing: '0.06em', whiteSpace: 'nowrap' }}>TICKER</th>
                <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8b949e', fontWeight: 600, letterSpacing: '0.06em', whiteSpace: 'nowrap' }}>FUND</th>
                <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8b949e', fontWeight: 600, letterSpacing: '0.06em', whiteSpace: 'nowrap' }}>ST</th>
                <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8b949e', fontWeight: 600, letterSpacing: '0.06em', whiteSpace: 'nowrap' }}>PRICE</th>
                <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8b949e', fontWeight: 600, letterSpacing: '0.06em', whiteSpace: 'nowrap' }}>NAV</th>
                <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8b949e', fontWeight: 600, letterSpacing: '0.06em', whiteSpace: 'nowrap' }}>DISC</th>
                <SortTh label={`${period} P RET`} sKey="price_return" />
                <SortTh label={`${period} P TR`} sKey="price_total_return" />
                <SortTh label={`${period} NAV RET`} sKey="nav_return" />
                <SortTh label={`${period} NAV TR`} sKey="nav_total_return" />
                <SortTh label={`${period} ΔDISC`} sKey="discount_change" />
                <SortTh label="52W P HI" sKey="price_52w_high" />
                <SortTh label="52W P LO" sKey="price_52w_low" />
                <SortTh label="52W DISC HI" sKey="discount_52w_high" />
                <SortTh label="52W DISC LO" sKey="discount_52w_low" />
              </tr>
            </thead>
            <tbody>
              {sorted.map((f, i) => {
                const p = f[pKey]
                return (
                  <tr key={f.ticker} style={{ borderBottom: '1px solid #161b22', background: i % 2 === 0 ? 'transparent' : '#0d1117' }}>
                    <td style={{ padding: '10px 12px', color: '#58a6ff', fontWeight: 700 }}>{f.ticker}</td>
                    <td style={{ padding: '10px 12px', color: '#e6edf3', maxWidth: 220, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{f.name}</td>
                    <td style={{ padding: '10px 12px', color: '#8b949e' }}>{f.state}</td>
                    <td style={{ padding: '10px 12px', color: '#e6edf3' }}>{fmtPrice(f.market_price)}</td>
                    <td style={{ padding: '10px 12px', color: '#8b949e' }}>{fmtPrice(f.nav)}</td>
                    <td style={{ padding: '10px 12px', color: f.discount_pct != null ? (f.discount_pct < 0 ? '#3fb950' : '#f85149') : '#8b949e' }}>
                      {f.discount_pct != null ? (f.discount_pct >= 0 ? '+' : '') + f.discount_pct.toFixed(2) + '%' : '—'}
                    </td>
                    <td style={{ padding: '10px 12px', color: retColor(p?.price_return), fontWeight: 600 }}>{fmtRet(p?.price_return)}</td>
                    <td style={{ padding: '10px 12px', color: retColor(p?.price_total_return), fontWeight: 600 }}>{fmtRet(p?.price_total_return)}</td>
                    <td style={{ padding: '10px 12px', color: retColor(p?.nav_return), fontWeight: 600 }}>{fmtRet(p?.nav_return)}</td>
                    <td style={{ padding: '10px 12px', color: retColor(p?.nav_total_return), fontWeight: 600 }}>{fmtRet(p?.nav_total_return)}</td>
                    <td style={{ padding: '10px 12px', color: discColor(p?.discount_change), fontWeight: 600 }}>{fmtDisc(p?.discount_change)}</td>
                    <td style={{ padding: '10px 12px', color: '#8b949e' }}>{fmtPrice(f.price_52w_high)}</td>
                    <td style={{ padding: '10px 12px', color: '#8b949e' }}>{fmtPrice(f.price_52w_low)}</td>
                    <td style={{ padding: '10px 12px', color: '#8b949e' }}>{f.discount_52w_high != null ? (f.discount_52w_high >= 0 ? '+' : '') + f.discount_52w_high.toFixed(2) + '%' : '—'}</td>
                    <td style={{ padding: '10px 12px', color: '#8b949e' }}>{f.discount_52w_low != null ? (f.discount_52w_low >= 0 ? '+' : '') + f.discount_52w_low.toFixed(2) + '%' : '—'}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      <div style={{ marginTop: 20, color: '#8b949e', fontSize: 11, lineHeight: 1.6 }}>
        RET = price/NAV change only, excluding distributions. TR = total return including distributions paid during the period (ex-date basis). ΔDisc = discount change in percentage points (positive = narrowed, negative = widened).
        <br />
        52W ranges computed from daily snapshots. Disc Hi = least negative (narrowest) discount over the past year.
      </div>
    </div>
  )
}
