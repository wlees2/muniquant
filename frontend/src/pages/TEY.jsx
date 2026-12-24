import { useState, useEffect } from 'react'
import TabInfo from '../components/TabInfo.jsx'
import { usePageContext } from '../contexts/ChatContext.jsx'

const mono = "'SF Mono','Fira Code','Cascadia Code',ui-monospace,monospace"

const STATE_RATES = { CA: 0.133, NY: 0.109, NJ: 0.1075, VA: 0.0575, PA: 0.0307, MA: 0.05 }

const BRACKETS = [
  { label: '22%', value: 0.22 },
  { label: '24%', value: 0.24 },
  { label: '32%', value: 0.32 },
  { label: '35%', value: 0.35 },
  { label: '37%', value: 0.37 },
  { label: '40.8% (+NIIT)', value: 0.408 },
]

function fmtPct(v) {
  if (v == null) return '—'
  return v.toFixed(2) + '%'
}

function calcTEY(distRate, fedRate, stateRate) {
  if (distRate == null) return null
  return distRate / (1 - fedRate - stateRate)
}

export default function TEY() {
  usePageContext('tey')
  const [funds, setFunds] = useState([])
  const [loading, setLoading] = useState(true)
  const [fedRate, setFedRate] = useState(0.37)
  const [applyState, setApplyState] = useState(true)

  useEffect(() => {
    fetch('/api/v1/signals/tey')
      .then(r => r.json())
      .then(data => {
        // sort by state TEY descending (nulls last)
        data.sort((a, b) => {
          const ta = a.distribution_rate_pct != null ? a.distribution_rate_pct / (1 - fedRate - (STATE_RATES[a.state] || 0)) : -Infinity
          const tb = b.distribution_rate_pct != null ? b.distribution_rate_pct / (1 - fedRate - (STATE_RATES[b.state] || 0)) : -Infinity
          return tb - ta
        })
        setFunds(data)
      })
      .catch(() => setFunds([]))
      .finally(() => setLoading(false))
  }, [])

  const sorted = [...funds].sort((a, b) => {
    const sr = (f) => applyState ? (STATE_RATES[f.state] || 0) : 0
    const tey = (f) => f.distribution_rate_pct != null ? f.distribution_rate_pct / (1 - fedRate - sr(f)) : -Infinity
    return tey(b) - tey(a)
  })

  return (
    <div style={{ padding: '28px 32px', fontFamily: mono }}>
      <div style={{ marginBottom: 24 }}>
        <h2 style={{ fontSize: 13, fontWeight: 700, letterSpacing: '0.1em', color: '#e6edf3', margin: 0, marginBottom: 4, display: 'flex', alignItems: 'center' }}>
          TAX-EQUIVALENT YIELD MONITOR
          <TabInfo>
            <strong style={{ color: '#e6edf3' }}>Tax-Equivalent Yield (TEY)</strong> answers: "what taxable yield would I need to match this muni fund's after-tax income?"<br /><br />
            Municipal bond interest is exempt from federal income tax (and often state tax if you live in the issuing state). So a 4% muni yield is worth more to a high-bracket investor than it looks on paper.<br /><br />
            <strong style={{ color: '#58a6ff' }}>Formula</strong>: TEY = Distribution Rate ÷ (1 − Federal Rate − State Rate)<br /><br />
            Example: a 4% muni yield for someone in the 37% federal bracket and 9.3% CA state bracket has a TEY of 4% ÷ (1 − 0.37 − 0.093) = <strong style={{ color: '#3fb950' }}>7.33%</strong> — meaning you'd need a 7.33% taxable bond to match it after tax.<br /><br />
            Select your federal tax bracket and whether to apply your state's rate using the controls above. State rate is applied only if the fund's focus state matches your own.<br /><br />
            <strong style={{ color: '#58a6ff' }}>Prem/Disc</strong> — the fund's market price versus its NAV (negative = trading at a discount to asset value). Shown alongside TEY so you can see whether a high yield also comes with the chance to buy the portfolio below its value.
          </TabInfo>
        </h2>
        <p style={{ color: '#8b949e', fontSize: 12, margin: 0 }}>
          Municipal distributions are federally tax-exempt. TEY = what taxable yield matches your after-tax muni return.
        </p>
      </div>

      {/* Controls */}
      <div style={{ display: 'flex', gap: 24, alignItems: 'center', marginBottom: 24, flexWrap: 'wrap' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <span style={{ color: '#8b949e', fontSize: 12 }}>Federal bracket:</span>
          <select
            value={fedRate}
            onChange={e => setFedRate(parseFloat(e.target.value))}
            style={{
              background: '#161b22', border: '1px solid #30363d', color: '#e6edf3',
              fontFamily: mono, fontSize: 12, padding: '5px 10px', borderRadius: 6, cursor: 'pointer',
            }}
          >
            {BRACKETS.map(b => (
              <option key={b.value} value={b.value}>{b.label}</option>
            ))}
          </select>
        </div>

        <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer', color: '#8b949e', fontSize: 12 }}>
          <input
            type="checkbox"
            checked={applyState}
            onChange={e => setApplyState(e.target.checked)}
            style={{ cursor: 'pointer', accentColor: '#58a6ff' }}
          />
          Apply home-state exemption
        </label>
      </div>

      {/* Table */}
      {loading ? (
        <div style={{ color: '#8b949e', fontSize: 12 }}>Loading...</div>
      ) : (
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
            <thead>
              <tr style={{ borderBottom: '1px solid #21262d' }}>
                {['Ticker', 'Fund', 'State', 'Manager', 'Dist Rate', 'Fed TEY', 'State TEY', 'Prem/Disc'].map(h => (
                  <th key={h} style={{ textAlign: 'left', padding: '8px 12px', color: '#8b949e', fontWeight: 600, letterSpacing: '0.06em', whiteSpace: 'nowrap' }}>
                    {h.toUpperCase()}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {sorted.map((f, i) => {
                const stateRate = applyState ? (STATE_RATES[f.state] || 0) : 0
                const fedTEY = calcTEY(f.distribution_rate_pct, fedRate, 0)
                const stateTEY = calcTEY(f.distribution_rate_pct, fedRate, stateRate)
                return (
                  <tr
                    key={f.ticker}
                    style={{ borderBottom: '1px solid #161b22', background: i % 2 === 0 ? 'transparent' : '#0d1117' }}
                  >
                    <td style={{ padding: '10px 12px', color: '#58a6ff', fontWeight: 700 }}>{f.ticker}</td>
                    <td style={{ padding: '10px 12px', color: '#e6edf3', maxWidth: 260 }}>{f.name}</td>
                    <td style={{ padding: '10px 12px', color: '#8b949e' }}>{f.state}</td>
                    <td style={{ padding: '10px 12px', color: '#8b949e' }}>{f.manager}</td>
                    <td style={{ padding: '10px 12px', color: '#e6edf3' }}>{fmtPct(f.distribution_rate_pct)}</td>
                    <td style={{ padding: '10px 12px', color: fedTEY != null ? '#3fb950' : '#8b949e', fontWeight: 600 }}>
                      {fmtPct(fedTEY)}
                    </td>
                    <td style={{ padding: '10px 12px', color: stateTEY != null ? '#58a6ff' : '#8b949e', fontWeight: 600 }}>
                      {applyState ? fmtPct(stateTEY) : '—'}
                    </td>
                    <td style={{ padding: '10px 12px', color: f.discount_pct == null ? '#8b949e' : f.discount_pct < 0 ? '#3fb950' : '#f85149' }}>
                      {f.discount_pct != null ? (f.discount_pct >= 0 ? '+' : '') + f.discount_pct.toFixed(2) + '%' : '—'}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      <div style={{ marginTop: 20, color: '#8b949e', fontSize: 11, lineHeight: 1.6 }}>
        State rates used: CA 13.3% · NY 10.9% · NJ 10.75% · VA 5.75% · PA 3.07% · MA 5.0%
        <br />
        Prem/Disc = market price vs NAV (negative = discount). Context for whether the yield is paired with a cheap entry point.
        <br />
        State TEY assumes you are a resident of the fund's home state and exempt from that state's income tax on distributions.
      </div>
    </div>
  )
}
