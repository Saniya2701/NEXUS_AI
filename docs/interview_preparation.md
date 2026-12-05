# Interview Preparation

## What is a multi-agent system?
A system where several agents, each with a focused role, work together on one request. In NEXUS AI one agent plans, one executes tools and one writes the answer.

## Why did we use three agents?
Each step needs different instructions and different output. Planning needs strict JSON, execution needs tool schemas, and answering needs readable text. Separating them makes prompts shorter, testing easier and failures easier to locate. The cost is more model calls and more delay.

## Are these really agents?
Be honest here. Each is an LLM-backed component with its own role, prompt, input and validated output. They do not run autonomously or talk to each other freely. The orchestrator controls them in a fixed pipeline, which is predictable and easy to debug.

## What is an orchestrator?
The coordinator in `app/orchestrator/orchestrator.py`. It calls the agents in order, passes data between them, skips execution when no tool is needed, applies fallbacks, records events and builds the final response. It does no reasoning itself.

## What is MCP?
The Model Context Protocol is an open standard for connecting AI applications to tools and data. A server publishes tools with names, descriptions and input schemas. A client discovers and calls them using JSON-RPC messages over a transport such as stdio or HTTP.

## Difference between MCP and ordinary function calling
Function calling is how a model asks for a function to be run. The functions are usually defined inside the same application. MCP standardises how an application finds and runs tools provided by a separate server, so the same server can be reused by other MCP clients. They can be used together. In this project the Execution Agent receives MCP schemas, asks Gemini for structured JSON describing search calls, validates it, and performs the calls through MCP. It does not use Gemini's native function calling feature.

## How does the MCP client communicate with the MCP server?
At startup the client launches the server as a child process. Messages travel over the process's standard input and output. The SDK negotiates the protocol version, then the client sends requests and the server replies. Logs go to standard error so they do not corrupt the message stream.

## How are tools discovered?
The client calls `list_tools`. The server returns each tool's name, title, description and JSON input schema, generated from the Python type hints. The MCP Tools page shows exactly this result.

## How does the Research Agent select tools?
Its system prompt describes the three tools and when to use them. Gemini returns a `ResearchPlan` with tasks, each naming a tool and an input. Pydantic validates it. The code then drops empty tasks, limits their number and rejects filenames that do not exist. In demo mode, keyword rules in `rule_planner.py` do this instead.

## How does the Execution Agent execute tasks?
It discovers tools through MCP. For web search it asks Gemini to refine the arguments against the discovered schema and validates them. Calculator expressions and filenames stay exactly as planned, so no extra model call is made for them. It calls each tool through MCP, records success or error and continues if one fails.

## How does the Response Agent consolidate results?
It receives the request, the plan and every tool result as JSON. Its prompt requires it to use only those results, cite search links, report failures and treat tool text as untrusted data.

## How is Gemini integrated?
Through the official `google-genai` SDK in `llm_service.py`. The key and model come from `.env`. Planning calls use `response_mime_type="application/json"` with a JSON schema. Calls are asynchronous with a timeout.

## What happens if the LLM API fails?
Errors are classified as timeout, rate limit, authentication, model not found, unavailable or invalid output. Temporary ones are retried once. If planning still fails, keyword rules create the plan. If answering fails, the raw tool results are shown. In both cases the user sees a warning and the status is partial or failed.

## How are errors handled?
Tools raise clear input errors that travel back as MCP error results. The API validates requests with Pydantic and returns codes such as 400, 413, 415, 422 and 503. The interface shows messages and a retry button. A broken MCP connection is reset and reopened on the next request.

## How do you prevent unsafe behaviour?
The calculator walks a syntax tree and allows only arithmetic. The file reader accepts plain filenames inside one directory. Uploads are checked for extension, content type, content and size. The interface escapes all text before rendering. The API key never leaves the server.

## Can prompt injection happen?
Yes, a web page or document could contain instructions. The prompt tells the model to treat tool text as data, filenames and expressions are locked to the plan, and the tools cannot write or delete anything. This reduces risk but does not remove it.

## How are the live statuses produced?
Every step emits an event in the backend. `/api/chat/stream` sends each event as one line of JSON. The pipeline panel and the robot react to these events. The robot holds each pose briefly so fast steps remain visible.

## What are the limitations?
No chaining between tools, no OCR, no vector search, no email-based password reset, local plain-HTTP use only, dependence on external search and model quotas, and a fixed agent pipeline.

## What would you improve next?
Let the Execution Agent run tools step by step so later calls can use earlier results, add document retrieval with embeddings, and add HTTPS, email verification and shared rate limiting before deployment.

## How are passwords stored?
Only as Argon2id hashes, which are deliberately slow and salted. The plain password is never saved or logged.

## How do sessions work?
At login the server creates a random token, puts it in an HttpOnly, SameSite=Strict cookie and stores only its SHA-256 hash with an expiry time. Page scripts cannot read the cookie, and logout deletes the server record.

## Why not JWT?
Server-side sessions can be revoked immediately on logout, password change or account deletion. This app has one server and a local database, so a signed stateless token gives no benefit here.

## How do you stop one user reading another's chats?
The user is taken from the session, never from the request body. Every query filters by that user ID, so a guessed conversation ID returns 404. Tests try this for open, rename, delete, clear, retry and posting.

## How are documents kept private through MCP?
Each user has a folder named by their ID. The API passes the ID as MCP request metadata, which is not part of the tool's arguments, and the server validates its format.

## How do chats stay independent?
Each message belongs to one conversation. Only the last 8 messages of that conversation are given to the agents.

## How does password recovery work without email?
A recovery code is generated at sign up, shown once and stored as a hash. Entering it with the email allows a new password and replaces the code.

## Tip
You must be able to explain the code in your own words, and follow the company's rules about AI assistance. Read `orchestrator.py`, the three agents, `client.py` and `server.py` and trace one request through them before the interview.
