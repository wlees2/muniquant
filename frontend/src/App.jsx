import { Routes, Route, Navigate } from 'react-router-dom'
import { AuthProvider, useAuth } from './contexts/AuthContext.jsx'
import { ChatProvider } from './contexts/ChatContext.jsx'
import ProtectedRoute from './components/ProtectedRoute.jsx'
import Layout from './components/Layout.jsx'
import Login from './pages/Login.jsx'
import Dashboard from './pages/Dashboard.jsx'
import Admin from './pages/Admin.jsx'
import Architecture from './pages/Architecture.jsx'
import TEY from './pages/TEY.jsx'
import FundFlow from './pages/FundFlow.jsx'
import Returns from './pages/Returns.jsx'
import DistSustainability from './pages/DistSustainability.jsx'
import Chat from './pages/Chat.jsx'

function ChatPage() {
  const { isDemo } = useAuth()
  return isDemo ? <Navigate to="/" replace /> : <Layout><Chat /></Layout>
}

export default function App() {
  return (
    <AuthProvider>
      {/* Chat state lives above the routes so the conversation survives tab
          navigation and is shared by the drawer and the full-page view. */}
      <ChatProvider>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route element={<ProtectedRoute />}>
          <Route path="/" element={<Layout><Dashboard /></Layout>} />
          <Route path="/tey" element={<Layout><TEY /></Layout>} />
          <Route path="/fund-flow" element={<Layout><FundFlow /></Layout>} />
          <Route path="/returns" element={<Layout><Returns /></Layout>} />
          <Route path="/distribution" element={<Layout><DistSustainability /></Layout>} />
          <Route path="/chat" element={<ChatPage />} />
          <Route path="/architecture" element={<Architecture />} />
          <Route path="/admin" element={<Layout><Admin /></Layout>} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      </ChatProvider>
    </AuthProvider>
  )
}
