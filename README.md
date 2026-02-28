# Relationship Intelligence System

AI-driven relationship analytics with human-in-the-loop approval pipeline.

---

## Architecture

```
INA → PRA → ADA → RHSA → IRA → [UAG GATE] → EBA
```

- **INA** — Ingestion & Normalization Agent
- **PRA** — Pattern Recognition Agent
- **ADA** — Anomaly Detection Agent
- **RHSA** — Relationship Health Scoring Agent
- **IRA** — Insight & Recommendation Agent (LLM core)
- **UAG** — User Approval Gateway (HITL enforcement)
- **EBA** — Execution Broker Agent

---

## Quick Start (No Docker)

### Prerequisites
- Python 3.11+
- Node.js 20+
- An Anthropic API key

### 1. Backend

```bash
cd backend

# Copy and configure env
cp .env.example .env
# Edit .env — set ANTHROPIC_API_KEY=sk-ant-...

# Create virtual environment
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Start the API server
uvicorn main:app --reload --port 8000
```

API will be live at: http://localhost:8000
Interactive docs: http://localhost:8000/docs

### 2. Frontend

```bash
cd frontend

# Install dependencies
npm install

# Start dev server
npm run dev
```

Dashboard at: http://localhost:3000

### 3. First Use

1. Open http://localhost:3000
2. The system auto-seeds demo data (5 contacts, ~100 events)
3. Click **Run Pipeline** in the top bar — this triggers the full agent chain
4. Navigate to **Proposals** to review AI-generated action recommendations
5. Approve/modify/reject — the HITL gate requires your explicit decision

---

## Quick Start (Docker)

```bash
# Set your API key
export ANTHROPIC_API_KEY=sk-ant-...

# Start everything
docker compose up --build

# Frontend: http://localhost:3000
# Backend API: http://localhost:8000
# API docs: http://localhost:8000/docs
```

---

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | /api/v1/dashboard | Portfolio overview |
| GET | /api/v1/contacts | List all contacts |
| GET | /api/v1/contacts/{id} | Contact detail + analytics |
| POST | /api/v1/pipeline/run | Trigger analysis pipeline |
| GET | /api/v1/proposals | List proposals |
| POST | /api/v1/proposals/{id}/approve | **HITL gate** — approve/reject/modify/defer |
| POST | /api/v1/proposals/{id}/revoke | Revoke within 60s window |
| GET | /api/v1/insights | List insights |
| POST | /api/v1/events/ingest | Ingest raw communication events |

---

## Human-in-the-Loop Enforcement

Every action proposal follows this lifecycle:

```
GENERATED → PENDING_APPROVAL
                ↓ (user decision required)
    ┌───────────┼───────────┐
  APPROVED   REJECTED    DEFERRED
    ↓
  DISPATCHING (60s revocation window)
    ↓
  DISPATCHED | REVOKED | FAILED
```

Dispatch is blocked by cryptographic token validation:
- Token contains: proposal_id + content_hash + approver_id + timestamp + HMAC signature
- If content changes after approval, token is invalid
- Dispatch cannot happen without a valid token issued by the UAG

---

## Ingest Your Own Data

```bash
curl -X POST http://localhost:8000/api/v1/events/ingest \
  -H "Content-Type: application/json" \
  -d '{
    "events": [
      {
        "contact_name": "Alice Johnson",
        "contact_email": "alice@example.com",
        "timestamp": "2025-10-01T14:30:00Z",
        "direction": "inbound",
        "channel": "email",
        "subject": "Follow up on proposal",
        "body": "Hi, thanks for the proposal. Looking forward to next steps.",
        "response_latency_hours": 4.5
      }
    ]
  }'
```

After ingesting, run the pipeline to compute scores and insights.
