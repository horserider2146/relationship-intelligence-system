const API_BASE = "http://127.0.0.1:8000/api/v1";

async function fetcher(path, options = {}) {
    const res = await fetch(`${API_BASE}${path}`, {
        ...options,
        headers: {
            "Content-Type": "application/json",
            ...options.headers,
        },
    });
    if (!res.ok) {
        const error = await res.json().catch(() => ({ detail: "Unknown error" }));
        throw new Error(error.detail || "Request failed");
    }
    return res.json();
}

export const api = {
    getDashboard: () => fetcher("/dashboard"),
    getContacts: () => fetcher("/contacts"),
    getContact: (id) => fetcher(`/contacts/${id}`),
    runPipeline: () => fetcher("/pipeline/run", { method: "POST", body: JSON.stringify({}) }),
    getProposals: (status) => fetcher(`/proposals${status ? `?status_filter=${status}` : ""}`),
    approveProposal: (id, body) => fetcher(`/proposals/${id}/approve`, { method: "POST", body: JSON.stringify(body) }),
    revokeProposal: (id) => fetcher(`/proposals/${id}/revoke`, { method: "POST" }),
    getInsights: (contactId) => fetcher(`/insights${contactId ? `?contact_id=${contactId}` : ""}`),
    createContact: (body) => fetcher("/contacts", { method: "POST", body: JSON.stringify(body) }),

    // CMA - Context & Notes
    getNotes: (id) => fetcher(`/contacts/${id}/notes`),
    addNote: (id, body) => fetcher(`/contacts/${id}/notes`, { method: "POST", body: JSON.stringify(body) }),
    updateMetadata: (id, body) => fetcher(`/contacts/${id}/metadata`, { method: "PATCH", body: JSON.stringify(body) }),
};
