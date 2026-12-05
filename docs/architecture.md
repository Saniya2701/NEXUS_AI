# Architecture

## Components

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

## Layers

| Layer | Location | Responsibility |
|---|---|---|
| Interface | `frontend/` | Pages, chat, live status, 3D robot |
| API | `app/main.py`, `app/api/` | Request protection, routes, validation, streaming |
| Orchestration | `app/orchestrator/` | Order of agents, fallbacks, status |
| Agents | `app/agents/` | One job each, one system prompt each |
| Services | `app/services/` | Accounts, conversations, chat runs, Gemini calls, documents, events |
| Data | `app/database.py`, `app/security.py` | SQLite schema, hashing, session tokens |
| Protocol | `app/mcp_client/`, `mcp_server/` | MCP session and tools |

## Design decisions

- The MCP server is a separate process, so tools are reached only through the protocol.
- One MCP session is opened at startup and reused. A background task owns it so it is opened and closed in the same task.
- Agents exchange validated Pydantic objects, not free text.
- The calculator parses an expression tree and never calls `eval`.
- Calculator expressions and filenames come from the research plan and cannot be changed by the Execution Agent.
- The API binds to `127.0.0.1`. Every private route resolves the user from a server-side session.
- Ownership is checked in the database queries, so another user's ID behaves like a missing one.
- Chat history sent to the agents is read from the database, never accepted from the browser.
- The user's document folder travels to the MCP server as request metadata, outside the tool arguments.

## Data model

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
