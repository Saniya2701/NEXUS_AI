import asyncio

from app.mcp_client.client import MCPToolClient, _server_environment


def run_with_client(directory, action):
    async def scenario():
        client = MCPToolClient(directory)
        await client.start()
        try:
            return await action(client)
        finally:
            await client.stop()

    return asyncio.run(scenario())


def test_discovers_three_tools(settings):
    tools = run_with_client(settings.data_directory, lambda client: client.list_tools())
    assert {tool.name for tool in tools} == {"web_search", "calculator", "file_reader"}
    assert all("properties" in tool.input_schema for tool in tools)


def test_calls_calculator_and_file_reader(settings):
    async def action(client):
        return (
            await client.call_tool("calculator", {"expression": "15% of 25000"}),
            await client.call_tool("file_reader", {"filename": "notes.txt"}),
        )

    calculation, document = run_with_client(settings.data_directory, action)
    assert calculation[0] and calculation[1]["result"] == "3750"
    assert document[0] and "120000" in document[1]["text"]


def test_tool_errors_travel_over_the_protocol(settings):
    async def action(client):
        return [
            await client.call_tool("calculator", {"expression": "1/0"}),
            await client.call_tool("file_reader", {"filename": "../.env"}),
            await client.call_tool("calculator", {}),
            await client.call_tool("missing_tool", {}),
            await client.call_tool("web_search", {"query": " "}),
        ]

    outcomes = run_with_client(settings.data_directory, action)
    assert all(not succeeded and error for succeeded, _, error, _ in outcomes)
    assert "Division by zero" in outcomes[0][2]
    assert "Access denied" in outcomes[1][2]


def test_client_reconnects_after_being_stopped(settings):
    async def action(client):
        await client.stop()
        assert not client.is_connected
        return await client.call_tool("calculator", {"expression": "1+1"})

    assert run_with_client(settings.data_directory, action)[1]["result"] == "2"


def test_workspace_travels_outside_the_tool_arguments(settings):
    identifier = "a" * 32
    folder = settings.data_directory / "users" / identifier
    folder.mkdir(parents=True)
    (folder / "own.txt").write_text("Private workspace text", encoding="utf-8")

    async def scenario():
        client = MCPToolClient(settings.data_directory)
        try:
            tools = await client.list_tools()
            inside = await client.call_tool("file_reader", {"filename": "own.txt"}, identifier)
            outside = await client.call_tool("file_reader", {"filename": "own.txt"})
            invalid = await client.call_tool("file_reader", {"filename": "notes.txt"}, "../..")
            return tools, inside, outside, invalid
        finally:
            await client.stop()

    tools, inside, outside, invalid = asyncio.run(scenario())
    schema = next(tool for tool in tools if tool.name == "file_reader").input_schema
    assert set(schema["properties"]) == {"filename"}
    assert inside[0] and "Private workspace" in inside[1]["text"]
    assert not outside[0] and not invalid[0]


def test_server_process_does_not_receive_api_keys(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "secret")
    monkeypatch.setenv("GOOGLE_API_KEY", "secret")
    environment = _server_environment(tmp_path)
    assert "GEMINI_API_KEY" not in environment and "GOOGLE_API_KEY" not in environment
