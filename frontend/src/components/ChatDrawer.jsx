import { Link, useLocation } from 'react-router-dom'
import { useChat } from '../contexts/ChatContext.jsx'
import ChatPanel from './ChatPanel.jsx'

const mono = "'SF Mono','Fira Code','Cascadia Code',ui-monospace,monospace"

// Tab-aware openers so the first question is one click from whatever is on screen
const STARTERS = {
  '/': ['What looks mispriced right now?', 'Which alerts should I care about?'],
  '/tey': ['Which fund has the best after-tax yield?', 'Is any premium earned by its TEY?'],
  '/fund-flow': ['Any unusual volume today?', 'Is flow confirming a discount move?'],
  '/returns': ['Which moves were NAV vs sentiment?', 'What lagged over 3 months?'],
  '/distribution': ['Whose payout looks least sustainable?', 'Who is most leveraged?'],
}
const DEFAULT_STARTERS = ['What looks mispriced right now?', 'Which alerts should I care about?']

export default function ChatDrawer() {
  const { open, setOpen, messages, streaming, reset } = useChat()
  const { pathname } = useLocation()

  // The full-page view owns the conversation there; no floating drawer on top of it
  if (pathname === '/chat') return null

  if (!open) {
    return (
      <button onClick={() => setOpen(true)} style={fab} title="Ask the AI analyst">
        {streaming ? '▊ Ask AI' : '✦ Ask AI'}
      </button>
    )
  }

  return (
    <aside style={drawer}>
      <div style={header}>
        <span style={{ fontSize: 12, fontWeight: 700, letterSpacing: '0.1em', color: '#58a6ff' }}>
          AI ANALYST
        </span>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          {messages.length > 0 && (
            <button onClick={reset} style={iconBtn} title="Clear conversation">Clear</button>
          )}
          <Link to="/chat" style={{ ...iconBtn, textDecoration: 'none' }} title="Open full page">
            Expand
          </Link>
          <button onClick={() => setOpen(false)} style={iconBtn} title="Close">✕</button>
        </div>
      </div>
      <div style={body}>
        <ChatPanel starters={STARTERS[pathname] || DEFAULT_STARTERS} compact />
      </div>
    </aside>
  )
}

const fab = {
  position: 'fixed', right: 20, bottom: 20, zIndex: 40,
  background: '#1f6feb', color: '#fff', border: 'none', borderRadius: 20,
  padding: '10px 18px', fontSize: 12, fontFamily: mono, cursor: 'pointer',
  boxShadow: '0 4px 16px rgba(0,0,0,0.45)', letterSpacing: '0.04em',
}

const drawer = {
  position: 'fixed', top: 63, right: 0, bottom: 0, width: 400, maxWidth: '100vw',
  zIndex: 40, background: '#0d1117', borderLeft: '1px solid #30363d',
  display: 'flex', flexDirection: 'column', boxShadow: '-8px 0 24px rgba(0,0,0,0.4)',
  fontFamily: mono,
}

const header = {
  display: 'flex', justifyContent: 'space-between', alignItems: 'center',
  padding: '12px 14px', borderBottom: '1px solid #21262d', background: '#161b22',
  flexShrink: 0,
}

const body = {
  flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column',
  padding: '12px 14px', boxSizing: 'border-box',
}

const iconBtn = {
  background: 'none', border: '1px solid #30363d', color: '#8b949e',
  borderRadius: 4, padding: '3px 8px', fontSize: 10, fontFamily: mono, cursor: 'pointer',
}
