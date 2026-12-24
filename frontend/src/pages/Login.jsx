import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext.jsx'

const mono = "'SF Mono','Fira Code','Cascadia Code',ui-monospace,monospace"

export default function Login() {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const navigate = useNavigate()
  const { refresh } = useAuth()
  const [demoOffered, setDemoOffered] = useState(false)

  useEffect(() => {
    fetch('/api/v1/auth/options')
      .then(r => r.ok ? r.json() : {})
      .then(options => setDemoOffered(options.demo === true))
      .catch(() => {})
  }, [])

  async function viewDemo() {
    setError('')
    const res = await fetch('/api/v1/auth/demo', { method: 'POST' }).catch(() => null)
    if (!res?.ok) return setError('The demo is not available right now')
    await refresh()
    navigate('/')
  }

  async function handleSubmit(e) {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      const res = await fetch('/api/v1/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: new URLSearchParams({ username, password }),
      })
      if (res.ok) {
        await refresh()
        navigate('/')
      } else {
        const data = await res.json().catch(() => ({}))
        setError(data.detail || 'Login failed')
      }
    } catch {
      setError('Network error — is the server running?')
    }
    setLoading(false)
  }

  return (
    <div style={{
      fontFamily: mono, background: '#0d1117', color: '#e6edf3',
      minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center',
    }}>
      <div style={{
        width: '100%', maxWidth: 360, padding: 40,
        background: '#161b22', border: '1px solid #21262d', borderRadius: 10,
      }}>
        <div style={{ fontSize: 16, fontWeight: 700, letterSpacing: '0.12em', color: '#58a6ff', textAlign: 'center', marginBottom: 6 }}>
          MUNIQUANT
        </div>
        <div style={{ fontSize: 11, color: '#8b949e', textAlign: 'center', letterSpacing: '0.06em', marginBottom: 36 }}>
          CEF Dislocation Monitor
        </div>

        <form onSubmit={handleSubmit}>
          <div style={{ marginBottom: 16 }}>
            <label style={labelStyle}>Username</label>
            <input
              type="text"
              value={username}
              onChange={e => setUsername(e.target.value)}
              autoComplete="username"
              autoFocus
              style={inputStyle}
              onFocus={e => e.target.style.borderColor = '#58a6ff'}
              onBlur={e => e.target.style.borderColor = '#30363d'}
            />
          </div>
          <div style={{ marginBottom: 16 }}>
            <label style={labelStyle}>Password</label>
            <input
              type="password"
              value={password}
              onChange={e => setPassword(e.target.value)}
              autoComplete="current-password"
              style={inputStyle}
              onFocus={e => e.target.style.borderColor = '#58a6ff'}
              onBlur={e => e.target.style.borderColor = '#30363d'}
            />
          </div>
          <div style={{ fontSize: 12, color: '#f85149', minHeight: 18, marginBottom: 12, textAlign: 'center' }}>
            {error}
          </div>
          <button
            type="submit"
            disabled={loading}
            style={{
              width: '100%', padding: 10,
              background: loading ? '#21262d' : '#238636',
              border: `1px solid ${loading ? '#30363d' : '#2ea043'}`,
              borderRadius: 6, color: loading ? '#8b949e' : '#fff',
              fontFamily: 'inherit', fontSize: 13, fontWeight: 600,
              cursor: loading ? 'default' : 'pointer', letterSpacing: '0.04em',
            }}
          >
            {loading ? 'Signing in…' : 'Sign In'}
          </button>
        </form>

        {demoOffered && (
          <>
            <button type="button" onClick={viewDemo} style={demoBtn}>View Demo</button>
            <div style={{ fontSize: 11, color: '#8b949e', textAlign: 'center', marginTop: 8 }}>
              Live data, read-only, no account needed
            </div>
          </>
        )}
      </div>
    </div>
  )
}

const demoBtn = {
  width: '100%', padding: 10, marginTop: 12, background: 'none',
  border: '1px solid #58a6ff', borderRadius: 6, color: '#58a6ff',
  fontFamily: 'inherit', fontSize: 13, fontWeight: 600, cursor: 'pointer', letterSpacing: '0.04em',
}

const labelStyle = {
  display: 'block', fontSize: 11, color: '#8b949e',
  textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 6,
}

const inputStyle = {
  width: '100%', padding: '9px 12px', background: '#0d1117',
  border: '1px solid #30363d', borderRadius: 6, color: '#e6edf3',
  fontFamily: 'inherit', fontSize: 13, outline: 'none',
  boxSizing: 'border-box', transition: 'border-color 0.15s',
}
