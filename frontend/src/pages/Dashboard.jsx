import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { RadarChart, Radar, PolarGrid, PolarAngleAxis, ResponsiveContainer, AreaChart, Area, XAxis, YAxis, Tooltip, BarChart, Bar, Cell } from 'recharts'
import { TrendingDown, TrendingUp, Minus, AlertTriangle, CheckCircle, Clock, Zap, Calendar, Mail } from 'lucide-react'
import { api } from '../utils/api'

const BUCKET_ORDER = ['critical', 'at_risk', 'stable', 'strong']
const BUCKET_COLORS = { critical: '#f26060', at_risk: '#f5c842', stable: '#6ab0f5', strong: '#3ecf8e' }

function VelIcon({ v }) {
  if (v > 5) return <TrendingUp size={13} className="vel-up" />
  if (v < -5) return <TrendingDown size={13} className="vel-down" />
  return <Minus size={13} className="vel-flat" />
}

function ScoreBar({ score, bucket }) {
  const color = BUCKET_COLORS[bucket] || '#9090a8'
  return (
    <div className="score-bar-wrap">
      <span style={{ fontFamily: 'var(--font-mono)', fontSize: 13, width: 34, color }}>{Math.round(score)}</span>
      <div className="score-bar-track">
        <div className="score-bar-fill" style={{ width: `${score}%`, background: color }} />
      </div>
    </div>
  )
}

function BucketPill({ bucket }) {
  return <span className={`bucket-pill ${bucket}`}>{bucket.replace('_', ' ')}</span>
}

