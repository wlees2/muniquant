import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext.jsx'

export default function Admin() {
  const [users, setUsers] = useState([])
  const [currentUserId, setCurrentUserId] = useState(null)
  const [newUsername, setNewUsername] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [newIsAdmin, setNewIsAdmin] = useState(false)
  const [feedback, setFeedback] = useState({ msg: '', ok: true })
  const [copyHint, setCopyHint] = useState(null)
  const [adding, setAdding] = useState(false)
  const navigate = useNavigate()
  const { user } = useAuth()

  async function apiFetch(url, opts = {}) {
    const res = await fetch(url, opts)
    if (res.status === 401) { navigate('/login'); return null }
    if (res.status === 403) { navigate('/'); return null }
    return res
  }

  async function loadUsers() {
    const res = await apiFetch('/api/v1/admin/users')
    if (!res) return
    const list = await res.json()
    setUsers(list)
    if (user) {
      const me = list.find(u => u.username === user.username)
      if (me) setCurrentUserId(me.id)
    }
  }

  async function setActive(id, active) {
    const action = active ? 'enable' : 'disable'
    const res = await apiFetch(`/api/v1/admin/users/${id}/${action}`, { method: 'POST' })
    if (res) loadUsers()
  }

  function genPassword() {
    const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789!@#'
    const pwd = Array.from({ length: 14 }, () => chars[Math.floor(Math.random() * chars.length)]).join('')
    setNewPassword(pwd)
  }

  async function handleAdd(e) {
    e.preventDefault()
    setFeedback({ msg: '', ok: true })
    setCopyHint(null)
    if (!newUsername.trim() || !newPassword) {
      setFeedback({ msg: 'Username and password are required.', ok: false })
      return
    }
    setAdding(true)
    const res = await apiFetch('/api/v1/admin/users', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: newUsername.trim(), password: newPassword, is_admin: newIsAdmin }),
    })
    setAdding(false)
    if (!res) return
    if (res.ok) {
      setFeedback({ msg: `User '${newUsername.trim()}' created.`, ok: true })
      setCopyHint({ username: newUsername.trim(), password: newPassword })
      setNewUsername('')
      setNewPassword('')
      setNewIsAdmin(false)
      loadUsers()
    } else {
      const data = await res.json().catch(() => ({}))
      setFeedback({ msg: data.detail || 'Failed to create user.', ok: false })
    }
  }

  function copyCredentials() {
    const text = `URL: ${window.location.origin}\nUsername: ${copyHint.username}\nPassword: ${copyHint.password}`
    navigator.clipboard.writeText(text)
  }

  useEffect(() => { loadUsers() }, [])

  return (
    <main style={{ maxWidth: 900, margin: '0 auto', padding: '32px 24px', display: 'flex', flexDirection: 'column', gap: 24 }}>
      <div style={panel}>
        <div style={panelTitle}>Users</div>
        <table style={{ width: '100%', borderCollapse: 'collapse' }}>
          <thead>
            <tr>
              {['Username', 'Role', 'Status', 'Created', ''].map(h => (
                <th key={h} style={th}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {!users.length
              ? <tr><td colSpan={5}><div style={emptyMsg}>No users yet.</div></td></tr>
              : users.map(u => (
                <tr key={u.id} style={{ opacity: u.is_active ? 1 : 0.45 }}>
                  <td style={td}><strong>{u.username}</strong></td>
                  <td style={td}>
                    {u.is_admin
                      ? <span style={{ ...badge, background: 'rgba(88,166,255,0.15)', color: '#58a6ff' }}>Admin</span>
                      : <span style={{ ...badge, background: 'rgba(139,148,158,0.1)', color: '#8b949e' }}>Viewer</span>}
                  </td>
                  <td style={td}>
                    {u.is_active
                      ? <span style={{ ...badge, background: 'rgba(63,185,80,0.15)', color: '#3fb950' }}>Active</span>
                      : <span style={{ ...badge, background: 'rgba(139,148,158,0.1)', color: '#8b949e' }}>Disabled</span>}
                  </td>
                  <td style={{ ...td, color: '#8b949e' }}>{u.created_at}</td>
                  <td style={{ ...td, textAlign: 'right' }}>
                    {u.id !== currentUserId
                      ? u.is_active
                        ? <button style={{ ...actionBtn, color: '#f85149' }} onClick={() => setActive(u.id, false)}>Disable</button>
                        : <button style={actionBtn} onClick={() => setActive(u.id, true)}>Enable</button>
                      : <span style={{ color: '#8b949e', fontSize: 11 }}>you</span>}
                  </td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>

      <div style={panel}>
        <div style={panelTitle}>Add User</div>
        <form onSubmit={handleAdd}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr auto', gap: 12, alignItems: 'end' }}>
            <div>
              <label style={fieldLabel}>Username</label>
              <input type="text" value={newUsername} onChange={e => setNewUsername(e.target.value)}
                placeholder="e.g. john" autoComplete="off" style={fieldInput} />
            </div>
            <div>
              <label style={fieldLabel}>Password</label>
              <div style={{ display: 'flex', gap: 6 }}>
                <input type="text" value={newPassword} onChange={e => setNewPassword(e.target.value)}
                  placeholder="or generate →" autoComplete="off"
                  style={{ ...fieldInput, flex: 1, minWidth: 0 }} />
                <button type="button" onClick={genPassword} style={genBtn}>Generate</button>
              </div>
            </div>
            <button type="submit" disabled={adding} style={submitBtn}>
              {adding ? 'Adding…' : 'Add User'}
            </button>
          </div>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 14, color: '#8b949e', fontSize: 12, cursor: 'pointer' }}>
            <input type="checkbox" checked={newIsAdmin} onChange={e => setNewIsAdmin(e.target.checked)}
              style={{ width: 14, height: 14, accentColor: '#58a6ff' }} />
            Grant admin access (can manage users)
          </label>
          {feedback.msg && (
            <div style={{ marginTop: 12, fontSize: 12, color: feedback.ok ? '#3fb950' : '#f85149' }}>
              {feedback.msg}
            </div>
          )}
          {copyHint && (
            <div style={{ background: '#1c2333', border: '1px solid #30363d', borderRadius: 6, padding: '10px 14px', marginTop: 12, fontSize: 12 }}>
              Share these credentials: &nbsp;
              <strong style={{ color: '#58a6ff' }}>{copyHint.username}</strong> / <strong style={{ color: '#58a6ff' }}>{copyHint.password}</strong>
              <button type="button" onClick={copyCredentials} style={{ ...actionBtn, marginLeft: 8 }}>Copy</button>
            </div>
          )}
        </form>
      </div>
    </main>
  )
}

const panel = { background: '#161b22', border: '1px solid #21262d', borderRadius: 8, padding: 24 }
const panelTitle = { fontSize: 11, fontWeight: 600, color: '#8b949e', textTransform: 'uppercase', letterSpacing: '0.1em', marginBottom: 20 }
const th = { textAlign: 'left', padding: '6px 12px', borderBottom: '1px solid #21262d', color: '#8b949e', fontSize: 10, textTransform: 'uppercase', letterSpacing: '0.08em' }
const td = { padding: '11px 12px', borderBottom: '1px solid #21262d', verticalAlign: 'middle' }
const badge = { display: 'inline-block', fontSize: 10, padding: '2px 8px', borderRadius: 10, fontWeight: 600 }
const actionBtn = { background: 'none', border: '1px solid #30363d', color: '#8b949e', padding: '3px 10px', borderRadius: 4, cursor: 'pointer', fontSize: 11, fontFamily: 'inherit', marginLeft: 6 }
const fieldLabel = { display: 'block', fontSize: 10, color: '#8b949e', textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 6 }
const fieldInput = { width: '100%', padding: '8px 10px', background: '#0d1117', border: '1px solid #30363d', borderRadius: 6, color: '#e6edf3', fontFamily: 'inherit', fontSize: 13, outline: 'none', boxSizing: 'border-box' }
const genBtn = { background: 'none', border: '1px solid #30363d', color: '#8b949e', padding: '8px 10px', borderRadius: 6, cursor: 'pointer', fontSize: 11, fontFamily: 'inherit', whiteSpace: 'nowrap', flexShrink: 0 }
const submitBtn = { background: '#238636', border: '1px solid #2ea043', color: '#fff', padding: '9px 20px', borderRadius: 6, cursor: 'pointer', fontSize: 13, fontFamily: 'inherit', whiteSpace: 'nowrap', alignSelf: 'end' }
const emptyMsg = { color: '#8b949e', padding: '24px 0', textAlign: 'center', fontSize: 12 }
