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


class StaticLLMClient:
    """A fixed structured response for offline scenarios and tests."""

    model = "mock"

    def __init__(self, response: Mapping[str, Any]):
        self._response = dict(response)

    def complete(
        self, *, name: str, schema: Mapping[str, Any], instructions: str, content: str,
    ) -> dict[str, Any]:
        return self._response.copy()