export default function Dashboard() {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const navigate = useNavigate()

  useEffect(() => {
    api.getDashboard().then(d => { setData(d); setLoading(false) }).catch(() => setLoading(false))
  }, [])

  if (loading) return <div className="loading"><div className="spinner" /> Loading…</div>
  if (!data) return <div className="empty"><h3>No data yet</h3><p>Run the pipeline to analyze your contacts.</p></div>

  const bucketData = BUCKET_ORDER.map(b => ({
    name: b.replace('_', ' '),
    value: data.by_bucket?.[b] || 0,
    color: BUCKET_COLORS[b],
  }))

  const contacts = data.contacts_by_score || []

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      {/* Stat row */}
      <div className="grid-4">
        {[
          { label: 'Total Contacts', value: data.total_contacts, sub: 'tracked', color: 'var(--text)' },
          { label: 'Critical', value: data.by_bucket?.critical || 0, sub: 'need immediate action', color: BUCKET_COLORS.critical },
          { label: 'At Risk', value: data.by_bucket?.at_risk || 0, sub: 'declining', color: BUCKET_COLORS.at_risk },
          { label: 'Pending Approvals', value: data.pending_approvals, sub: 'awaiting your decision', color: 'var(--accent2)' },
        ].map(s => (
          <div key={s.label} className="stat-card">
            <div className="stat-label">{s.label}</div>
            <div className="stat-value" style={{ color: s.color }}>{s.value}</div>
            <div className="stat-sub">{s.sub}</div>
          </div>
        ))}
      </div>

      <div className="grid-2">
        {/* Contact health table */}
        <div className="card" style={{ gridColumn: 'span 1' }}>
          <div className="section-header">
            <span className="section-title">Contact Health</span>
            <span className="section-sub">sorted by score</span>
          </div>
          {contacts.length === 0
            ? <div style={{ color: 'var(--text3)', fontSize: 13, padding: '20px 0' }}>Run pipeline to see scores.</div>
            : (
              <table className="ri-table">
                <thead><tr><th>Contact</th><th>Score</th><th>Status</th><th>Δ14d</th></tr></thead>
                <tbody>
                  {contacts.map(c => (
                    <tr key={c.contact_id} onClick={() => navigate(`/contacts/${c.contact_id}`)}>
                      <td style={{ color: 'var(--text)', fontWeight: 500 }}>{c.name}</td>
                      <td><ScoreBar score={c.score} bucket={c.bucket} /></td>
                      <td><BucketPill bucket={c.bucket} /></td>
                      <td style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                        <VelIcon v={c.velocity} />
                        <span style={{ fontFamily: 'var(--font-mono)', fontSize: 12, color: c.velocity > 0 ? 'var(--green)' : c.velocity < 0 ? 'var(--red)' : 'var(--text3)' }}>
                          {c.velocity > 0 ? '+' : ''}{Math.round(c.velocity)}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )
          }
        </div>

        {/* Right column: bucket chart + urgent proposals */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div className="card">
            <div className="section-header">
              <span className="section-title">Portfolio Health</span>
            </div>
            <ResponsiveContainer width="100%" height={140}>
              <BarChart data={bucketData} barSize={32}>
                <XAxis dataKey="name" tick={{ fontSize: 11, fill: 'var(--text3)' }} axisLine={false} tickLine={false} />
                <YAxis hide />
                <Tooltip contentStyle={{ background: 'var(--bg3)', border: '1px solid var(--border)', borderRadius: 8, fontSize: 12 }} />
                <Bar dataKey="value" radius={[4, 4, 0, 0]}>
                  {bucketData.map((entry, i) => <Cell key={i} fill={entry.color} fillOpacity={0.8} />)}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>

          {/* Urgent proposals */}
          {data.urgent_proposals?.length > 0 && (
            <div className="card">
              <div className="section-header">
                <span className="section-title">Urgent Actions</span>
                <span className="section-sub">{data.urgent_proposals.length} pending</span>
              </div>
              {data.urgent_proposals.slice(0, 3).map(p => (
                <div key={p.proposal_id} style={{ borderBottom: '1px solid var(--border)', paddingBottom: 12, marginBottom: 12 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                    <span style={{ fontSize: 12, fontWeight: 600, color: 'var(--text)' }}>{p.proposed_action?.replace(/_/g, ' ')}</span>
                    <span className={`urgency-${p.urgency}`} style={{ fontSize: 11, textTransform: 'uppercase', letterSpacing: '0.05em' }}>{p.urgency}</span>
                  </div>
                  <p style={{ fontSize: 12, color: 'var(--text3)', lineHeight: 1.5 }}>{p.rationale?.slice(0, 100)}…</p>
                  <button className="btn btn-outline" style={{ marginTop: 8, fontSize: 11, padding: '4px 10px' }} onClick={() => navigate('/proposals')}>
                    Review →
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Recent insights */}
      {data.recent_insights?.length > 0 && (
        <div className="card">
          <div className="section-header">
            <span className="section-title">Recent Insights</span>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {data.recent_insights.slice(0, 5).map(ins => (
              <div key={ins.insight_id} style={{ display: 'flex', gap: 12, alignItems: 'flex-start', padding: '10px 0', borderBottom: '1px solid var(--border)' }}>
                <div className="insight-icon" style={{ background: 'var(--bg3)', flexShrink: 0 }}>
                  {ins.insight_type === 'sentiment_degradation' ? <TrendingDown size={15} style={{ color: 'var(--red)' }} /> :
                    ins.insight_type === 'communication_silence' ? <Clock size={15} style={{ color: 'var(--yellow)' }} /> :
                      ins.insight_type === 'relationship_strengthening' ? <TrendingUp size={15} style={{ color: 'var(--green)' }} /> :
                        ins.insight_type === 'meeting_summary' ? <Calendar size={15} style={{ color: 'var(--accent)' }} /> :
                          ins.insight_type === 'email_followup_advice' ? <Mail size={15} style={{ color: 'var(--accent2)' }} /> :
                            <Zap size={15} style={{ color: 'var(--accent2)' }} />}
                </div>
                <div>
                  <div style={{ fontSize: 13, fontWeight: 500, color: 'var(--text)', marginBottom: 3 }}>{ins.summary}</div>
                  <div style={{ fontSize: 12, color: 'var(--text3)', lineHeight: 1.5 }}>{ins.detail}</div>
                </div>
                <span style={{ marginLeft: 'auto', fontSize: 11, color: 'var(--text3)', flexShrink: 0, fontFamily: 'var(--font-mono)' }}>
                  {Math.round(ins.confidence * 100)}%
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
