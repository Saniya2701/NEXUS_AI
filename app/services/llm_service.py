import asyncio
from typing import Any, TypeVar

from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from app.config import Settings
from app.utils.logger import get_logger

logger = get_logger("llm")

SchemaType = TypeVar("SchemaType", bound=BaseModel)

RETRYABLE_KINDS = ("rate_limit", "unavailable", "invalid_response")
RETRY_DELAY_SECONDS = 2.0


class LLMError(RuntimeError):
    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind


class LLMService:
    def __init__(self, settings: Settings, client: Any = None) -> None:
        self.model = settings.gemini_model
        self._timeout = settings.llm_timeout_seconds
        self._max_retries = settings.llm_max_retries
        self._retry_delay = RETRY_DELAY_SECONDS
        self._client = client or genai.Client(
            api_key=settings.gemini_api_key.strip(),
            http_options=types.HttpOptions(timeout=int(settings.llm_timeout_seconds * 1000)),
        )

    async def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        config = types.GenerateContentConfig(system_instruction=system_prompt)
        return await self._with_retries(user_prompt, config, None)

    async def generate_structured(self, system_prompt: str, user_prompt: str, schema: type[SchemaType]) -> SchemaType:
        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            response_mime_type="application/json",
            response_json_schema=schema.model_json_schema(),
        )
        return await self._with_retries(user_prompt, config, schema)

    async def _with_retries(self, prompt: str, config: types.GenerateContentConfig, schema: type[BaseModel] | None) -> Any:
        attempt = 0
        while True:
            try:
                text = await self._request(prompt, config)
                return text if schema is None else _validate(text, schema)
            except LLMError as error:
                if error.kind not in RETRYABLE_KINDS or attempt >= self._max_retries:
                    raise
                attempt += 1
                logger.warning("Gemini request failed (%s), retry %s", error.kind, attempt)
                await asyncio.sleep(self._retry_delay)

    async def _request(self, prompt: str, config: types.GenerateContentConfig) -> str:
        try:
            response = await asyncio.wait_for(
                self._client.aio.models.generate_content(model=self.model, contents=prompt, config=config),
                self._timeout,
            )
        except asyncio.TimeoutError as error:
            raise LLMError("timeout", "The Gemini API did not respond in time.") from error
        except errors.APIError as error:
            logger.error("Gemini API error %s: %s", error.code, error.message)
            raise _translate_api_error(error) from error
        except Exception as error:
            logger.error("Gemini request failed: %s", type(error).__name__)
            if "timeout" in type(error).__name__.lower():
                raise LLMError("timeout", "The Gemini API did not respond in time.") from error
            raise LLMError("unavailable", "The Gemini API could not be reached.") from error
        text = (response.text or "").strip()
        if not text:
            raise LLMError("invalid_response", "The Gemini API returned an empty response.")
        return text


def _validate(text: str, schema: type[SchemaType]) -> SchemaType:
    try:
        return schema.model_validate_json(text)
    except ValidationError as error:
        raise LLMError("invalid_response", "The Gemini API returned output that did not match the expected format.") from error


def _translate_api_error(error: errors.APIError) -> LLMError:
    code = error.code
    detail = str(error.message or "").lower()
    if code == 429:
        return LLMError("rate_limit", "The Gemini API rate limit or quota was reached. Wait a minute and retry.")
    if code in (401, 403) or "api key" in detail:
        return LLMError("auth", "The Gemini API rejected the API key. Check GEMINI_API_KEY in .env.")
    if code == 404:
        return LLMError("model", "The configured Gemini model was not found. Check GEMINI_MODEL in .env.")
    if code and code >= 500:
        return LLMError("unavailable", "The Gemini API is temporarily unavailable.")
    return LLMError("request", f"The Gemini API rejected the request (HTTP {code}).")
