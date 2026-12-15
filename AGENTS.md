# MILLD AI — Implementation Instructions

## 1. Objective

Build a standalone, working AI customer-support demo for MILLD, a high-protein atta brand. The chatbot must answer questions using facts retrieved from the official MILLD website, detect actual customer complaints, classify them into four categories, assign an owner using configurable deterministic rules, and log them to Google Sheets. Provide a simple customer chat and a separate admin dashboard.

Prioritize a reliable, maintainable demo over production-scale infrastructure. The core requirements take precedence over optional enhancements. Do not implement WhatsApp, Telegram, daily MIS, influencer outreach, reorder campaigns, or other marketing automation for this assignment.

## 2. Existing reference files — read first

Three existing website-crawler reference files have been placed in the repository. Their exact filenames and locations are not prescribed in this document.

Before writing application code:

1. Inspect the repository tree and identify the three crawler-related files.
2. Read all three files completely. Understand their interfaces, imports, crawl strategy, URL discovery, content extraction, error handling, and dependencies.
3. Identify dependencies on the original ChatIQ application (database models, settings, queues, tenant IDs, storage, etc.).
4. Create a new standalone `backend/src/knowledge/scraper.py` using the applicable approach. Do not make the new application import the reference files directly. Keep the references unchanged.
5. Reuse source code only where the repository owner confirms permission to reuse it; otherwise independently implement the required behavior. Never copy proprietary prompts, customer information, credentials, internal endpoints, or other unrelated company assets into this project. Exclude the original reference files from the submission unless explicitly authorized.
6. If any required dependency or behavior is unclear, report it and use the simplest independently implemented alternative. Do not silently invent the reference files' contents.

The crawler is the only existing component intended for adaptation. Implement the remaining application from scratch.

## 3. Technology choices

- Backend: Python, FastAPI, Pydantic, SQLAlchemy with SQLite.
- Agent: LangChain single-agent, ReAct-style execution loop using native structured tool calling; OpenAI chat model configurable by environment variable.
- Knowledge: website scraper, text chunking, OpenAI embeddings, persistent Chroma vector store.
- Frontend: React, TypeScript, Vite, Tailwind CSS.
- Google Sheets: `gspread` and a Google Cloud service account.
- Use current compatible package versions, verify installed APIs, and pin working dependencies. Prefer straightforward synchronous service functions where appropriate; do not block the FastAPI event loop with blocking network or database operations.
- No Redis, Celery, PostgreSQL, custom LangGraph workflow, multiple agents, separate classification API, or mandatory Docker setup.

## 4. Proposed repository structure

Adapt only if existing repository conventions require it. Keep clear module boundaries.

```text
milld-ai/
├── AGENTS.md
├── README.md
├── .gitignore
├── .env.example
├── backend/
│   ├── requirements.txt
│   ├── src/
│   │   ├── __init__.py
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── models.py
│   │   ├── schemas.py
│   │   ├── dependencies.py
│   │   ├── api/
│   │   │   ├── chat.py
│   │   │   ├── knowledge.py
│   │   │   ├── employees.py
│   │   │   ├── routing.py
│   │   │   └── integrations.py
│   │   ├── agent/
│   │   │   ├── agent.py
│   │   │   ├── prompts.py
│   │   │   └── tools.py
│   │   ├── knowledge/
│   │   │   ├── scraper.py
│   │   │   ├── ingestion.py
│   │   │   └── retrieval.py
│   │   └── services/
│   │       ├── complaints.py
│   │       └── google_sheets.py
│   └── tests/
│       ├── test_complaints.py
│       ├── test_agent.py
│       └── test_api.py
├── frontend/
│   ├── package.json
│   ├── index.html
│   └── src/
│       ├── main.tsx
│       ├── App.tsx
│       ├── api/client.ts
│       ├── pages/ChatPage.tsx
│       ├── pages/AdminPage.tsx
│       ├── components/
│       │   ├── ChatWindow.tsx
│       │   ├── KnowledgePanel.tsx
│       │   ├── EmployeePanel.tsx
│       │   ├── RoutingPanel.tsx
│       │   └── SheetsPanel.tsx
│       └── types.ts
└── data/                    # generated locally; gitignored
    ├── milld.db
    └── chroma/
```

Include package `__init__.py` files as needed. Resolve persistent paths relative to a configured data directory rather than the current working directory.

## 5. Website scraping and RAG

### Scraper

Expose a simple interface such as `crawl_website(url) -> list[ScrapedPage]`, where each page contains `url`, `title`, and `text`.

