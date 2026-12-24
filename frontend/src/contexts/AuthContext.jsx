import { createContext, useContext, useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [isLoading, setIsLoading] = useState(true)
  const navigate = useNavigate()

  useEffect(() => {
    fetch('/api/v1/auth/me')
      .then(r => r.ok ? r.json() : null)
      .then(data => { setUser(data); setIsLoading(false) })
      .catch(() => setIsLoading(false))
  }, [])

  async function refresh() {
    setIsLoading(true)
    try {
      const r = await fetch('/api/v1/auth/me')
      setUser(r.ok ? await r.json() : null)
    } catch {
      setUser(null)
    }
    setIsLoading(false)
  }

  async function logout() {
    await fetch('/api/v1/auth/logout', { method: 'POST' })
    setUser(null)
    navigate('/login')
  }

  return (
    <AuthContext.Provider value={{ user, isAdmin: user?.is_admin ?? false, isDemo: user?.is_demo ?? false, isLoading, refresh, logout }}>
      {children}
    </AuthContext.Provider>
  )
}

export const useAuth = () => useContext(AuthContext)
