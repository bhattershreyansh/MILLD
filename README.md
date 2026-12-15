# MILLD AI support demo

The customer chat runs at `http://localhost:5173/`. Open `/admin` to sync website knowledge, manage fictional employees, change complaint routing, and check Google Sheets access.

## Local setup

Install Python 3.13, uv, and Node.js 22 or later. Copy `.env.example` to `.env` at the repository root and set the operator-approved website URL (for this demo, `https://milld.com/`), an OpenAI API key, and a strong admin password. Use a chat model that supports structured tool calling, such as the default `gpt-4o-mini`. The backend loads the root `.env` and optionally `backend/.env`, with process environment variables taking precedence.

```sh
cp .env.example .env
cd backend
uv sync --locked
uv run --locked uvicorn src.main:app --host 127.0.0.1 --port 8000
```

In a second terminal, from the repository root:

```sh
cd frontend
npm ci
npm run dev
```

Sign in at `/admin` with the credentials from `.env` and click **Sync Knowledge Base**. You can sync without scanning first, or scan and choose sections. For the demo, prioritize products, support pages, and policies. The sync status exposes the last successful counts and a failure reason if the next sync fails. The prior index remains available after a failed crawl or embedding operation.

The job runs in the API process. Use one worker for the demo. If the process restarts mid-sync, startup marks the interrupted job failed so it can be rerun. Keep the admin API on localhost or serve it over HTTPS with authentication in any deployed demo.

## Google Sheets

1. Enable the Google Sheets API in a Google Cloud project and create a service account with a JSON key. Keep the key outside the repository and put its absolute path in `GOOGLE_APPLICATION_CREDENTIALS`.
2. Create a dedicated demo spreadsheet and share it with the service account email as **Editor**. Add a worksheet named `Complaints` or set `GOOGLE_WORKSHEET_NAME` to your chosen worksheet name.
3. Copy the spreadsheet ID from the URL into `GOOGLE_SHEET_ID`, then restart the backend and check the connection in `/admin`. Begin with an empty worksheet so the application can initialize the header.
4. Use synthetic customer details. Rahul, Priya, Amit and Neha are fictional demo employees. The app sends no employee notifications.

## Troubleshooting a failed crawl

Run these from the machine or container running FastAPI:

```sh
curl -IL https://milld.com/
curl -fsSL https://milld.com/robots.txt
```

Check the admin error for DNS, HTTP, robots, or selection problems. For a quick retry, reload the dashboard and start a sync without section selection. Keep `MILLD_WEBSITE_URL` set to the official domain before restarting FastAPI. If the dashboard reports exhausted OpenAI credits or quota, add API credits or switch to an API key from a project with available quota, restart the backend, and sync again. Keep the existing SQLite and Chroma data.

## Quality checks and limitations

Run `uv run --locked pytest -q` in `backend/` and `npm run build` in `frontend/`. The automated suite covers database seeding and scraper behavior. The full complaint acceptance matrix still needs automated coverage, including mixed intent, failed Sheets delivery, and routing changes.

Conversation history helps the model recognize follow-ups. The current implementation can create duplicate complaint rows if a first-turn response is lost and the client retries without a conversation ID. Concurrent delivery and ambiguous failures also need further verification. SQLite and Sheets do not share a transaction.

## Recording plan

- **0:00–0:35** Ask a product nutrition question and open a cited official product page.
- **0:35–1:20** Send a synthetic torn-packet complaint, show its confirmed reference, then find the matching row and assigned owner in the demo sheet.
- **1:20–2:05** Change the packaging owner in the admin Routing panel. Start a new chat, report another synthetic torn packet, and show the new owner in the sheet.
- **2:05–2:30** Show website sync controls, page and chunk counts, and the latest successful sync timestamp.
