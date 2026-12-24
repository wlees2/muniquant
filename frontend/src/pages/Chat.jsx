import ChatPanel from '../components/ChatPanel.jsx'
import TabInfo from '../components/TabInfo.jsx'
import { useChat, usePageContext } from '../contexts/ChatContext.jsx'

const STARTERS = [
  'What looks mispriced right now?',
  "Explain the latest alert and whether it's confirmed",
  "Which fund's distribution looks least sustainable?",
]

/**
 * Full-page view of the same conversation the drawer uses — for longer research
 * threads where the 400px drawer gets cramped.
 */
export default function Chat() {
  usePageContext('chat')
  const { messages, reset } = useChat()

  return (
    <main style={{
      maxWidth: 860, margin: '0 auto', padding: 24,
      display: 'flex', flexDirection: 'column', height: 'calc(100vh - 63px)', boxSizing: 'border-box',
    }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 16 }}>
        <span style={{ fontSize: 13, fontWeight: 700, letterSpacing: '0.1em', color: '#e6edf3' }}>
          AI ANALYST
        </span>
        <TabInfo>
          <strong style={{ color: '#e6edf3' }}>AI Analyst</strong> answers questions about the platform's live data — z-scores, fair-value residuals, alerts, distribution health, flow, and returns — using the same methodology as the dashboards.<br /><br />
          The same conversation is available from every tab via <strong style={{ color: '#58a6ff' }}>Ask AI</strong> in the bottom-right corner, where it also knows which tab and fund you're looking at. This page is the roomier view of that same thread.<br /><br />
          It has <strong style={{ color: '#58a6ff' }}>read-only</strong> access: it can look up data but cannot acknowledge alerts or change anything. Conversations are not saved — refreshing clears them.<br /><br />
          Responses are platform analytics, not investment advice.
        </TabInfo>
        {messages.length > 0 && (
          <button onClick={reset} style={clearBtn} title="Clear conversation">Clear</button>
        )}
      </div>

      <ChatPanel starters={STARTERS} />
    </main>
  )
}

const clearBtn = {
  background: 'none', border: '1px solid #30363d', color: '#8b949e',
  borderRadius: 4, padding: '3px 10px', fontSize: 10, cursor: 'pointer',
  fontFamily: 'inherit', marginLeft: 'auto',
}
