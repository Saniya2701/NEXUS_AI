# NEXUS AI: Multi-Agent Intelligent Assistant

> One Intelligent Workspace. Multiple Specialized Agents.

Windows users: follow [RUN_ME_FIRST.md](RUN_ME_FIRST.md).

## 1. Overview

NEXUS AI coordinates three specialized agents through a central orchestrator. It understands a request, runs real tools through the Model Context Protocol (MCP), and returns one consolidated answer with a trace of every step. Each person signs in to a private workspace with separate conversations and documents.

A single chatbot prompt mixes planning, tool use and writing. It is hard to see what happened, easy for a model to claim work it never did, and hard to add tools. NEXUS AI separates these jobs, calls tools through a standard protocol and shows the real execution sequence.

## 2. Features

**Accounts**
- Sign up, login, logout, optional remember me, show or hide password
- Password reset with a one-time recovery code (no email service needed)
- Account page: initials avatar, name, email, creation date, edit name, change password, new recovery code, delete account

**Conversations**
- Any number of separate chats, each with its own history and execution records
- New Chat, automatic title from the first message, search, rename, delete, clear messages
- Saved in SQLite, so they survive page reloads and server restarts
- Timestamps, loading indicator, agent and tool badges, error messages and retry

**Agents and tools**
- Research, Execution and Response agents with their own system prompts
- Real MCP server and client with tool discovery and execution
- Web search, safe calculator and document reader tools
- Live workflow events streamed from the backend

**Workspace**
- Overview with counts, recent chats and activity, agents, tools, MCP status and health
- Agent Activity, MCP Tools, Documents, Workflow History, Settings and Account pages
- Original 3D robot built in Three.js, with a CSS fallback
- Clearly labelled demo mode that works without an API key
- Responsive layout; fonts and libraries are stored locally

## 3. Technology stack

| Area | Technology |
|---|---|
| Language | Python 3.11 to 3.13 |
| Backend | FastAPI, Uvicorn, Pydantic |
| Database | SQLite (Python standard library) |
| Security | Argon2 through `argon2-cffi`, server-side sessions |
| AI | Google Gemini API through `google-genai` |
| Protocol | Official MCP Python SDK 2.x |
| Search | DDGS |
| PDF | pypdf |
| Frontend | HTML, CSS, JavaScript modules, Three.js |
| Tests | pytest |

## 4. Project structure

```text
nexus-ai/
  app/
    main.py            application factory, request protection
    config.py          environment settings
    database.py        SQLite schema and connections
    security.py        password hashing, tokens, attempt limiter
    api/               auth, chat and workspace routes, session dependency
    agents/            three agents, prompts, demo planner
    orchestrator/      central orchestrator
    mcp_client/        MCP client
    services/          auth, conversations, chat, Gemini, documents, workflow events
    models/            Pydantic schemas
    utils/             logging
  mcp_server/
    server.py          MCP server
    workspace.py       per-user document folder resolution
    tools/             web search, calculator, file reader
  frontend/
    index.html
    css/style.css
    js/                app, auth, chat, ui, execution, api, robot, markdown, icons
    assets/            logo, fonts, Three.js, licenses
  data/                sample document; user uploads go to data/users/
  storage/             the SQLite database is created here
  tests/               automated tests
  docs/                architecture, workflow, interview notes, demo script, samples
  .env.example
  requirements.txt
  pytest.ini
  run.py               single start command
```

## 5. Architecture

```mermaid
flowchart LR
    U[User] --> F[Web interface<br/>HTML CSS JavaScript Three.js]
    F -->|REST, NDJSON stream, session cookie| G[Request protection<br/>host, origin, size, headers]
    G --> A[FastAPI routes]
    A --> AU[Auth service<br/>Argon2 and sessions]
    A --> CH[Chat service]
    CH --> CS[Conversation service]
    CH --> O[Orchestrator]
    O --> R[Research Agent]
    O --> E[Execution Agent]
    O --> P[Response Agent]
    R --> L[LLM service]
    E --> L
    P --> L
    L --> GM[Google Gemini API]
    E --> C[MCP client]
    C <-->|MCP over stdio| S[MCP server process]
    S --> W[web_search]
    S --> K[calculator]
    S --> FR[file_reader]
    W --> I[Internet]
    FR --> X[(data/users/user id)]
    A --> X
    AU --> DB[(SQLite storage/nexus.db)]
    CS --> DB
```

More detail: [docs/architecture.md](docs/architecture.md)

## 6. The multi-agent system

Each agent is a language-model component with one role, its own system prompt and validated input and output. They do not talk to each other freely. The orchestrator runs them in a fixed order, which keeps behaviour predictable and easy to trace.

## 7. Agent responsibilities

| Agent | Input | Output | Responsibilities |
|---|---|---|---|
| Research | request, recent messages of this chat, document names | `ResearchPlan` | Identify intent, split tasks, select tools |
| Execution | plan, discovered tools | tool executions | Discover tools, prepare arguments, call them, handle errors |
| Response | request, plan, results | Markdown answer | Consolidate, cite sources, state limitations |

