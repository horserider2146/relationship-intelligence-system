import { BrowserRouter, Routes, Route, NavLink, useNavigate } from 'react-router-dom'
import { useState, useEffect } from 'react'
import Dashboard from './pages/Dashboard'
import Contacts from './pages/Contacts'
import ContactDetail from './pages/ContactDetail'
import Proposals from './pages/Proposals'
import Insights from './pages/Insights'
import { api } from './utils/api'
import { Activity, Users, Lightbulb, CheckSquare, Zap, AlertCircle } from 'lucide-react'
import './app.css'

function Nav({ pendingCount }) {
  const links = [
    { to: '/', label: 'Dashboard', icon: Activity },
    { to: '/contacts', label: 'Contacts', icon: Users },
    { to: '/proposals', label: 'Proposals', icon: CheckSquare, badge: pendingCount },
    { to: '/insights', label: 'Insights', icon: Lightbulb },
  ]
  return (
    <nav className="sidebar">
      <div className="sidebar-logo">
        <Zap size={20} />
        <span>RelIntel</span>
      </div>
      <ul>
        {links.map(({ to, label, icon: Icon, badge }) => (
          <li key={to}>
            <NavLink to={to} end={to === '/'} className={({ isActive }) => isActive ? 'active' : ''}>
              <Icon size={16} />
              <span>{label}</span>
              {badge > 0 && <em className="badge">{badge}</em>}
            </NavLink>
          </li>
        ))}
      </ul>
      <div className="sidebar-footer">
        <span className="status-dot" />
        <span>System active</span>
      </div>
    </nav>
  )
}

function PipelineButton({ onRun }) {
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState(null)

  const run = async () => {
    setLoading(true)
    setResult(null)
    try {
      const r = await api.runPipeline()
      setResult(r)
      onRun?.()
    } catch (e) {
      setResult({ error: e.message })
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="pipeline-btn-wrap">
      <button className="btn btn-primary" onClick={run} disabled={loading}>
        <Zap size={14} />
        {loading ? 'Analyzing…' : 'Run Pipeline'}
      </button>
      {result && !result.error && (
        <span className="pipeline-result">
          {result.contacts_processed} contacts · {result.insights_generated} insights · {result.proposals_generated} proposals
        </span>
      )}
      {result?.error && <span className="pipeline-error"><AlertCircle size={12} /> {result.error}</span>}
    </div>
  )
}

export default function App() {
  const [pendingCount, setPendingCount] = useState(0)
  const [refreshKey, setRefreshKey] = useState(0)

  const refresh = () => setRefreshKey(k => k + 1)

  useEffect(() => {
    api.getProposals('pending_approval').then(p => setPendingCount(p.length)).catch(() => {})
  }, [refreshKey])

  return (
    <BrowserRouter>
      <div className="app-shell">
        <Nav pendingCount={pendingCount} />
        <div className="main-area">
          <header className="topbar">
            <div className="topbar-title">Relationship Intelligence</div>
            <PipelineButton onRun={refresh} />
          </header>
          <main className="page-content">
            <Routes>
              <Route path="/" element={<Dashboard key={refreshKey} />} />
              <Route path="/contacts" element={<Contacts key={refreshKey} />} />
              <Route path="/contacts/:id" element={<ContactDetail />} />
              <Route path="/proposals" element={<Proposals key={refreshKey} onAction={refresh} />} />
              <Route path="/insights" element={<Insights key={refreshKey} />} />
            </Routes>
          </main>
        </div>
      </div>
    </BrowserRouter>
  )
}
