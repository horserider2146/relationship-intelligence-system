import { useState, useEffect } from 'react'
import { api } from '../utils/api'
import { Lightbulb, TrendingDown, TrendingUp, Clock, Zap, AlertCircle, Calendar, Mail } from 'lucide-react'

const ICON_MAP = {
    sentiment_degradation: <TrendingDown size={18} style={{ color: 'var(--red)' }} />,
    communication_silence: <Clock size={18} style={{ color: 'var(--yellow)' }} />,
    relationship_strengthening: <TrendingUp size={18} style={{ color: 'var(--green)' }} />,
    health_score_change: <Zap size={18} style={{ color: 'var(--accent2)' }} />,
    anomaly_cluster: <AlertCircle size={18} style={{ color: 'var(--orange)' }} />,
    meeting_summary: <Calendar size={18} style={{ color: 'var(--accent)' }} />,
    email_followup_advice: <Mail size={18} style={{ color: 'var(--accent2)' }} />,
}

export default function Insights() {
    const [insights, setInsights] = useState([])
    const [loading, setLoading] = useState(true)

    useEffect(() => {
        api.getInsights().then(ins => { setInsights(ins); setLoading(false) }).catch(() => setLoading(false))
    }, [])

    if (loading) return <div className="loading"><div className="spinner" /> Loading…</div>

    return (
        <div>
            <div className="section-header">
                <span className="section-title">Intelligence Feed</span>
                <span className="section-sub">behavioral patterns and relationship signals</span>
            </div>

            {insights.length === 0
                ? <div className="empty"><h3>No insights yet</h3><p>Run the analysis pipeline to generate intelligence.</p></div>
                : (
                    <div style={{ display: 'grid', gap: 16 }}>
                        {insights.map(ins => (
                            <div key={ins.insight_id} className="card" style={{ display: 'flex', gap: 20 }}>
                                <div style={{ width: 40, height: 40, background: 'var(--bg3)', borderRadius: 10, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
                                    {ICON_MAP[ins.insight_type] || <Lightbulb size={18} style={{ color: 'var(--accent2)' }} />}
                                </div>
                                <div style={{ flex: 1 }}>
                                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                                        <span style={{ fontWeight: 700, fontSize: 15, color: 'var(--text)' }}>{ins.summary}</span>
                                        <span style={{ fontSize: 11, color: 'var(--text3)', fontFamily: 'var(--font-mono)' }}>{new Date(ins.generated_at).toLocaleDateString()}</span>
                                    </div>
                                    <p style={{ fontSize: 14, color: 'var(--text2)', lineHeight: 1.6, margin: '0 0 12px 0' }}>{ins.detail}</p>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                                        <div style={{ fontSize: 11, background: 'var(--bg3)', padding: '2px 8px', borderRadius: 4, color: 'var(--text3)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
                                            {ins.insight_type.replace(/_/g, ' ')}
                                        </div>
                                        <div style={{ fontSize: 11, color: 'var(--text3)' }}>
                                            Confidence: <span style={{ color: ins.confidence > 0.8 ? 'var(--green)' : 'var(--text2)' }}>{Math.round(ins.confidence * 100)}%</span>
                                        </div>
                                    </div>
                                </div>
                            </div>
                        ))}
                    </div>
                )
            }
        </div>
    )
}
