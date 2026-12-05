# Run Me First (Windows 10/11, VS Code, PowerShell)

You need Python 3.11, 3.12 or 3.13 and an internet connection for installation.

## 1. Extract the ZIP

Extract into a new, empty folder, not over an older copy. Right-click `NEXUS_AI_Complete_Final_Project.zip` and choose **Extract All**, or run this in the folder that contains the ZIP:

```powershell
Expand-Archive -Path .\NEXUS_AI_Complete_Final_Project.zip -DestinationPath .
cd .\nexus-ai
```

## 2. Open the folder in VS Code

```powershell
code .
```

If `code` is not recognised, open VS Code, choose **File > Open Folder** and select `nexus-ai`. Then open a terminal with **Terminal > New Terminal**. The terminal must be inside the folder that contains `run.py`.

## 3. Check Python

```powershell
py --list
py -3.11 --version
```

If you have 3.12 or 3.13 instead, use that number in the next step. If Python is missing, install it from https://www.python.org/downloads/ and tick **Add python.exe to PATH**.

## 4. Create the virtual environment

```powershell
py -3.11 -m venv .venv
```

## 5. Activate it

```powershell
.\.venv\Scripts\Activate.ps1
```

If PowerShell says that running scripts is disabled:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

The prompt now starts with `(.venv)`.

## 6. Install dependencies

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## 7. Create the .env file

```powershell
Copy-Item .env.example .env
```

If you already have a `.env` from an earlier copy, you can copy that file here instead. New settings have working defaults. Create a new `.venv` for this version, because it has new dependencies.

## 8. Add your Gemini API key

1. Create a key at https://aistudio.google.com/apikey
2. Open the file: `code .env`
3. Set `GEMINI_API_KEY=your_key_here` (no quotes, no spaces) and save.

| Setting | Meaning |
|---|---|
| `DEMO_MODE=auto` | Demo mode when the key is empty, live mode when a key exists |
| `DEMO_MODE=true` | Always demo mode |
| `DEMO_MODE=false` | Always live mode, chat is refused without a key |
| `GEMINI_MODEL` | Model name, default `gemini-3.1-flash-lite` |

You can skip the key at first. The app then runs in demo mode and shows a banner saying so. **For your submission and video, use a key**, because demo mode has no AI reasoning.

Never share or commit `.env`.

## 9. Start the application (one command)

```powershell
python run.py
```

## 10. Open it in the browser

Go to http://127.0.0.1:8000, choose **Sign Up**, and create an account. Save the recovery code that appears: it is the only way to reset a forgotten password.

The top bar of the workspace should show **Live: gemini-3.1-flash-lite** (or **Demo mode**) and **MCP connected, 3 tools**.

### How the MCP server is started and stopped

You never start it yourself. When FastAPI starts, the MCP client launches `python -m mcp_server.server` as a child process using the same Python interpreter, and talks to it over standard input and output (the MCP stdio transport). When you press `Ctrl+C`, FastAPI closes the MCP session and the child process exits. If the child process dies while the app is running, the request in progress fails and the next request starts a new one.

### Where your data is kept

Accounts and chats are in `storage\nexus.db`. Uploaded documents are in `data\users\`. To start again with an empty application, stop the server and run:

```powershell
Remove-Item .\storage\nexus.db* -ErrorAction SilentlyContinue
Remove-Item .\data\users -Recurse -Force -ErrorAction SilentlyContinue
```

This permanently deletes every account, chat and upload.

## 11. Run the tests

Press `Ctrl+C` first or open a second terminal and activate `.venv` there.

```powershell
python -m pytest -rs
```

`-rs` prints why any test was skipped. Two tests marked `live` skip when there is no internet search or no API key. To run only those after adding your key:

```powershell
python -m pytest -m live -rs
```

## 12. Check these before you submit

| Try this in AI Assistant | Expected |
|---|---|
| `Calculate 15% of 25000.` | calculator, 3750 |
| `Find recent information about AI agents.` | web_search with real links |
| Upload `docs/samples/sample_report.pdf`, then `Read my uploaded PDF and summarize it.` | file_reader, then a summary |
| `Research the benefits of Python and calculate 20% of 5000.` | web_search and calculator, 1000 |
| `Hello, how are you?` | reply with no tools |
| Click **New Chat**, ask something else, switch back | each chat keeps only its own messages |
| Rename and delete a chat | the list updates; delete asks first |
| Reload the page, then restart `python run.py` and reload | you stay signed in and chats are still there |
| Logout, then open http://127.0.0.1:8000/#/app/overview | the Login page |
| Create a second account | it sees none of the first account's chats or documents |

## 13. Troubleshooting

| Problem | Fix |
|---|---|
| `py` or `python` not recognised | Reinstall Python with **Add to PATH**, then reopen the terminal |
| `No module named ...` | Activate `.venv`, then repeat step 6 |
| Port 8000 already in use | Set `PORT=8001` and `CORS_ORIGINS=http://127.0.0.1:8001` in `.env`, restart, open port 8001 |
| Still in demo mode after adding the key | Check the file is named `.env` (not `.env.txt`), is beside `run.py`, then restart. Check `DEMO_MODE=auto` |
| "Gemini API rejected the API key" | Copy the key again without spaces, then restart |
| "rate limit or quota was reached" | Free keys have limits. Wait a minute. Each request makes two or three model calls |
| "model was not found" | Set `GEMINI_MODEL` to a model listed at https://ai.google.dev/gemini-api/docs/models |
| Web search fails or is rate limited | Check internet, wait, retry. College or office networks and some VPNs block search engines |
| MCP offline | Read the terminal log. Make sure you run `python run.py` from the project folder. Antivirus software can block child processes |
| Robot shows as a flat shape | WebGL is unavailable. Enable hardware acceleration in the browser settings. The app still works |
| "Too many failed attempts" | Wait five minutes, or restart the server |
| Forgot the password | Use **Forgot password?** with your recovery code |
| Signed out unexpectedly | The session expired. Tick **Remember me** to stay signed in for 30 days |
| Page opens but says "Invalid host header" | Open http://127.0.0.1:8000 or http://localhost:8000 |
| pip fails behind a proxy | Use another network, such as a mobile hotspot |
