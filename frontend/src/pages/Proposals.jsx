import { useState, useEffect, useCallback } from 'react'
import { CheckCircle, XCircle, Edit3, Clock, AlertTriangle, ChevronDown, ChevronUp, RotateCcw } from 'lucide-react'
import { api } from '../utils/api'

const URGENCY_COLOR = { critical: 'var(--red)', high: 'var(--orange)', medium: 'var(--yellow)', low: 'var(--text3)' }
const ACTION_LABELS = {
  send_follow_up_email: '✉ Follow-up Email',
  send_slack_message: '💬 Slack Message',
  schedule_meeting: '📅 Schedule Meeting',
  log_crm_note: '📝 CRM Note',
  send_sms: '📱 SMS',
}

function ApprovalModal({ proposal, onClose, onDone }) {
  const [mode, setMode] = useState('review') // review | edit
  const [content, setContent] = useState(proposal.suggested_content_stub || '')
  const [rejectReason, setRejectReason] = useState('')
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState(null)

  const submit = async (action) => {
    setLoading(true)
    try {
      const body = { proposal_id: proposal.proposal_id, action }
      if (action === 'modify') body.modified_content = content
      if (action === 'reject') body.rejection_reason = rejectReason
      const r = await api.approveProposal(proposal.proposal_id, body)
      setResult({ ok: true, msg: r.message, token: r.approval_token })
    } catch (e) {
      setResult({ ok: false, msg: e.message })
    } finally {
      setLoading(false)
    }
  }

  if (result) {
    return (
      <div className="modal-overlay" onClick={onClose}>
        <div className="modal" onClick={e => e.stopPropagation()}>
          <div style={{ textAlign: 'center', padding: '20px 0' }}>
            {result.ok
              ? <><CheckCircle size={44} style={{ color: 'var(--green)', marginBottom: 14 }} /><div style={{ fontSize: 16, fontWeight: 600, marginBottom: 8 }}>Decision recorded</div></>
              : <><XCircle size={44} style={{ color: 'var(--red)', marginBottom: 14 }} /><div style={{ fontSize: 16, fontWeight: 600, marginBottom: 8 }}>Error</div></>
            }
            <p style={{ color: 'var(--text3)', fontSize: 13 }}>{result.msg}</p>
            {result.token && (
              <div style={{ marginTop: 12, padding: '8px 12px', background: 'var(--bg3)', borderRadius: 6, fontFamily: 'var(--font-mono)', fontSize: 10, color: 'var(--text3)', wordBreak: 'break-all' }}>
                Token: {result.token.slice(0, 40)}…
              </div>
            )}
            <button className="btn btn-primary" style={{ marginTop: 18 }} onClick={() => { onDone(); onClose() }}>Done</button>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={e => e.stopPropagation()}>
        <div className="modal-title">Review Action Proposal</div>

        {/* Meta */}
        <div style={{ display: 'flex', gap: 10, marginBottom: 16, flexWrap: 'wrap' }}>
          <span style={{ fontSize: 13, fontWeight: 600, color: 'var(--text)' }}>{ACTION_LABELS[proposal.proposed_action] || proposal.proposed_action}</span>
          <span style={{ fontSize: 11, color: URGENCY_COLOR[proposal.urgency], textTransform: 'uppercase', letterSpacing: '0.05em', marginLeft: 'auto' }}>{proposal.urgency}</span>
        </div>
        <div style={{ fontSize: 12, color: 'var(--text3)', marginBottom: 4 }}>
          Contact: <span style={{ color: 'var(--text)' }}>{proposal.contact_name || proposal.contact_id?.slice(0, 8)}</span>
        </div>

        {/* Rationale */}
        <div style={{ background: 'var(--bg3)', borderRadius: 8, padding: '12px', marginBottom: 14, border: '1px solid var(--border)' }}>
          <div style={{ fontSize: 11, textTransform: 'uppercase', letterSpacing: '0.07em', color: 'var(--text3)', marginBottom: 6 }}>AI Rationale</div>
          <p style={{ fontSize: 13, color: 'var(--text2)', lineHeight: 1.6 }}>{proposal.rationale}</p>
        </div>

        {/* Content */}
        <div style={{ marginBottom: 16 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
            <label className="form-label" style={{ margin: 0 }}>Proposed Message</label>
            <button className="btn btn-outline" style={{ fontSize: 11, padding: '3px 8px' }} onClick={() => setMode(mode === 'edit' ? 'review' : 'edit')}>
              <Edit3 size={11} /> {mode === 'edit' ? 'Cancel edit' : 'Edit'}
            </button>
          </div>
          {mode === 'edit'
            ? <textarea className="form-textarea" value={content} onChange={e => setContent(e.target.value)} />
            : <div style={{ background: 'var(--bg3)', borderRadius: 8, padding: '12px', fontSize: 13, color: 'var(--text)', lineHeight: 1.6, border: '1px solid var(--border)', fontStyle: 'italic' }}>"{content}"</div>
          }
        </div>

        {/* Reject reason */}
        <div style={{ marginBottom: 14 }}>
          <label className="form-label">Rejection reason (optional)</label>
          <input value={rejectReason} onChange={e => setRejectReason(e.target.value)}
            placeholder="Why are you rejecting this? (helps improve future proposals)"
            style={{ width: '100%', background: 'var(--bg3)', border: '1px solid var(--border2)', color: 'var(--text)', borderRadius: 6, padding: '8px 12px', fontSize: 13, outline: 'none' }} />
        </div>

        {/* Warning */}
        <div style={{ display: 'flex', gap: 8, alignItems: 'flex-start', background: 'rgba(124,106,247,0.08)', border: '1px solid rgba(124,106,247,0.2)', borderRadius: 8, padding: '10px 12px', marginBottom: 16, fontSize: 12, color: 'var(--accent2)' }}>
          <AlertTriangle size={14} style={{ flexShrink: 0, marginTop: 1 }} />
          <span>Approving will stage a 60-second revocation window before dispatch. You can cancel within that window.</span>
        </div>

        <div className="modal-actions">
          <button className="btn btn-success" onClick={() => submit(mode === 'edit' ? 'modify' : 'approve')} disabled={loading}>
            <CheckCircle size={14} /> {mode === 'edit' ? 'Approve with edits' : 'Approve'}
          </button>
          <button className="btn btn-danger" onClick={() => submit('reject')} disabled={loading}>
            <XCircle size={14} /> Reject
          </button>
          <button className="btn btn-outline" onClick={() => submit('defer')} disabled={loading}>
            <Clock size={14} /> Defer 3 days
          </button>
          <button className="btn btn-outline" style={{ marginLeft: 'auto' }} onClick={onClose}>Cancel</button>
        </div>
      </div>
    </div>
  )
}

export default function Proposals({ onAction }) {
  const [proposals, setProposals] = useState([])
  const [loading, setLoading] = useState(true)
  const [selected, setSelected] = useState(null)
  const [statusFilter, setStatusFilter] = useState('pending_approval')
  const [expanded, setExpanded] = useState(null)

  const load = useCallback(() => {
    setLoading(true)
    api.getProposals(statusFilter || null).then(p => { setProposals(p); setLoading(false) }).catch(() => setLoading(false))
  }, [statusFilter])

  useEffect(() => { load() }, [load])

  const STATUS_TABS = ['pending_approval', 'approved', 'dispatched', 'rejected', '']
  const STATUS_LABELS = { pending_approval: 'Pending', approved: 'Approved', dispatched: 'Dispatched', rejected: 'Rejected', '': 'All' }

  return (
    <div>
      {selected && (
        <ApprovalModal proposal={selected} onClose={() => setSelected(null)} onDone={() => { load(); onAction?.() }} />
      )}

      <div className="section-header">
        <span className="section-title">Action Proposals</span>
        <div style={{ display: 'flex', gap: 8 }}>
          {STATUS_TABS.map(s => (
            <button key={s} className={`btn ${statusFilter === s ? 'btn-primary' : 'btn-outline'}`}
              style={{ padding: '5px 12px', fontSize: 12 }} onClick={() => setStatusFilter(s)}>
              {STATUS_LABELS[s]}
            </button>
          ))}
        </div>
      </div>

      {loading
        ? <div className="loading"><div className="spinner" /> Loading…</div>
        : proposals.length === 0
        ? <div className="empty"><h3>No proposals here</h3><p>Run the pipeline to generate action recommendations.</p></div>
        : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {proposals.map(p => (
              <div key={p.proposal_id} className="card" style={{ borderColor: p.status === 'pending_approval' ? 'rgba(124,106,247,0.3)' : 'var(--border)' }}>
                <div style={{ display: 'flex', alignItems: 'flex-start', gap: 12 }}>
                  <div style={{ flex: 1 }}>
                    <div style={{ display: 'flex', gap: 10, alignItems: 'center', marginBottom: 6, flexWrap: 'wrap' }}>
                      <span style={{ fontWeight: 600, color: 'var(--text)', fontSize: 14 }}>{ACTION_LABELS[p.proposed_action] || p.proposed_action}</span>
                      <span style={{ fontSize: 11, color: 'var(--text3)' }}>→ {p.contact_name || '...'}</span>
                      <span style={{ fontSize: 11, color: URGENCY_COLOR[p.urgency], textTransform: 'uppercase', letterSpacing: '0.05em', marginLeft: 'auto' }}>{p.urgency}</span>
                      <span style={{ fontSize: 11, color: 'var(--text3)', background: 'var(--bg3)', padding: '1px 7px', borderRadius: 4 }}>{p.status?.replace(/_/g, ' ')}</span>
                    </div>
                    <p style={{ fontSize: 13, color: 'var(--text3)', lineHeight: 1.5, marginBottom: 8 }}>{p.rationale?.slice(0, 140)}{p.rationale?.length > 140 ? '…' : ''}</p>
                    {p.approved_content || p.suggested_content_stub ? (
                      <div style={{ background: 'var(--bg3)', borderRadius: 6, padding: '8px 12px', fontSize: 12, color: 'var(--text2)', fontStyle: 'italic' }}>
                        "{(p.approved_content || p.suggested_content_stub)?.slice(0, 120)}…"
                      </div>
                    ) : null}
                  </div>
                  <div style={{ display: 'flex', gap: 8, flexShrink: 0 }}>
                    {p.status === 'pending_approval' && (
                      <button className="btn btn-primary" style={{ fontSize: 12 }} onClick={() => setSelected(p)}>
                        Review →
                      </button>
                    )}
                    <button className="btn btn-outline" style={{ padding: '6px 8px' }} onClick={() => setExpanded(expanded === p.proposal_id ? null : p.proposal_id)}>
                      {expanded === p.proposal_id ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                    </button>
                  </div>
                </div>

                {/* Expanded status history */}
                {expanded === p.proposal_id && p.status_history?.length > 0 && (
                  <div style={{ marginTop: 12, borderTop: '1px solid var(--border)', paddingTop: 12 }}>
                    <div style={{ fontSize: 11, textTransform: 'uppercase', letterSpacing: '0.07em', color: 'var(--text3)', marginBottom: 8 }}>Status History</div>
                    {p.status_history.map((s, i) => (
                      <div key={i} style={{ display: 'flex', gap: 10, fontSize: 12, color: 'var(--text3)', marginBottom: 4 }}>
                        <span style={{ fontFamily: 'var(--font-mono)', color: 'var(--text3)' }}>{new Date(s.timestamp).toLocaleString()}</span>
                        <span style={{ color: 'var(--text)' }}>{s.status}</span>
                        {s.reason && <span>— {s.reason}</span>}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )
      }
    </div>
  )
}