System prompts are in `app/agents/prompts.py` and visible on the Agent Activity page.

## 8. Orchestrator workflow

```mermaid
flowchart TD
    A[User request] --> B[Research Agent]
    B --> C{Tools needed?}
    C -->|yes| D[Execution Agent]
    D --> E[MCP tools]
    E --> F[Response Agent]
    C -->|no| F
    F --> G[Final answer and trace]
```

The orchestrator skips execution when no tool is needed, falls back visibly when the model fails, records every event and returns the final result. Saving to the database is done by the chat service, not by the agents. A run continues and is saved even if the browser is closed while it works.

More detail: [docs/workflow.md](docs/workflow.md)

## 9. MCP integration

- `mcp_server/server.py` is a standalone server built with `MCPServer` from the official SDK.
- `app/mcp_client/client.py` starts it as a subprocess and connects over stdio.
- Tools are discovered with `list_tools` and executed with `call_tool`.
- FastAPI starts the session on startup and closes it on shutdown.
- The signed-in user's document folder is sent as request metadata (`nexus/workspace`). It is not a tool argument, so neither the model nor the browser can choose it.
- The subprocess does not receive `GEMINI_API_KEY` or `GOOGLE_API_KEY`.
- Tool failures return as MCP error results and are shown to the user.

## 10. Tools

| Tool | Arguments | Returns | Safety |
|---|---|---|---|
| `web_search` | `query`, `max_results` (1 to 10) | titles, URLs, descriptions | Only http and https links, errors reported, nothing invented |
| `calculator` | `expression` | interpreted expression and result | Syntax tree evaluation without `eval`, size limits, division by zero handled |
| `file_reader` | `filename` | extracted text and metadata | Plain filenames inside the user's own folder, TXT, MD, PDF |

Percentages: `15% of 25000` is 3750. `200 + 10%` is 220, as on a desk calculator.

### Gemini integration

`app/services/llm_service.py` wraps the official SDK. The Research and Execution agents request JSON that matches a schema, which is validated with Pydantic. The Response Agent requests text. Timeouts, rate limits, invalid keys, unknown models and malformed output are classified. Temporary failures are retried once. A request with a web search makes three model calls; other requests make two.

**Demo mode** uses keyword rules to plan and a fixed template to reply. It does not reason or summarize. MCP communication and tools are real in both modes.

## 11. Authentication and security

| Topic | Implementation |
|---|---|
| Passwords | Argon2id hashes only. 8 to 128 characters with a letter and a number; a short list of common passwords is refused |
| Sessions | Random token in an `HttpOnly`, `SameSite=Strict` cookie. Only its SHA-256 hash is stored |
| Lifetime | 12 hours on the server (browser-session cookie), or 30 days with remember me |
| Revocation | Logout deletes the session. Password change and recovery sign out other sessions |
| Recovery | A recovery code is shown once at sign up and stored as a hash. Using it creates a new one |
| Guessing | 5 failed attempts in 5 minutes are refused with status 429 |
| Ownership | Every conversation, message, workflow and document query is scoped to the signed-in user. Other users' IDs return 404 |
| Requests | Unknown `Host` names and foreign `Origin` values are refused; body size is limited; uploads need a session before the body is read |
| Browser | Content Security Policy, escaped rendering, no secrets in web storage |
| Errors and logs | Validation errors do not echo input. Passwords, tokens, keys and message text are not logged |
| API key | Read from `.env` by the server only. No endpoint returns it |

The app is made for use on your own computer over `http://127.0.0.1`. Hosting it publicly would need HTTPS, `COOKIE_SECURE=true` and further hardening.

## 12. Chat and database architecture

```mermaid
erDiagram
    users ||--o{ sessions : has
    users ||--o{ conversations : owns
    users ||--o{ workflows : owns
    conversations ||--o{ messages : contains
    conversations ||--o{ workflows : records
    workflows |o--o{ messages : explains
    users {
        text id PK
        text full_name
        text email UK
        text password_hash
        text recovery_hash
        text created_at
        text updated_at
    }
    sessions {
        text token_hash PK
        text user_id FK
        text created_at
        text expires_at
    }
    conversations {
        text id PK
        text user_id FK
        text title
        text created_at
        text updated_at
    }
    messages {
        integer id PK
        text conversation_id FK
        text role
        text content
        text document
        text workflow_id FK
        text created_at
    }
    workflows {
        text id PK
        text user_id FK
        text conversation_id FK
        text status
        text created_at
        text record
    }
```

- The database is `storage/nexus.db`, created on first start, with foreign keys on and indexes on the lookup columns.
- Deleting a conversation removes its messages and workflow records. Deleting an account removes everything, including uploaded documents.
- The agents receive at most the last 8 messages of the current conversation, read from the database by user ID and conversation ID. The browser cannot supply history.
- Workflow history lists the latest 50 records. Clearing it removes traces but keeps messages.

