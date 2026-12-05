# Demo Video Script (about 5 minutes)

Before recording: add your Gemini key, run `python run.py`, create a demo account, confirm the top bar shows **Live** and **MCP connected, 3 tools**, test web search once, and delete the test chats.

| Time | Show | Say |
|---|---|---|
| 0:00 | Landing page and robot | "Hello, I am a final year Computer Science student. This is NEXUS AI, a multi-agent assistant with MCP tool integration." |
| 0:20 | Features section | "A single chatbot mixes planning, tool use and writing, and it is hard to verify. NEXUS AI separates these jobs and shows every step." |
| 0:40 | Architecture section | "The browser talks to FastAPI. A central orchestrator runs the agents. Tools live in a separate MCP server process connected over stdio." |
| 1:05 | Agent Activity, open one system prompt | "The Research Agent returns a validated JSON plan. The Execution Agent discovers and runs tools. The Response Agent writes the answer from real results only." |
| 1:30 | MCP Tools page, run the calculator | "These tools are discovered live using list_tools. This form runs call_tool through the same MCP client the agents use." |
| 1:55 | Assistant: `Find recent information about AI agents.` | "The pipeline on the right is driven by backend events. The Research Agent chose web search, and these links come from the tool result." Open one link. |
| 2:30 | Assistant: `Calculate 15% of 25000.` | "Here the calculator is chosen. The result is 3750. It parses the expression safely without eval." |
| 2:50 | Documents: upload `docs/samples/sample_report.pdf`, click Summarize | "The upload is validated, then the File Reader tool extracts the text through MCP and Gemini summarizes it." |
| 3:25 | Assistant: `Research the benefits of Python and calculate 20% of 5000.` and open the trace | "One request becomes two tasks. The trace shows each agent and tool with timings." |
| 3:55 | New Chat, switch between chats, rename one | "Each conversation is saved separately in SQLite, and the agents only see the current chat." |
| 4:20 | Account page, Logout, then Login | "Passwords are hashed with Argon2, sessions are held on the server, and each user sees only their own data." |
| 4:45 | Workflow History | "Errors such as rate limits are shown honestly, with fallbacks. Limitations include no tool chaining and no OCR. Thank you." |

If a live service fails while recording, say what happened, wait a minute and record that part again.
