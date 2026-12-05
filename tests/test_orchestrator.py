import asyncio

from app.mcp_client.client import MCPToolClient
from app.orchestrator.orchestrator import Orchestrator, WorkflowInput
from tests.conftest import FakeLLM, make_plan


def orchestrate(settings, llm, message):
    events = []

    async def scenario():
        client = MCPToolClient(settings.data_directory)
        orchestrator = Orchestrator(llm, client)
        try:
            return await orchestrator.run(WorkflowInput(message=message, conversation_id="c1"), events.append)
        finally:
            await client.stop()

    return asyncio.run(scenario()), events


def test_full_workflow_in_order(settings):
    response, events = orchestrate(settings, None, "Calculate 15% of 25000.")
    assert response.status == "completed" and response.mode == "demo"
    assert response.tools[0].result["result"] == "3750"
    assert [agent.name for agent in response.agents] == ["Research Agent", "Execution Agent", "Response Agent"]
    actors = [event.actor for event in events]
    assert actors.index("research") < actors.index("mcp") < actors.index("tool:calculator") < actors.index("response")
    assert events == response.events
    assert response.conversation_id == "c1"


def test_conversation_skips_tools(settings):
    response, events = orchestrate(settings, None, "Hello, how are you?")
    assert response.tools == [] and response.agents[1].status == "skipped"
    assert not any(event.actor == "mcp" for event in events)


def test_live_mode_with_mocked_llm(settings):
    llm = FakeLLM(plan=make_plan(("calculator", "20% of 5000")), text="The answer is 1000.")
    response, _ = orchestrate(settings, llm, "What is twenty percent of five thousand?")
    assert response.mode == "live" and response.response == "The answer is 1000."
    assert response.agents[0].reasoning_source == "gemini"
    assert response.tools[0].result["result"] == "1000"


def test_research_failure_falls_back_visibly(settings):
    llm = FakeLLM(failures={"ResearchPlan": "rate_limit", "ToolSelection": "rate_limit"})
    response, _ = orchestrate(settings, llm, "Calculate 2+2")
    assert response.status == "partial"
    assert response.agents[0].reasoning_source == "rules"
    assert any("keyword rules" in warning for warning in response.warnings)


def test_response_failure_shows_raw_results(settings):
    llm = FakeLLM(plan=make_plan(("calculator", "2+2")), failures={"text": "timeout"})
    response, _ = orchestrate(settings, llm, "2+2")
    assert "Language model unavailable" in response.response and "**4**" in response.response
    assert response.agents[2].status == "failed" and response.status == "partial"


def test_all_tools_failing_marks_workflow_failed(settings):
    response, _ = orchestrate(settings, None, "Calculate 1/0")
    assert response.status == "failed" and response.tools[0].status == "error"
