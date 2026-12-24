import { useState } from 'react'

const mono = "'SF Mono','Fira Code','Cascadia Code',ui-monospace,monospace"

export default function TabInfo({ children }) {
  const [open, setOpen] = useState(false)
  return (
    <div style={{ display: 'inline-block', verticalAlign: 'middle' }}>
      <button
        onClick={() => setOpen(o => !o)}
        title={open ? 'Hide explanation' : 'What does this show?'}
        style={{
          background: open ? '#1f2937' : 'none',
          border: '1px solid #30363d',
          color: open ? '#58a6ff' : '#8b949e',
          borderRadius: 4,
          padding: '1px 7px',
          fontSize: 11,
          fontFamily: mono,
          cursor: 'pointer',
          lineHeight: '18px',
          marginLeft: 10,
          letterSpacing: '0.04em',
        }}
      >
        ?
      </button>
      {open && (
        <div style={{
          position: 'absolute',
          zIndex: 100,
          marginTop: 6,
          background: '#161b22',
          border: '1px solid #30363d',
          borderRadius: 8,
          padding: '14px 18px',
          maxWidth: 520,
          fontSize: 12,
          lineHeight: 1.7,
          color: '#c9d1d9',
          boxShadow: '0 8px 32px rgba(0,0,0,0.5)',
          fontFamily: mono,
        }}>
          {children}
        </div>
      )}
    </div>
  )
}
