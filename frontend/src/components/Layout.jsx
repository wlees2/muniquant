import { Link } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext.jsx'
import ChatDrawer from './ChatDrawer.jsx'

const mono = "'SF Mono','Fira Code','Cascadia Code',ui-monospace,monospace"

export default function Layout({ children }) {
  const { isAdmin, isDemo, logout } = useAuth()

  return (
    <div style={{ fontFamily: mono, background: '#0d1117', color: '#e6edf3', minHeight: '100vh' }}>
      <header style={{
        display: 'flex', justifyContent: 'space-between', alignItems: 'center',
        padding: '14px 24px', background: '#161b22', borderBottom: '1px solid #21262d',
        position: 'sticky', top: 0, zIndex: 10,
      }}>
        <Link to="/" style={{ textDecoration: 'none' }}>
          <span style={{ fontSize: 15, fontWeight: 700, letterSpacing: '0.12em', color: '#58a6ff' }}>
            MUNIQUANT
          </span>
          <span style={{ color: '#8b949e', fontWeight: 400, fontSize: 12, marginLeft: 10, letterSpacing: '0.04em' }}>
            CEF Dislocation Monitor
          </span>
        </Link>
        <div style={{ display: 'flex', gap: 14, alignItems: 'center' }}>
          <Link to="/tey" style={navLink}>TEY</Link>
          <Link to="/fund-flow" style={navLink}>Trading Flow</Link>
          <Link to="/returns" style={navLink}>Returns</Link>
          <Link to="/distribution" style={navLink}>Distribution</Link>
          {!isDemo && <Link to="/chat" style={{ ...navLink, color: '#58a6ff', borderColor: '#1f4a6e' }}>AI Analyst</Link>}
          <Link to="/architecture" style={navLink}>Architecture</Link>
          {isAdmin && <Link to="/admin" style={navLink}>Admin</Link>}
          <button style={signOutBtn} onClick={logout}>{isDemo ? 'Exit Demo' : 'Sign Out'}</button>
        </div>
      </header>
      {isDemo && (
        <div style={{ padding: '8px 24px', background: '#1c2333', borderBottom: '1px solid #21262d', fontSize: 12, color: '#8b949e' }}>
          Read-only demo with live data. The AI Analyst needs a login.
        </div>
      )}
      {children}
      {!isDemo && <ChatDrawer />}
    </div>
  )
}

const navLink = {
  color: '#8b949e', fontSize: 12, border: '1px solid #30363d',
  padding: '5px 12px', borderRadius: 6, textDecoration: 'none',
}

const signOutBtn = {
  background: 'none', border: '1px solid #30363d', color: '#8b949e',
  padding: '5px 14px', borderRadius: 6, cursor: 'pointer', fontSize: 12,
  fontFamily: 'inherit',
}