## 13. Installation on Windows

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python run.py
```

Open http://127.0.0.1:8000. Full steps and troubleshooting: [RUN_ME_FIRST.md](RUN_ME_FIRST.md). On macOS or Linux, activate with `source .venv/bin/activate` and copy with `cp`.

## 14. Environment configuration

| Variable | Default | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | empty | Gemini key, server side only |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` | Model name |
| `DEMO_MODE` | `auto` | `auto`, `true` or `false` |
| `LLM_TIMEOUT_SECONDS` | 45 | Model timeout |
| `LLM_MAX_RETRIES` | 1 | Retries for temporary failures |
| `TOOL_TIMEOUT_SECONDS` | 40 | MCP call timeout |
| `MAX_UPLOAD_MB` | 5 | Upload limit |
| `SESSION_HOURS` | 12 | Session lifetime without remember me |
| `REMEMBER_DAYS` | 30 | Session lifetime with remember me |
| `COOKIE_SECURE` | `false` | Set `true` only behind HTTPS |
| `ENABLE_API_DOCS` | `false` | `true` serves `/docs` and `/openapi.json` |
| `HOST`, `PORT` | `127.0.0.1`, 8000 | Server address |
| `CORS_ORIGINS` | local port 8000 | Allowed browser origins; their host names are also accepted |

## 15. Getting a Gemini API key

1. Sign in at https://aistudio.google.com/apikey and create an API key.
2. Put it in `.env` as `GEMINI_API_KEY=your_key_here`, without quotes.
3. Restart `python run.py`. The top bar should show **Live** and the model name.

Never commit or share `.env`. If the model name is not accepted, set `GEMINI_MODEL` to one listed at https://ai.google.dev/gemini-api/docs/models.

## 16. Running

```powershell
python run.py
```

Create an account on the Sign Up page and save the recovery code. Press `Ctrl+C` to stop.

## 17. Testing

```powershell
python -m pytest -rs
```

The tests cover accounts, sessions, protected routes, conversation separation and cross-user denial, security limits, the three tools, real MCP communication with the server process, the agents, the orchestrator, uploads, and the Gemini SDK against a local stub server. Two tests marked `live` need real internet search or a real key and are reported as skipped when unavailable.

## 18. Example queries

- Calculate 15% of 25000.
- Find recent information about AI agents.
- Read my uploaded document and summarize it.
- Research the benefits of Python and calculate 20% of 5000.
- Hello, how are you?

## 19. API endpoints

All paths except health, register, login, recover and logout need the session cookie.

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/auth/register` | Create an account and sign in; returns the recovery code once |
| POST | `/api/auth/login` | Sign in |
| POST | `/api/auth/recover` | Reset the password with the recovery code |
| POST | `/api/auth/logout` | Sign out |
| GET | `/api/auth/me` | Current user |
| GET, PATCH | `/api/account` | View account, change name |
| POST | `/api/account/password` | Change password |
| POST | `/api/account/recovery-code` | Replace the recovery code |
| POST | `/api/account/delete` | Delete the account (password required) |
| GET, POST | `/api/conversations` | List or create conversations |
| GET, PATCH, DELETE | `/api/conversations/{id}` | Open, rename, delete |
| DELETE | `/api/conversations/{id}/messages` | Clear messages |
| POST | `/api/conversations/{id}/retry/stream` | Run the last question again |
| POST | `/api/chat` | Run a workflow |
| POST | `/api/chat/stream` | Same, with live events (NDJSON) |
| GET | `/api/overview` | Counts, recent activity, health, tools |
| POST | `/api/upload` | Upload a document |
| GET | `/api/documents` | List your documents |
| DELETE | `/api/documents/{filename}` | Delete a document |
| GET | `/api/tools` | Tools discovered through MCP |
| POST | `/api/tools/{name}/run` | Run one tool through MCP |
| GET | `/api/agents` | Agents and system prompts |
| GET, DELETE | `/api/history` | Read or clear workflow history |
| GET | `/api/health` | Mode, model, MCP status |

Chat request (omit `conversation_id` to start a new conversation):

```json
{"message": "Calculate 15% of 25000.", "conversation_id": null, "document": null}
```

The response contains `conversation_id`, `response`, `status`, `mode`, `plan`, `agents`, `tools`, `events`, `warnings` and `duration_ms`.

## 20. Known limitations

- No email service: a forgotten password can only be reset with the recovery code. Without it the account cannot be recovered.
- Designed for local use over plain HTTP. Sign up reveals whether an email already has an account, and attempt limits reset when the server restarts.
- Anyone who can read the project folder can read the database and uploaded files; they are not encrypted.
- Documents and history created by the earlier single-user version are not imported. Upload the documents again.
- All tool calls are planned before execution, so one tool cannot use another tool's output.
- Demo mode understands only simple phrasings.
- Web search depends on public search engines through DDGS and can be rate limited or blocked.
- Scanned PDFs need OCR, which is not included. Only the first 30,000 characters of a document are read.
- Documents are not indexed. There is no vector search.
- Text inside documents or web results could try to steer the model (prompt injection). The tools cannot write or delete anything.
- Language model answers can be wrong. Check sources and raw tool results.

## Third party assets

Three.js (MIT), Manrope font (SIL OFL) and Lucide icons (ISC). Licences are in `frontend/assets/licenses/`.
