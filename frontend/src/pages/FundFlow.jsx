import { useState, useEffect } from 'react'
import TabInfo from '../components/TabInfo.jsx'
import { usePageContext } from '../contexts/ChatContext.jsx'

const mono = "'SF Mono','Fira Code','Cascadia Code',ui-monospace,monospace"

const SPIKE_THRESHOLD = 2.0
const ELEVATED_THRESHOLD = 1.5

function fmtVol(v) {
  if (v == null) return '—'
  if (v >= 1_000_000) return (v / 1_000_000).toFixed(2) + 'M'
  if (v >= 1_000) return (v / 1_000).toFixed(1) + 'K'
  return v.toString()
}

function fmtDollars(v) {
  if (v == null) return '—'
  if (v >= 1_000_000) return '$' + (v / 1_000_000).toFixed(2) + 'M'
  if (v >= 1_000) return '$' + (v / 1_000).toFixed(0) + 'K'
  return '$' + Math.round(v)
}

function ratioColor(ratio) {
  if (ratio == null) return '#8b949e'
  if (ratio >= SPIKE_THRESHOLD) return '#f85149'
  if (ratio >= ELEVATED_THRESHOLD) return '#e3b341'
  return '#3fb950'
}

function ratioLabel(ratio, spike) {
  if (ratio == null) return '—'
  const label = ratio.toFixed(2) + 'x'
  return spike ? label + ' ⚡' : label
}

export default function FundFlow() {
  usePageContext('fund-flow')
  const [funds, setFunds] = useState([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    fetch('/api/v1/signals/fund-flow')
      .then(r => r.json())
      .then(setFunds)
      .catch(() => setFunds([]))
      .finally(() => setLoading(false))
  }, [])

  const spikes = funds.filter(f => f.spike).length
  const noData = funds.filter(f => f.data_days === 0).length

  return (
    <div style={{ padding: '28px 32px', fontFamily: mono }}>
      <div style={{ marginBottom: 24 }}>
        <h2 style={{ fontSize: 13, fontWeight: 700, letterSpacing: '0.1em', color: '#e6edf3', margin: 0, marginBottom: 4, display: 'flex', alignItems: 'center' }}>
          TRADING FLOW TRACKER
          <TabInfo>
            <strong style={{ color: '#e6edf3' }}>Trading Flow Tracker</strong> monitors secondary-market trading volume to detect unusual investor activity — potential signals of forced selling, institutional accumulation, or news-driven moves.<br /><br />
            Note this is <strong style={{ color: '#e6edf3' }}>trading activity, not net asset flows</strong>: closed-end funds have a fixed share count, so unlike open-end funds there are no daily creations or redemptions. Every trade has a buyer and a seller — what changes is how much stock is changing hands.<br /><br />
            <strong style={{ color: '#58a6ff' }}>Volume Ratio</strong> — today's share volume divided by the 20-day average. A ratio of 1.0x is normal. 2.0x or above is flagged as a spike.<br /><br />
            <strong style={{ color: '#58a6ff' }}>$ Turnover</strong> — shares traded × that day's closing price. Because share prices differ across funds, dollar turnover shows the actual money changing hands and makes activity comparable fund-to-fund.<br /><br />
            Why it matters: muni CEFs are thinly traded. A sudden volume spike often precedes or accompanies a large price move. Spikes without obvious news may indicate institutional rebalancing or forced liquidation, which can create temporary mispricings.<br /><br />
            Data refreshed daily from yfinance.
          </TabInfo>
        </h2>
        <p style={{ color: '#8b949e', fontSize: 12, margin: 0 }}>
          Secondary-market trading volume vs. 20-day average — not net asset flows. Ratio ≥ 2.0x flagged as unusual activity.
          {spikes > 0 && <span style={{ color: '#f85149', marginLeft: 12 }}>{spikes} spike{spikes > 1 ? 's' : ''} today</span>}
        </p>
      </div>

      {loading ? (
        <div style={{ color: '#8b949e', fontSize: 12 }}>Loading...</div>
      ) : (
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
            <thead>
              <tr style={{ borderBottom: '1px solid #21262d' }}>
                {['Ticker', 'Fund', 'State', "Today's Vol", '20d Avg', "Today's $", '20d Avg $', 'Ratio', 'History'].map(h => (
                  <th key={h} style={{ textAlign: 'left', padding: '8px 12px', color: '#8b949e', fontWeight: 600, letterSpacing: '0.06em', whiteSpace: 'nowrap' }}>
                    {h.toUpperCase()}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {funds.map((f, i) => (
                <tr
                  key={f.ticker}
                  style={{ borderBottom: '1px solid #161b22', background: i % 2 === 0 ? 'transparent' : '#0d1117' }}
                >
                  <td style={{ padding: '10px 12px', color: '#58a6ff', fontWeight: 700 }}>{f.ticker}</td>
                  <td style={{ padding: '10px 12px', color: '#e6edf3', maxWidth: 260 }}>{f.name}</td>
                  <td style={{ padding: '10px 12px', color: '#8b949e' }}>{f.state}</td>
                  <td style={{ padding: '10px 12px', color: '#e6edf3' }}>{fmtVol(f.latest_volume)}</td>
                  <td style={{ padding: '10px 12px', color: '#8b949e' }}>{fmtVol(f.avg_20d_volume)}</td>
                  <td style={{ padding: '10px 12px', color: '#e6edf3' }}>{fmtDollars(f.latest_dollar_volume)}</td>
                  <td style={{ padding: '10px 12px', color: '#8b949e' }}>{fmtDollars(f.avg_20d_dollar_volume)}</td>
                  <td style={{ padding: '10px 12px', color: ratioColor(f.volume_ratio), fontWeight: 600 }}>
                    {ratioLabel(f.volume_ratio, f.spike)}
                  </td>
                  <td style={{ padding: '10px 12px', color: '#8b949e' }}>
                    {f.data_days === 0 ? 'No data' : `${f.data_days}d`}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div style={{ marginTop: 20, color: '#8b949e', fontSize: 11, lineHeight: 1.6 }}>
        Volume source: yfinance (NYSE/ARCA).
        {noData > 0 && ` ${noData} fund${noData > 1 ? 's' : ''} pending first data push.`}
        <br />
        Ratio = today's volume ÷ 20-day average. Green &lt; 1.5x · Yellow 1.5–2.0x · Red ≥ 2.0x
        <br />
        $ Turnover = shares × that day's close — actual money changing hands. Trading activity only; CEF share counts are fixed, so this is not creations/redemptions.
      </div>
    </div>
  )
}
