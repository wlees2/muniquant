import { useEffect, useRef, useState } from 'react'
import { useChat } from '../contexts/ChatContext.jsx'

const mono = "'SF Mono','Fira Code','Cascadia Code',ui-monospace,monospace"

// The model writes light markdown (**bold**, ### headings). Render just those
// two inline rather than pulling in a markdown dependency — anything else is
// left as literal text, which reads fine in a mono chat bubble.
function renderText(text) {
  return text.split('\n').map((line, li) => {
    const heading = line.match(/^#{1,6}\s+(.*)$/)
    const body = heading ? heading[1] : line
    const parts = body.split(/(\*\*[^*]+\*\*)/g).map((chunk, ci) =>
      chunk.startsWith('**') && chunk.endsWith('**') && chunk.length > 4
        ? <strong key={ci} style={{ color: '#e6edf3' }}>{chunk.slice(2, -2)}</strong>
        : chunk
    )
    return (
      <span key={li} style={heading ? { fontWeight: 700, color: '#58a6ff' } : undefined}>
        {parts}{'\n'}
      </span>
    )
  })
}

/**
 * Message list + input. Used by both the slide-out drawer and the full-page
 * view, reading one shared conversation from ChatContext.
 */
export default function ChatPanel({ starters = [], compact = false }) {
  const { messages, streaming, status, send } = useChat()
  const [input, setInput] = useState('')
  const scrollRef = useRef(null)

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' })
  }, [messages, status])

  const submit = (e) => {
    e.preventDefault()
    const text = input
    setInput('')
    send(text)
  }

  const fontSize = compact ? 12 : 13

  return (
    <>
      <div ref={scrollRef} style={{
        flex: 1, overflowY: 'auto', display: 'flex', flexDirection: 'column',
        gap: 10, paddingRight: 4, paddingBottom: 10, minHeight: 0,
      }}>
        {messages.length === 0 && (
          <div style={{ margin: 'auto', textAlign: 'center', padding: '0 8px' }}>
            <div style={{ color: '#8b949e', fontSize: fontSize - 1, marginBottom: 14 }}>
              Ask about what you're looking at.
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8, alignItems: 'stretch' }}>
              {starters.map(q => (
                <button
                  key={q}
                  onClick={() => send(q)}
                  style={{ ...starterBtn, fontSize: fontSize - 1 }}
                >
                  {q}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((m, i) => (
          <div key={i} style={{
            alignSelf: m.role === 'user' ? 'flex-end' : 'flex-start',
            maxWidth: compact ? '95%' : '85%',
          }}>
            {m.role === 'assistant' && m.tools?.length > 0 && (
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 6 }}>
                {m.tools.map(label => <span key={label} style={toolChip}>{label}</span>)}
              </div>
            )}
            {(m.content || m.role === 'user') && (
              <div style={{
                ...(m.role === 'user' ? userBubble : assistantBubble),
                fontSize,
              }}>
                {m.role === 'assistant' ? renderText(m.content) : m.content}
                {m.role === 'assistant' && streaming && i === messages.length - 1 && (
                  <span style={{ color: '#58a6ff' }}>▊</span>
                )}
              </div>
            )}
            {m.error && <div style={errorNote}>{m.error}</div>}
          </div>
        ))}

        {status && (
          <div style={{ color: '#8b949e', fontSize: fontSize - 1, fontStyle: 'italic' }}>{status}</div>
        )}
      </div>

      <form onSubmit={submit} style={{
        display: 'flex', gap: 8, paddingTop: 12, borderTop: '1px solid #21262d', flexShrink: 0,
      }}>
        <input
          value={input}
          onChange={e => setInput(e.target.value)}
          placeholder={streaming ? 'Answering…' : 'Ask about this tab…'}
          disabled={streaming}
          style={{
            flex: 1, minWidth: 0, background: '#0d1117', border: '1px solid #30363d',
            borderRadius: 6, padding: '9px 12px', color: '#e6edf3',
            fontSize, fontFamily: mono, outline: 'none',
          }}
        />
        <button
          type="submit"
          disabled={streaming || !input.trim()}
          style={{
            background: streaming || !input.trim() ? '#21262d' : '#1f6feb',
            color: streaming || !input.trim() ? '#8b949e' : '#fff',
            border: 'none', borderRadius: 6, padding: compact ? '9px 14px' : '9px 20px',
            fontSize, fontFamily: mono, cursor: streaming ? 'default' : 'pointer', flexShrink: 0,
          }}
        >
          Send
        </button>
      </form>
    </>
  )
}

const userBubble = {
  background: '#1f2937', border: '1px solid #30363d', borderRadius: 8,
  padding: '9px 12px', lineHeight: 1.7, whiteSpace: 'pre-wrap',
}

const assistantBubble = {
  background: '#161b22', border: '1px solid #21262d', borderRadius: 8,
  padding: '9px 12px', lineHeight: 1.7, whiteSpace: 'pre-wrap',
}

const toolChip = {
  background: '#0d2436', color: '#58a6ff', border: '1px solid #1f4a6e',
  borderRadius: 4, padding: '1px 8px', fontSize: 10, fontWeight: 600, letterSpacing: '0.05em',
}

const errorNote = { color: '#f85149', fontSize: 12, marginTop: 6 }

const starterBtn = {
  background: '#161b22', border: '1px solid #30363d', color: '#c9d1d9',
  borderRadius: 6, padding: '8px 12px', fontFamily: mono, cursor: 'pointer',
  textAlign: 'left', lineHeight: 1.5,
}
