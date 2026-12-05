import pytest

from app.config import Settings
from app.models.schemas import ResearchPlan, ToolSelection
from app.services.llm_service import LLMError


class FakeLLM:
    model = "fake-model"

    def __init__(self, plan: ResearchPlan | None = None, selection: ToolSelection | None = None,
                 text: str = "Fake final answer", failures: dict | None = None) -> None:
        self.plan = plan
        self.selection = selection or ToolSelection(calls=[])
        self.text = text
        self.failures = failures or {}
        self.prompts: list[str] = []

    async def generate_structured(self, system_prompt, user_prompt, schema):
        self.prompts.append(user_prompt)
        if schema.__name__ in self.failures:
            raise LLMError(self.failures[schema.__name__], f"Simulated {self.failures[schema.__name__]}")
        return self.plan.model_copy(deep=True) if schema is ResearchPlan else self.selection

    async def generate_text(self, system_prompt, user_prompt):
        self.prompts.append(user_prompt)
        if "text" in self.failures:
            raise LLMError(self.failures["text"], f"Simulated {self.failures['text']}")
        return self.text


@pytest.fixture
def settings(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "notes.txt").write_text("The pilot budget is 120000 INR.", encoding="utf-8")
    return Settings(_env_file=None, gemini_api_key="", demo_mode="true", cors_origins="http://testserver", data_directory=data,
                    storage_directory=tmp_path / "storage", max_upload_mb=1)


def make_plan(*tasks) -> ResearchPlan:
    return ResearchPlan(
        intent="test", summary="test plan", required_information=[], needs_tools=bool(tasks),
        tasks=[{"id": index, "description": tool, "tool": tool, "tool_input": value}
               for index, (tool, value) in enumerate(tasks, start=1)],
    )
