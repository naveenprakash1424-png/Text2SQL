"""LLM provider for any server that speaks the OpenAI chat-completions protocol.

That covers llama.cpp's llama-server, Ollama, LM Studio, vLLM and OpenAI itself:
only base_url (and optionally model / api_key) changes.
"""
import requests

from ..exceptions import LLMConnectionError, LLMResponseError


class OpenAICompatibleLLM:
    def __init__(
        self,
        base_url="http://localhost:8080/v1",
        *,
        model=None,
        api_key=None,
        temperature=0,
        max_tokens=400,
        timeout=120,
    ):
        endpoint = base_url.rstrip("/")
        if not endpoint.endswith("/chat/completions"):
            endpoint += "/chat/completions"
        self._endpoint = endpoint
        self.model = model
        self._api_key = api_key
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout

    def __repr__(self):
        return f"<OpenAICompatibleLLM endpoint={self._endpoint!r} model={self.model!r}>"

    def complete(self, messages):
        """Send chat messages, return the model's reply text."""
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        payload = {
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        if self.model:
            payload["model"] = self.model

        try:
            response = requests.post(self._endpoint, json=payload, headers=headers, timeout=self.timeout)
            response.raise_for_status()
        except requests.exceptions.RequestException as exc:
            raise LLMConnectionError(
                f"Could not get a response from the LLM server: {exc}",
                {"endpoint": self._endpoint},
            ) from exc

        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMResponseError(
                "The LLM server returned a response in an unexpected format.",
                {"endpoint": self._endpoint},
            ) from exc

        if not content or not content.strip():
            raise LLMResponseError("The LLM returned an empty answer.", {"endpoint": self._endpoint})
        return content
