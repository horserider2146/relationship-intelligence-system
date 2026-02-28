import { useState, useEffect } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { api } from '../utils/api'
import {
    ChevronLeft, Mail, Phone, Building2, Tag, Calendar,
    MessageSquare, TrendingUp, TrendingDown, Clock, Plus,
    Check, Edit2, FileText, Send, AlertCircle, Zap
} from 'lucide-react'

export default function ContactDetail() {
    const { id } = useParams()
    const navigate = useNavigate()
    const [data, setData] = useState(null)
    const [loading, setLoading] = useState(true)
    const [activeTab, setActiveTab] = useState('insights')
    const [historyFilter, setHistoryFilter] = useState('all')
    const [newNote, setNewNote] = useState('')
    const [isMilestone, setIsMilestone] = useState(false)
    const [isEditingMeta, setIsEditingMeta] = useState(false)

    useEffect(() => {
        fetchData()
    }, [id])

    const fetchData = async () => {
        try {
            const d = await api.getContact(id)
            setData(d)
            setLoading(false)
        } catch (e) {
            setLoading(false)
        }
    }

    const handleAddNote = async (e) => {
        e.preventDefault()
        if (!newNote.trim()) return
        try {
            await api.addNote(id, { content: newNote, is_milestone: isMilestone })
            setNewNote('')
            setIsMilestone(false)
            fetchData()
        } catch (e) { alert("Failed to add note") }
    }

    const handleUpdateMeta = async (updates) => {
        try {
            await api.updateMetadata(id, updates)
            setIsEditingMeta(false)
            fetchData()
        } catch (e) { alert("Failed to update metadata") }
    }

    if (loading) return <div className="loading"><div className="spinner" /> Loading…</div>
    if (!data) return <div className="empty"><h3>Contact not found</h3><button className="btn btn-outline" onClick={() => navigate('/contacts')}>Back to Contacts</button></div>

    const { contact, profile, health_score, insights, anomalies, event_count, events, metadata, notes } = data

    const filteredEvents = events?.filter(e => {
        if (historyFilter === 'all') return true
        if (historyFilter === 'email') return e.channel === 'email'
        if (historyFilter === 'chat') return ['slack', 'sms', 'chat'].includes(e.channel)
        return true
    })

    return (
        <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 20 }}>
                <button className="btn btn-outline" style={{ padding: '6px 12px' }} onClick={() => navigate('/contacts')}>
                    <ChevronLeft size={14} /> Back
                </button>
                <div style={{ display: 'flex', gap: 10 }}>
                    <button className="btn btn-primary" onClick={() => api.runPipeline().then(() => fetchData())}>
                        <Zap size={14} /> Recalculate
                    </button>
                </div>
            </div>

            <div className="grid-2">
                <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
                    {/* Header Card */}
                    <div className="card" style={{ display: 'flex', gap: 24, alignItems: 'center' }}>
                        <div style={{ width: 80, height: 80, borderRadius: 40, background: 'var(--accent)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 32, fontWeight: 700, color: 'white', flexShrink: 0 }}>
                            {contact.name.charAt(0)}
                        </div>
                        <div style={{ flex: 1 }}>
                            <h1 style={{ margin: '0 0 8px 0', fontSize: 24 }}>{contact.name}</h1>
                            <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap' }}>
                                <div style={{ display: 'flex', alignItems: 'center', gap: 6, color: 'var(--text3)', fontSize: 13 }}>
                                    <Building2 size={14} /> {contact.organization || 'Independent'}
                                </div>
                                <div style={{ display: 'flex', alignItems: 'center', gap: 6, color: 'var(--text3)', fontSize: 13 }}>
                                    <Mail size={14} /> {contact.email || 'No email'}
                                </div>
                            </div>
                        </div>
                        <div style={{ textAlign: 'center', padding: '0 20px', borderLeft: '1px solid var(--border)' }}>
                            <div style={{ fontSize: 11, color: 'var(--text3)', marginBottom: 4, textTransform: 'uppercase' }}>Relationship Health</div>
                            <div style={{ fontSize: 32, fontWeight: 800, color: health_score ? `var(--${health_score.bucket})` : 'var(--text)' }}>
                                {health_score ? Math.round(health_score.overall_score) : '—'}
                            </div>
                            <div style={{ fontSize: 10, color: 'var(--text3)', marginTop: 2 }}>{health_score?.bucket.replace('_', ' ')}</div>
                        </div>
                    </div>

                    {/* Tabs */}
                    <div className="tab-nav">
                        <div className={`tab-item ${activeTab === 'insights' ? 'active' : ''}`} onClick={() => setActiveTab('insights')}>Intelligence</div>
                        <div className={`tab-item ${activeTab === 'history' ? 'active' : ''}`} onClick={() => setActiveTab('history')}>Interaction History</div>
                        <div className={`tab-item ${activeTab === 'notes' ? 'active' : ''}`} onClick={() => setActiveTab('notes')}>Context & Notes</div>
                    </div>

                    {activeTab === 'insights' && (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
                            {/* Detailed Metrics */}
                            <div className="grid-4" style={{ gridTemplateColumns: 'repeat(2, 1fr)' }}>
                                <div className="stat-card">
                                    <div className="stat-label">Communication Velocity</div>
                                    <div className="stat-value" style={{ fontSize: 20 }}>{profile?.interactions_per_week.toFixed(1)} <span style={{ fontSize: 12, fontWeight: 400, color: 'var(--text3)' }}>/ week</span></div>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 4, marginTop: 4 }}>
                                        {profile?.interactions_per_week_delta > 0 ? <TrendingUp size={12} style={{ color: 'var(--green)' }} /> : <TrendingDown size={12} style={{ color: 'var(--red)' }} />}
                                        <span style={{ fontSize: 11, color: profile?.interactions_per_week_delta > 0 ? 'var(--green)' : 'var(--red)' }}>
                                            {Math.abs(profile?.interactions_per_week_delta).toFixed(1)} vs baseline
                                        </span>
                                    </div>
                                </div>
                                <div className="stat-card">
                                    <div className="stat-label">Response Sentiment</div>
                                    <div className="stat-value" style={{ fontSize: 20 }}>{(profile?.avg_sentiment * 100).toFixed(0)}% <span style={{ fontSize: 12, fontWeight: 400, color: 'var(--text3)' }}>Positive</span></div>
                                    <div className="stat-sub">Aggregated positivity score</div>
                                </div>
                            </div>

                            {/* Automated Insights */}
                            <div className="card">
                                <div className="section-header"><span className="section-title">Relationship Signals</span></div>
                                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                                    {insights?.length === 0 ? <div style={{ color: 'var(--text3)', fontSize: 13 }}>No major patterns detected yet.</div> :
                                        insights?.map(ins => (
                                            <div key={ins.insight_id} style={{ display: 'flex', gap: 12, padding: '12px', background: 'var(--bg3)', borderRadius: 8 }}>
                                                <Zap size={16} style={{ color: 'var(--accent)', flexShrink: 0, marginTop: 2 }} />
                                                <div>
                                                    <div style={{ fontWeight: 600, fontSize: 14, color: 'var(--text)' }}>{ins.summary}</div>
                                                    <div style={{ fontSize: 13, color: 'var(--text2)', marginTop: 4, lineHeight: 1.5 }}>{ins.detail}</div>
                                                </div>
                                            </div>
                                        ))
                                    }
                                </div>
                            </div>
                        </div>
                    )}

                    {activeTab === 'history' && (
                        <div className="card">
                            <div className="section-header" style={{ marginBottom: 16 }}>
                                <span className="section-title">Interaction Timeline</span>
                                <div style={{ display: 'flex', gap: 8 }}>
                                    <div className={`filter-pill ${historyFilter === 'all' ? 'active' : ''}`} onClick={() => setHistoryFilter('all')}>All</div>
                                    <div className={`filter-pill ${historyFilter === 'email' ? 'active' : ''}`} onClick={() => setHistoryFilter('email')}>Emails</div>
                                    <div className={`filter-pill ${historyFilter === 'chat' ? 'active' : ''}`} onClick={() => setHistoryFilter('chat')}>Chats</div>
                                </div>
                            </div>
                            <div style={{ display: 'flex', flexDirection: 'column' }}>
                                {filteredEvents?.length === 0 ? <div style={{ color: 'var(--text3)', fontSize: 13, padding: 20 }}>No interactions found in this channel.</div> :
                                    filteredEvents?.map(ev => (
                                        <div key={ev.event_id} className="history-item">
                                            <div className="history-icon">
                                                {ev.channel === 'email' ? <Mail size={16} /> : ev.channel === 'meeting' ? <Calendar size={16} /> : <MessageSquare size={16} />}
                                            </div>
                                            <div style={{ flex: 1 }}>
                                                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                                                    <span style={{ fontSize: 13, fontWeight: 600 }}>{ev.direction === 'inbound' ? 'Inbound' : 'Outbound'} {ev.channel}</span>
                                                    <span style={{ fontSize: 11, color: 'var(--text3)' }}>{new Date(ev.timestamp_utc).toLocaleString()}</span>
                                                </div>
                                                <p style={{ fontSize: 13, color: 'var(--text2)', margin: 0 }}>{ev.raw_text_preview || "(Interaction logged without snippet)"}</p>
                                                <div style={{ marginTop: 6, fontSize: 11, color: ev.sentiment_score > 0 ? 'var(--green)' : ev.sentiment_score < 0 ? 'var(--red)' : 'var(--text3)' }}>
                                                    Sentiment: {ev.sentiment_score > 0 ? '+' : ''}{ev.sentiment_score.toFixed(2)}
                                                </div>
                                            </div>
                                        </div>
                                    ))
                                }
                            </div>
                        </div>
                    )}

                    {activeTab === 'notes' && (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
                            {/* Add Note Form */}
                            <div className="card">
                                <div className="section-header"><span className="section-title">Add Note or Milestone</span></div>
                                <form onSubmit={handleAddNote}>
                                    <textarea
                                        className="form-textarea"
                                        placeholder="Add context about a recent deal update, preference, or meeting outcome..."
                                        value={newNote}
                                        onChange={e => setNewNote(e.target.value)}
                                        style={{ minHeight: 80 }}
                                    />
                                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 12 }}>
                                        <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, color: 'var(--text2)', cursor: 'pointer' }}>
                                            <input type="checkbox" checked={isMilestone} onChange={e => setIsMilestone(e.target.checked)} />
                                            Mark as Relationship Milestone
                                        </label>
                                        <button className="btn btn-primary" type="submit">
                                            <Plus size={14} /> Add Note
                                        </button>
                                    </div>
                                </form>
                            </div>

                            {/* Notes List */}
                            <div style={{ display: 'flex', flexDirection: 'column' }}>
                                {notes?.length === 0 ? <div style={{ color: 'var(--text3)', fontSize: 13, textAlign: 'center', padding: 40 }}>No manual notes yet.</div> :
                                    notes?.map(n => (
                                        <div key={n.note_id} className={`note-card ${n.is_milestone ? 'note-milestone' : ''}`}>
                                            <div className="note-header">
                                                <span>{new Date(n.created_at).toLocaleDateString()}</span>
                                                {n.is_milestone && <span style={{ color: 'var(--yellow)', fontWeight: 600 }}>MILESTONE</span>}
                                            </div>
                                            <div style={{ fontSize: 14, lineHeight: 1.6, color: 'var(--text2)' }}>{n.content}</div>
                                        </div>
                                    )).reverse()
                                }
                            </div>
                        </div>
                    )}
                </div>

                <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
                    {/* Relationship Context (Editable Metadata) */}
                    <div className="card">
                        <div className="section-header" style={{ marginBottom: 12 }}>
                            <span className="section-title">Context Memory</span>
                            {!isEditingMeta ? (
                                <button className="btn btn-outline" style={{ padding: '4px 8px', fontSize: 11 }} onClick={() => setIsEditingMeta(true)}>
                                    <Edit2 size={12} /> Edit
                                </button>
                            ) : (
                                <button className="btn btn-primary" style={{ padding: '4px 8px', fontSize: 11 }} onClick={() => handleUpdateMeta(metadata)}>
                                    <Check size={12} /> Save
                                </button>
                            )}
                        </div>
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                            <div>
                                <label className="form-label">Deal Stage</label>
                                {!isEditingMeta ? (
                                    <div style={{ fontSize: 14, fontWeight: 600, color: 'var(--accent)' }}>{metadata?.deal_stage?.replace(/_/g, ' ') || 'Lead'}</div>
                                ) : (
                                    <select
                                        className="select-minimal"
                                        style={{ width: '100%' }}
                                        value={metadata?.deal_stage}
                                        onChange={e => setData({ ...data, metadata: { ...metadata, deal_stage: e.target.value } })}
                                    >
                                        <option value="lead">Lead</option>
                                        <option value="qualified">Qualified</option>
                                        <option value="proposal">Proposal</option>
                                        <option value="negotiation">Negotiation</option>
                                        <option value="closed_won">Closed Won</option>
                                        <option value="closed_lost">Closed Lost</option>
                                    </select>
                                )}
                            </div>
                            <div>
                                <label className="form-label">Last Meeting Outcome</label>
                                {!isEditingMeta ? (
                                    <div style={{ fontSize: 14, color: 'var(--text2)', lineHeight: 1.5 }}>{metadata?.last_meeting_outcome || 'No meeting logged'}</div>
                                ) : (
                                    <textarea
                                        className="input-minimal"
                                        style={{ minHeight: 60 }}
                                        value={metadata?.last_meeting_outcome || ''}
                                        onChange={e => setData({ ...data, metadata: { ...metadata, last_meeting_outcome: e.target.value } })}
                                        placeholder="e.g. Discussed pricing, mostly positive but budget is tight."
                                    />
                                )}
                            </div>
                        </div>
                    </div>

                    {/* Anomalies Card */}
                    <div className="card">
                        <div className="section-header"><span className="section-title">Risk Analysis</span></div>
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                            {anomalies?.length === 0 ? <div style={{ color: 'var(--text3)', fontSize: 13 }}>No major risks detected by ADA.</div> :
                                anomalies?.map(ano => (
                                    <div key={ano.flag_id} style={{ display: 'flex', gap: 10, alignItems: 'flex-start' }}>
                                        <AlertCircle size={16} style={{ color: 'var(--red)', flexShrink: 0, marginTop: 2 }} />
                                        <div>
                                            <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--text)' }}>{ano.anomaly_type?.replace(/_/g, ' ')}</div>
                                            <div style={{ fontSize: 11, color: 'var(--text3)', marginTop: 2 }}>{ano.causal_hypothesis}</div>
                                        </div>
                                    </div>
                                ))
                            }
                        </div>
                    </div>

                    {/* Tags */}
                    <div className="card">
                        <div className="section-header"><span className="section-title">Categorization</span></div>
                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                            {contact.tags?.length > 0 ? contact.tags.map(t => (
                                <span key={t} className="filter-pill" style={{ cursor: 'default' }}>{t}</span>
                            )) : <span style={{ color: 'var(--text3)', fontSize: 12 }}>No tags assigned.</span>}
                        </div>
                    </div>
                </div>
            </div>
        </div>
    )
}
