import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../utils/api'
import { UserPlus, Search, X } from 'lucide-react'

function CreateContactModal({ onClose, onDone }) {
    const [form, setForm] = useState({ name: '', email: '', organization: '', role: '', tags: '' })
    const [loading, setLoading] = useState(false)

    const submit = async (e) => {
        e.preventDefault()
        setLoading(true)
        try {
            const body = { ...form, tags: form.tags.split(',').map(t => t.trim()).filter(Boolean) }
            await api.createContact(body)
            onDone()
        } catch (e) {
            alert(e.message)
        } finally {
            setLoading(false)
        }
    }

    return (
        <div className="modal-overlay">
            <div className="modal">
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 20 }}>
                    <h2 className="modal-title" style={{ margin: 0 }}>Add New Contact</h2>
                    <button onClick={onClose} style={{ background: 'none', border: 'none', color: 'var(--text3)', cursor: 'pointer' }}><X size={20} /></button>
                </div>
                <form onSubmit={submit}>
                    <div style={{ display: 'grid', gap: 16 }}>
                        <div>
                            <label className="form-label">Full Name *</label>
                            <input className="form-textarea" style={{ minHeight: 40 }} required value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} />
                        </div>
                        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
                            <div>
                                <label className="form-label">Email</label>
                                <input className="form-textarea" style={{ minHeight: 40 }} type="email" value={form.email} onChange={e => setForm({ ...form, email: e.target.value })} />
                            </div>
                            <div>
                                <label className="form-label">Organization</label>
                                <input className="form-textarea" style={{ minHeight: 40 }} value={form.organization} onChange={e => setForm({ ...form, organization: e.target.value })} />
                            </div>
                        </div>
                        <div>
                            <label className="form-label">Role</label>
                            <input className="form-textarea" style={{ minHeight: 40 }} value={form.role} onChange={e => setForm({ ...form, role: e.target.value })} />
                        </div>
                        <div>
                            <label className="form-label">Tags (comma separated)</label>
                            <input className="form-textarea" style={{ minHeight: 40 }} placeholder="investor, tech, strategic" value={form.tags} onChange={e => setForm({ ...form, tags: e.target.value })} />
                        </div>
                    </div>
                    <div className="modal-actions">
                        <button type="button" className="btn btn-outline" onClick={onClose}>Cancel</button>
                        <button type="submit" className="btn btn-primary" disabled={loading}>{loading ? 'Saving...' : 'Create Contact'}</button>
                    </div>
                </form>
            </div>
        </div>
    )
}

export default function Contacts() {
    const [contacts, setContacts] = useState([])
    const [loading, setLoading] = useState(true)
    const [search, setSearch] = useState('')
    const [showAdd, setShowAdd] = useState(false)
    const navigate = useNavigate()

    const load = () => {
        setLoading(true)
        api.getContacts().then(c => { setContacts(c); setLoading(false) }).catch(() => setLoading(false))
    }

    useEffect(() => {
        load()
    }, [])

    const filtered = contacts.filter(c =>
        c.name.toLowerCase().includes(search.toLowerCase()) ||
        c.email?.toLowerCase().includes(search.toLowerCase()) ||
        c.organization?.toLowerCase().includes(search.toLowerCase())
    )

    if (loading) return <div className="loading"><div className="spinner" /> Loading…</div>

    return (
        <div>
            <div className="section-header">
                <span className="section-title">Contacts</span>
                <div style={{ display: 'flex', gap: 12 }}>
                    <div style={{ position: 'relative' }}>
                        <Search size={14} style={{ position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)', color: 'var(--text3)' }} />
                        <input
                            className="btn btn-outline"
                            style={{ paddingLeft: 32, width: 220, textAlign: 'left' }}
                            placeholder="Search contacts..."
                            value={search}
                            onChange={e => setSearch(e.target.value)}
                        />
                    </div>
                    <button className="btn btn-primary" onClick={() => setShowAdd(true)}>
                        <UserPlus size={14} /> Add Contact
                    </button>
                </div>
            </div>

            <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
                <table className="ri-table">
                    <thead>
                        <tr>
                            <th>Name</th>
                            <th>Organization</th>
                            <th>Role</th>
                            <th>Email</th>
                            <th>Tags</th>
                        </tr>
                    </thead>
                    <tbody>
                        {filtered.map(c => (
                            <tr key={c.contact_id} onClick={() => navigate(`/contacts/${c.contact_id}`)}>
                                <td style={{ fontWeight: 600, color: 'var(--text)' }}>{c.name}</td>
                                <td style={{ color: 'var(--text2)' }}>{c.organization || '—'}</td>
                                <td style={{ color: 'var(--text3)', fontSize: 13 }}>{c.role || '—'}</td>
                                <td style={{ color: 'var(--text3)', fontSize: 13 }}>{c.email || '—'}</td>
                                <td>
                                    <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                                        {c.tags?.map(t => (
                                            <span key={t} style={{ fontSize: 10, background: 'var(--bg3)', padding: '2px 6px', borderRadius: 4, color: 'var(--text3)' }}>{t}</span>
                                        ))}
                                    </div>
                                </td>
                            </tr>
                        ))}
                    </tbody>
                </table>
                {filtered.length === 0 && (
                    <div className="empty" style={{ padding: '60px 0' }}>
                        <h3>No contacts found</h3>
                        <p>Try a different search or add a new contact.</p>
                    </div>
                )}
            </div>

            {showAdd && <CreateContactModal onClose={() => setShowAdd(false)} onDone={() => { setShowAdd(false); load() }} />}
        </div>
    )
}
