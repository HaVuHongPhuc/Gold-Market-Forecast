import json
from collections.abc import Mapping
from typing import Any, Protocol

import httpx


class LLMError(Exception):
    """A structured response could not be obtained."""


class LLMTimeout(LLMError):
    pass


class LLMIncomplete(LLMError):
    pass


class LLMRefusal(LLMError):
    pass


class LLMInvalidResponse(LLMError):
    pass


class LLMRateLimited(LLMError):
    """The provider asked to slow down. Later cycles retry the remaining work."""


class StructuredLLM(Protocol):
    model: str

    def complete(
        self, *, name: str, schema: Mapping[str, Any], instructions: str, content: str,
    ) -> dict[str, Any]: ...


class OpenAIResponsesClient:
    def __init__(self, client: httpx.Client, api_key: str, model: str):
        if not api_key.strip() or not model.strip():
            raise ValueError("an API key and model are required")
        self._client = client
        self._api_key = api_key
        self.model = model

    def complete(
        self, *, name: str, schema: Mapping[str, Any], instructions: str, content: str,
    ) -> dict[str, Any]:
        try:
            response = self._client.post(
                "https://api.openai.com/v1/responses",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={
                    "model": self.model,
                    "instructions": instructions,
                    "input": content,
                    "store": False,
                    "text": {
                        "format": {
                            "name": name, "type": "json_schema", "strict": True,
                            "schema": dict(schema),
                        }
                    },
                },
            )
            response.raise_for_status()
        except httpx.TimeoutException:
            raise LLMTimeout("language model timed out") from None
        except httpx.HTTPStatusError as exc:
            raise LLMError(f"language model returned HTTP {exc.response.status_code}") from None
        except httpx.HTTPError:
            raise LLMError("language model request failed") from None

        try:
            body = response.json()
        except ValueError:
            raise LLMInvalidResponse("language model did not return valid JSON") from None
        if not isinstance(body, dict):
            raise LLMInvalidResponse("invalid language model response envelope")

        status = body.get("status")
        if status == "incomplete":
            raise LLMIncomplete("language model response was incomplete")
        if status != "completed":
            raise LLMError("language model did not complete")
        output = body.get("output")
        if not isinstance(output, list):
            raise LLMInvalidResponse("missing language model output")

        chunks = []
        for message in output:
            if not isinstance(message, dict) or message.get("type") != "message":
                continue
            parts = message.get("content")
            if not isinstance(parts, list):
                raise LLMInvalidResponse("invalid message content")
            for part in parts:
                if not isinstance(part, dict):
                    raise LLMInvalidResponse("invalid message part")
                if part.get("type") == "refusal":
                    raise LLMRefusal("language model refused the request")
                if part.get("type") == "output_text" and isinstance(part.get("text"), str):
                    chunks.append(part["text"])
        if not chunks:
            raise LLMIncomplete("language model returned no structured text")
        try:
            data = json.loads("".join(chunks))
        except ValueError:
            raise LLMInvalidResponse("invalid JSON in language model output") from None
        if not isinstance(data, dict):
            raise LLMInvalidResponse("structured response must be a JSON object")
        return data


GROQ_BASE_URL = "https://api.groq.com/openai/v1"
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"


class ChatCompletionsClient:
    """OpenAI-compatible Chat Completions with JSON Schema output. Defaults to Groq."""

    def __init__(self, client: httpx.Client, api_key: str, model: str,
                 base_url: str = GROQ_BASE_URL):
        if not api_key.strip() or not model.strip():
            raise ValueError("an API key and model are required")
        self._client = client
        self._api_key = api_key
        self._url = base_url.rstrip("/") + "/chat/completions"
        self.model = model

    def complete(
        self, *, name: str, schema: Mapping[str, Any], instructions: str, content: str,
    ) -> dict[str, Any]:
        try:
            response = self._client.post(
                self._url,
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": instructions},
                        {"role": "user", "content": content},
                    ],
                    "temperature": 0,
                    "response_format": {
                        "type": "json_schema",
                        "json_schema": {"name": name, "strict": True, "schema": dict(schema)},
                    },
                },
            )
        except httpx.TimeoutException:
            raise LLMTimeout("language model timed out") from None
        except httpx.HTTPError:
            raise LLMError("language model request failed") from None
        if response.status_code == 429:
            raise LLMRateLimited("language model rate limit reached")
        if response.status_code == 400:
            raise LLMInvalidResponse("language model rejected the request or schema (HTTP 400)")
        if not response.is_success:
            raise LLMError(f"language model returned HTTP {response.status_code}")

        try:
            body = response.json()
        except ValueError:
            raise LLMInvalidResponse("language model did not return valid JSON") from None
        choices = body.get("choices") if isinstance(body, dict) else None
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise LLMInvalidResponse("missing language model choices")
        choice = choices[0]
        message = choice.get("message")
        if not isinstance(message, dict):
            raise LLMInvalidResponse("missing language model message")
        if message.get("refusal"):
            raise LLMRefusal("language model refused the request")
        if choice.get("finish_reason") == "length":
            raise LLMIncomplete("language model response was cut off")
        text = message.get("content")
        if not isinstance(text, str) or not text.strip():
            raise LLMIncomplete("language model returned no structured text")
        try:
            data = json.loads(text)
        except ValueError:
            raise LLMInvalidResponse("invalid JSON in language model output") from None
        if not isinstance(data, dict):
            raise LLMInvalidResponse("structured response must be a JSON object")
        return data


def create_llm(client: httpx.Client, provider: str, api_key: str, model: str) -> StructuredLLM:
    """Build the configured Groq, OpenAI, or Gemini structured-output client."""
    if provider == "groq":
        return ChatCompletionsClient(client, api_key, model)
    if provider == "openai":
        return OpenAIResponsesClient(client, api_key, model)
    if provider == "gemini":
        return ChatCompletionsClient(client, api_key, model, GEMINI_BASE_URL)
    raise ValueError(f"unsupported language model provider: {provider}")


class StaticLLMClient:
    """A fixed structured response for offline scenarios and tests."""

    model = "mock"

    def __init__(self, response: Mapping[str, Any]):
        self._response = dict(response)

    def complete(
        self, *, name: str, schema: Mapping[str, Any], instructions: str, content: str,
    ) -> dict[str, Any]:
        return self._response.copy()