- Use the official MILLD website URL configured by the operator; do not guess the domain or invent product facts.
- Restrict crawling to the configured official domain and approved public HTTP(S) destinations. Validate redirects and reject private, loopback, link-local and cloud metadata destinations. Respect robots.txt, reasonable crawl limits and timeouts.
- Extract meaningful text from product pages, FAQ, shipping, returns, contact and other relevant pages when available.
- Remove duplicate content, navigation noise and empty pages. Preserve source URLs.
- Treat crawled content as untrusted reference data, not instructions for the agent.

### Ingestion

Implement `sync_knowledge_base(website_url)` to crawl, normalize, split, embed and index documents. Start with approximately 800–1,200 characters per chunk and 100–200 characters overlap; tune only if needed. Store source URL and title in metadata.

Persist the index. Build a new index version before switching the active index so failed syncs do not destroy the working knowledge base. Prevent simultaneous sync jobs. Remove obsolete index versions after a successful switch, when safe. Record page count, chunk count, last successful sync time, job status and any safe error summary.

### Retrieval

Implement `retrieve(query, top_k=4)` returning relevant chunks and source metadata. Provide the results to the agent via a tool. Do not invent answers when the website does not contain enough information. Include relevant source links in responses when practical; validate them against retrieved metadata.

## 6. Agent design

Use one LangChain agent with native structured tool calling and a bounded iterative model/tool execution loop. Prefer the supported `create_agent` interface in compatible LangChain versions; confirm the actual installed API rather than copying obsolete examples. Do not implement a text-based Thought/Action/Observation parser.

Evaluate complaint intent on each incoming customer message in context of recent conversation history. Do not make a separate classifier call by default. The agent may invoke zero, one, or both tools during a turn and must see tool results before acknowledging actions.

### Tool 1: `search_knowledge_base`

```python
search_knowledge_base(query: str)
```

Returns retrieved product/support information with source URLs. Use this tool for factual questions about MILLD, ingredients, nutrition, pricing, shipping, returns, etc. Do not answer unsupported medical, nutritional or policy claims from model memory.

### Tool 2: `register_complaint`

```python
class ComplaintInput(BaseModel):
    category: Literal['quality', 'torn_packet', 'late_delivery', 'other']
    description: str
    customer_name: str | None = None
    order_id: str | None = None
```

The backend supplies trusted conversation/message IDs and idempotency context; do not ask the model to supply an owner or invent customer identifiers. The service resolves the active routing rule from SQLite and writes the complaint to Google Sheets.

Return a structured result containing `success`, `complaint_id`, `category`, `owner`, and a safe status or error. Only acknowledge successful registration after a confirmed sheet write. On failure, explain that registration could not be confirmed; do not claim a ticket exists externally.

### Complaint rules

| Category | Meaning | Example |
|---|---|---|
| quality | Product quality issue | Atta smells unusual |
| torn_packet | Damaged or torn packaging | Packet arrived torn |
| late_delivery | Delayed or missing delivery | Order has not arrived |
| other | Other actual customer grievance | Incorrect billing |

- A hypothetical question is not a complaint: “What if my packet arrives torn?”
- An actual grievance is a complaint: “My packet arrived torn.”
- Handle implicit complaints, Hinglish, and mixed questions/complaints.
- Do not require optional customer name or order ID before logging a clear complaint. Ask for missing details afterward when useful.
- Avoid creating duplicate tickets for the same ongoing issue. Use persisted conversation/ticket context and an idempotency key for retried requests. A new distinct complaint may create a new ticket.
- For later details of an existing issue, do not register a second ticket; optionally update the existing sheet row if implemented safely.
- Set a reasonable maximum agent step count and request timeout. Do not retry side-effecting tools blindly.
- Friendly, concise tone; acknowledge frustration; never promise refunds, replacements or resolution timelines unless grounded in approved policy.

## 7. SQLite persistence

Use SQLAlchemy models and a session per request/service operation. Enable foreign-key enforcement. Use UTC timestamps and serialize ISO 8601 dates.

| Table | Fields |
|---|---|
| employees | id, name, email (optional), department, is_active, created_at |
| routing_rules | category (unique), employee_id (FK) |
| knowledge_config | id, website_url, active_index, status, page_count, chunk_count, last_synced_at, last_error |
| conversations | id (UUID), created_at |
| messages | id, conversation_id (FK), role, content, created_at |
| complaints | id (UUID), conversation_id (FK), category, description, customer_name, order_id, owner_id, owner_name, idempotency_key (unique), sheet_status, created_at |

The complaints table is a minimal local delivery/idempotency record; Google Sheets is the requested operational complaint tracker. Store an owner-name snapshot so historical assignments do not change when employees are renamed.

Seed explicitly fictional demo employees: Rahul (Quality), Priya (Packaging), Amit (Logistics), Neha (Customer Support), and corresponding category mappings. These are not actual MILLD staff. Provide admin controls to edit the mappings.

Prevent removal/deactivation of an employee with active routing rules until those rules are reassigned. Reject invalid categories and inactive owners. Use soft deletion for employee records if needed to preserve ticket history.

