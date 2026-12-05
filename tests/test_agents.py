import asyncio

import pytest

from app.agents.execution_agent import ExecutionAgent
from app.agents.research_agent import ResearchAgent
from app.agents.response_agent import ResponseAgent
from app.agents.rule_planner import build_rule_plan
from app.mcp_client.client import MCPToolClient
from app.models.schemas import ToolExecution, ToolSelection
from app.services.workflow_service import WorkflowRun
from tests.conftest import FakeLLM, make_plan

DOCUMENTS = ["report.pdf", "notes.txt"]


@pytest.mark.parametrize(
    ("message", "tools"),
    [
        ("Find recent information about AI agents.", ["web_search"]),
        ("Calculate 15% of 25000.", ["calculator"]),
        ("Read my uploaded PDF and summarize it.", ["file_reader"]),
        ("Research the benefits of Python and calculate 20% of 5000.", ["web_search", "calculator"]),
        ("Hello, how are you?", []),
        ("What is (4 + 6) * 3?", ["calculator"]),
        ("The event runs 2025-2026, tell me about it", []),
    ],
)
def test_demo_planner_routes_requests(message, tools):
    assert [task.tool for task in build_rule_plan(message, DOCUMENTS).tasks] == tools


def test_demo_planner_picks_matching_document():
    assert build_rule_plan("Summarize my PDF", ["a.txt", "b.pdf"]).tasks[0].tool_input == "b.pdf"


def test_research_agent_validates_llm_plan():
    llm = FakeLLM(plan=make_plan(("none", ""), ("file_reader", "invented.pdf"), ("calculator", "1+1")))
    plan = asyncio.run(ResearchAgent(llm).plan("read it", [], DOCUMENTS))
    assert [(task.id, task.tool, task.tool_input) for task in plan.tasks] == [(1, "file_reader", ""), (2, "calculator", "1+1")]
    assert "report.pdf" in llm.prompts[0]


def run_execution(settings, llm, plan):
    async def scenario():
        client = MCPToolClient(settings.data_directory)
        run = WorkflowRun()
        try:
            agent = ExecutionAgent(llm, client)
            return await agent.execute("request", plan, run), run
        finally:
            await client.stop()

    return asyncio.run(scenario())


def test_execution_agent_runs_tools_through_mcp(settings):
    executions, run = run_execution(settings, None, make_plan(("calculator", "6*7"), ("file_reader", "notes.txt")))
    assert [execution.status for execution in executions] == ["success", "success"]
    assert executions[0].result["result"] == "42"
    assert any(event.actor == "mcp" and "Discovered 3 tools" in event.message for event in run.events)


def test_execution_agent_validates_llm_selection(settings):
    selection = ToolSelection(calls=[
        {"task_id": 1, "tool_name": "calculator", "arguments_json": '{"expression": "999"}'},
        {"task_id": 2, "tool_name": "file_reader", "arguments_json": '{"filename": "../.env"}'},
        {"task_id": 9, "tool_name": "calculator", "arguments_json": '{"expression": "1"}'},
    ])
    executions, _ = run_execution(settings, FakeLLM(selection=selection),
                                  make_plan(("calculator", "6*7"), ("file_reader", "notes.txt")))
    assert [execution.arguments for execution in executions] == [{"expression": "6*7"}, {"filename": "notes.txt"}]


def test_execution_agent_accepts_a_refined_search_query(settings):
    selection = ToolSelection(calls=[{"task_id": 1, "tool_name": "web_search", "arguments_json": '{"query": "refined query"}'}])
    executions, _ = run_execution(settings, FakeLLM(selection=selection), make_plan(("web_search", "query")))
    assert executions[0].arguments == {"query": "refined query"}


def test_execution_agent_skips_llm_when_inputs_are_locked(settings):
    llm = FakeLLM()
    run_execution(settings, llm, make_plan(("calculator", "1+1")))
    assert llm.prompts == []


def test_execution_agent_reports_missing_document(settings):
    executions, run = run_execution(settings, None, make_plan(("file_reader", "")))
    assert executions[0].status == "error" and "Upload" in executions[0].error
    assert run.warnings


def test_response_agent_demo_reply_is_labelled_and_honest():
    failed = ToolExecution(task_id=1, tool="web_search", arguments={}, status="error", error="offline")
    reply = asyncio.run(ResponseAgent(None).respond("q", [], make_plan(), [failed]))
    assert "Demo mode" in reply and "failed" in reply and "offline" in reply


def test_response_agent_sends_results_to_llm():
    llm = FakeLLM(text="done")
    success = ToolExecution(task_id=1, tool="calculator", arguments={}, status="success", result={"result": "42"})
    assert asyncio.run(ResponseAgent(llm).respond("q", [], make_plan(("calculator", "6*7")), [success])) == "done"
    assert '"result": "42"' in llm.prompts[0]
