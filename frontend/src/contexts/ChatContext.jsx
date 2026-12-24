import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'

const MAX_HISTORY = 40

const ChatContext = createContext(null)

/**
 * Holds the conversation above the router so it survives tab navigation and is
 * shared by the drawer and the full-page view. Pages register what the user is
 * looking at via setPageContext so bare references ("why is this one rich?")
 * resolve server-side.
 */
export function ChatProvider({ children }) {
  const navigate = useNavigate()
  const [messages, setMessages] = useState([])
  const [streaming, setStreaming] = useState(false)
  const [status, setStatus] = useState(null)
  const [open, setOpen] = useState(false)
  // Ref, not state: pages set this on every render/selection change and it must
  // not retrigger renders or go stale inside send().
  const pageContext = useRef({ tab: null, ticker: null })

  const setPageContext = useCallback((ctx) => {
    pageContext.current = ctx
  }, [])

  const reset = useCallback(() => {
    setMessages([])
    setStatus(null)
  }, [])

  const send = useCallback(async (text) => {
    const question = (text || '').trim()
    if (!question || streaming) return
    setStatus(null)

    const history = [...messages, { role: 'user', content: question }]
    setMessages([...history, { role: 'assistant', content: '', tools: [] }])
    setStreaming(true)

    const patch = (fn) => setMessages(prev => {
      const next = [...prev]
      next[next.length - 1] = fn(next[next.length - 1])
      return next
    })

    try {
      const res = await fetch('/api/v1/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          messages: history
            .slice(-MAX_HISTORY)
            .filter(m => m.content)
            .map(({ role, content }) => ({ role, content })),
          context: pageContext.current,
        }),
      })

      if (res.status === 401) { navigate('/login'); return }
      if (res.status === 429 || res.status === 503) {
        const detail = (await res.json().catch(() => null))?.detail
        patch(m => ({ ...m, error: detail || 'Unavailable right now — try again shortly.' }))
        return
      }
      if (!res.ok || !res.body) {
        patch(m => ({ ...m, error: `Request failed (${res.status}).` }))
        return
      }

      const reader = res.body.getReader()
      const dec = new TextDecoder()
      let buf = ''
      for (;;) {
        const { done, value } = await reader.read()
        if (done) break
        buf += dec.decode(value, { stream: true })
        const lines = buf.split('\n')
        buf = lines.pop()
        for (const line of lines) {
          if (!line.trim()) continue
          let evt
          try { evt = JSON.parse(line) } catch { continue }
          if (evt.type === 'text') {
            setStatus(null)
            patch(m => ({ ...m, content: m.content + evt.delta }))
          } else if (evt.type === 'tool') {
            setStatus(null)
            patch(m => ({
              ...m,
              tools: m.tools.includes(evt.label) ? m.tools : [...m.tools, evt.label],
            }))
          } else if (evt.type === 'status') {
            setStatus(evt.text)
          } else if (evt.type === 'error') {
            patch(m => ({ ...m, error: evt.message }))
          }
        }
      }
    } catch {
      patch(m => ({ ...m, error: 'Connection lost — please try again.' }))
    } finally {
      setStreaming(false)
      setStatus(null)
    }
  }, [messages, streaming, navigate])

  const value = useMemo(() => ({
    messages, streaming, status, open,
    setOpen, send, reset, setPageContext,
  }), [messages, streaming, status, open, send, reset, setPageContext])

  return <ChatContext.Provider value={value}>{children}</ChatContext.Provider>
}

export function useChat() {
  const ctx = useContext(ChatContext)
  if (!ctx) throw new Error('useChat must be used inside ChatProvider')
  return ctx
}

/** Register the current tab (and optionally selected fund) with the assistant. */
export function usePageContext(tab, ticker = null) {
  const { setPageContext } = useChat()
  useEffect(() => {
    setPageContext({ tab, ticker })
  }, [tab, ticker, setPageContext])
}