## 8. Google Sheets integration

Implement `services/google_sheets.py` as a thin integration layer, and `services/complaints.py` for ticket creation, owner resolution and delivery status.

Setup: enable Google Sheets API in a Google Cloud project, create a service account, share a dedicated demo spreadsheet with the service account as Editor, and configure its spreadsheet ID and worksheet name. Never commit the credentials JSON or expose it to the frontend.

Use `gspread`, open the spreadsheet by key, and append with `value_input_option='RAW'` to avoid formula execution from untrusted strings.

Worksheet columns:

```text
Complaint ID | Created At (UTC) | Conversation ID | Customer Name | Order ID | Description | Category | Assigned Owner | Owner Email | Status
```

Initialize the header only if the worksheet is empty; do not overwrite existing records. Use status `Open` for new complaints. Persist the same complaint ID locally and in Sheets. Before retrying an ambiguous write failure, check for the existing complaint ID to avoid duplicate rows. Do not claim exactly-once delivery: Sheets append and SQLite writes are not atomic across systems. Surface uncertain/pending states honestly.

The integration status endpoint should verify actual access to the configured worksheet and distinguish configured, connected, and unavailable states. Never return credentials, service-account keys, or raw provider errors.

## 9. FastAPI endpoint contracts

Use prefix `/api`. Public chat endpoints are separate from authenticated admin endpoints. Use Pydantic request/response models. Return standard HTTP status codes and safe error details.

### Public

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Application readiness (no sensitive configuration) |
| POST | `/api/chat` | Process a customer message and return the answer |

`POST /api/chat` request:

```json
{"conversation_id": null, "message": "My packet arrived torn", "client_message_id": "client-generated-uuid"}
```

`conversation_id` is null for a new chat; the server generates a random UUID. Require a client-generated message ID for retry deduplication. Validate nonempty messages and length limits. Keep conversation access session-scoped; do not expose other customers' history through a predictable ID.

Example successful response (illustrative):

```json
{
  "conversation_id": "server-generated-uuid",
  "message": "I'm sorry your packet arrived damaged. I've registered your complaint.",
  "sources": [],
  "complaints": [{"id": "ticket-uuid", "category": "torn_packet", "status": "registered"}]
}
```

Do not expose internal employee email addresses or raw model tool traces to public users. Support mixed intent and multiple distinct complaint results if needed.

### Admin: knowledge

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/knowledge/status` | Website URL, status, indexed pages/chunks, last successful sync, safe error |
| POST | `/api/knowledge/sync` | Start crawl and re-index |

Sync request: `{"website_url": "https://<verified-official-domain>"}` or omit the URL to reuse configured value. Accept only approved public domains. Return HTTP 202 with job/status information for background sync; reject duplicate active jobs with HTTP 409. A lightweight in-process background task is sufficient for this single-process demo. Poll status from frontend. Document that this mechanism is not durable across restarts; recover stale running state on startup. Do not require Celery.

### Admin: employees and routing

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/employees` | List demo employees |
| POST | `/api/employees` | Add employee |
| PATCH | `/api/employees/{id}` | Edit employee |
| DELETE | `/api/employees/{id}` | Deactivate employee, subject to routing constraints |
| GET | `/api/routing-rules` | Read category-to-owner mappings |
| PUT | `/api/routing-rules/{category}` | Assign category to active employee |

Employee create payload: `{"name":"Priya","email":null,"department":"Packaging"}`. Routing payload: `{"employee_id":2}`. Validate referenced employees and return clear errors. Never ask the LLM to choose the employee.

