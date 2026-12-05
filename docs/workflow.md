# Workflow

## Request sequence

```mermaid
sequenceDiagram
    participant U as Browser
    participant A as API and chat service
    participant D as SQLite
    participant O as Orchestrator
    participant R as Research Agent
    participant E as Execution Agent
    participant M as MCP Server
    participant P as Response Agent
    U->>A: POST /api/chat/stream with session cookie
    A->>D: check session and conversation owner
    A->>D: save the question
    D-->>A: recent messages of this conversation
    A->>O: request, history, documents, user folder
    O->>R: request, history, document names
    R-->>O: ResearchPlan
    alt plan needs tools
        O->>E: ResearchPlan
        E->>M: list_tools
        M-->>E: names and input schemas
        loop each task
            E->>M: call_tool
            M-->>E: result or error
        end
        E-->>O: tool executions
    end
    O->>P: request, plan, results
    P-->>O: final answer
    O-->>A: events as they happen, then the result
    A->>D: save the reply and workflow record
    A-->>U: event lines, then the result line
```

## Account flow

```mermaid
flowchart TD
    A[Sign Up] --> B[Argon2 hash stored, recovery code shown once]
    B --> C[Session cookie issued]
    L[Login] --> C
    C --> D[Dashboard and private APIs]
    D --> E[Logout or expiry]
    E --> L
    F[Forgot password] -->|email and recovery code| G[New password, other sessions ended]
    G --> L
```

## Failure handling

```mermaid
flowchart TD
    A[Research Agent] -->|Gemini fails| B[Keyword rules plan, warning shown]
    A --> C[Execution Agent]
    B --> C
    C -->|tool fails| D[Error recorded, other tasks continue]
    C --> F[Response Agent]
    D --> F
    F -->|Gemini fails| G[Raw tool results shown, warning shown]
    F --> H[Final answer]
    G --> H
```

## Workflow status

| Status | Meaning |
|---|---|
| completed | No warnings |
| partial | An answer was produced but a tool or model step failed |
| failed | Every tool call failed, or an unexpected error occurred |

## Event actors

`orchestrator`, `research`, `execution`, `mcp`, `tool:web_search`, `tool:calculator`, `tool:file_reader`, `response`. Each event has a status (`running`, `completed`, `failed`, `skipped`), a message and the elapsed time.