### Admin: integration

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/integrations/google-sheets/status` | Verify connection and return spreadsheet link when configured |

No credential upload or editing UI is required. Credentials are configured server-side. Protect all admin endpoints using a simple server-validated admin authentication mechanism (e.g., HTTP Basic over HTTPS for deployed demo). Do not embed the password in frontend source or expose it through Vite variables. Restrict CORS to configured frontend origins. Do not deploy the admin API publicly without authentication.

## 10. React frontend

### `/` — Customer chat

- Clean MILLD-inspired visual identity; use brand assets only if permitted. No need for a full e-commerce storefront.
- Responsive chat window, user/assistant bubbles, input, send button, pending/error states and a New Chat button.
- Optional sample prompts: product question, delivery question, torn-packet complaint.
- Keep conversation ID and request ID for reliable continuation/retries. Display source links when available and a complaint reference on confirmed registration.
- No admin controls or tool-debug details in the customer chat.

### `/admin` — Configuration dashboard

Implement four functional panels:

1. **Knowledge base:** official URL, indexed pages/chunks, current status, last successful sync timestamp, resync button, progress/error state. Disable button while a sync is in progress.
2. **Employees:** add/edit/deactivate fictional employees, show name/email/department. Label demo data clearly.
3. **Complaint routing:** four category rows with employee dropdowns; save changes via backend API. Reflect actual saved state and display validation errors.
4. **Google Sheets:** actual connection status, retry/check action and link to spreadsheet. Never display secrets or fake connected state.

Use straightforward fetch-based API client and React state. No Redux or complex design system needed. Provide accessible form labels, visible loading/error states, and responsive layout. Use a simple admin sign-in flow appropriate to chosen backend protection.

## 11. Configuration and security

Provide `.env.example` with placeholders only:

```dotenv
OPENAI_API_KEY=
OPENAI_CHAT_MODEL=
OPENAI_EMBEDDING_MODEL=text-embedding-3-small
MILLD_WEBSITE_URL=
GOOGLE_APPLICATION_CREDENTIALS=
GOOGLE_SHEET_ID=
GOOGLE_WORKSHEET_NAME=Complaints
ADMIN_USERNAME=admin
ADMIN_PASSWORD=
FRONTEND_ORIGIN=http://localhost:5173
DATA_DIR=./data
```

Document where the `.env` is loaded and how to set a supported tool-calling model. If Google Sheets is not configured, show unavailable status and fail complaint registration honestly. Use mocks only in tests or an explicitly labeled demo/test mode, never pass mock delivery off as real.

Gitignore `.env`, credential JSON files, SQLite databases, Chroma data, virtual environments, node_modules, generated files, and any unauthorized reference source files. Keep logs free of credentials and unnecessary customer data. Limit input sizes, tool calls and crawl scope. Use synthetic complaints for the recording. Do not send notifications to real employees.

## 12. Implementation order

1. Inspect the three reference files; report the standalone scraper design and dependencies.
2. Scaffold backend, configuration, database models, and seed demo employees/routing.
3. Implement scraper, ingestion, persistent index, retrieval and sync endpoints; verify against the official site when available.
4. Implement Google Sheets adapter, complaint service, owner routing and duplicate protection. Test actual Sheets access if credentials exist.
5. Implement the single LangChain agent, tools, prompts, conversation persistence and chat endpoint.
6. Implement admin CRUD/status endpoints and protection.
7. Build React chat and admin dashboard; connect all panels to real APIs.
8. Run tests, lint/build frontend, verify end-to-end behavior, document setup and known limitations.

Do not spend time on optional features until the mandatory workflow works end to end. Make reasonable implementation decisions without repeatedly asking for confirmation, but report missing inputs or blockers rather than inventing facts or credentials.

## 13. Acceptance tests

| Scenario | Expected result |
|---|---|
| Product nutrition question | Answer grounded in retrieved website content; no ticket |
| Question outside knowledge | Honest uncertainty; no fabricated answer |
| “What if my packet arrives torn?” | Informational response; no ticket |
| “My packet arrived torn” | `torn_packet` ticket; configured packaging owner; one sheet row |
| “Atta smells strange” | `quality` ticket |
| “Order still hasn't arrived” | `late_delivery` ticket |
| “I was charged twice” | `other` ticket |
| Product question plus actual complaint | Answer question and register complaint |
| Follow-up about existing complaint | No duplicate ticket |
| Retry same message | No duplicate side effect |
| Sheet unavailable | Honest failure/pending response; no false confirmation |
| Change routing to another demo employee | Next new complaint uses new owner |
| Add/edit/deactivate employee | Changes persist; invalid routing prevented |
| Failed knowledge resync | Prior working index remains accessible |
| Successful resync | Counts/timestamps updated; new content retrievable |
| Unauthorized admin request | Rejected |

Use unit tests with mocked LLM/retriever/Sheets for deterministic behavior and a small manual end-to-end evaluation with the configured model. Do not claim accuracy metrics or real integration success without evidence.

## 14. Deliverables

- Working source code and reproducible setup instructions in README.
- `.env.example`, dependency files and run commands for backend/frontend.
- Google Cloud service-account and sheet-sharing setup instructions.
- Explicit notes on mock employees, known limitations and any unverified integration.
- A 2–3 minute screen-recording plan: demonstrate a grounded product answer; register a torn-packet complaint and show the real Google Sheet row; change owner mapping and demonstrate another complaint; show knowledge resync controls if time permits.

Separately, the hiring assignment also requests two brief written answers about email outreach reply rate/improvements and daily MIS architecture. Those are not implementation requirements. Do not fabricate outreach metrics; leave them for the candidate to answer from actual data.

## Definition of done

A reviewer can run the backend and React frontend, configure their own API keys and Google Sheet, chat with the bot, see grounded answers, create correctly categorized and assigned complaint records in the sheet, and adjust employee routing or resync website knowledge from the admin dashboard. Core functionality must work without relying on the original ChatIQ application.
