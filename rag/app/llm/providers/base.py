from abc import ABC, abstractmethod
from collections.abc import Iterator


class LLMProvider(ABC):
    name = "base"

    @abstractmethod
    def generate(self, messages: list[dict], model: str | None = None, usage: dict | None = None) -> Iterator[str]:
        """Stream text tokens for a chat message list.

        Raises ProviderError if the text ends before the model finished, so half an answer is never taken
        for a whole one. If `usage` is given it receives {"input": tokens, "output": tokens} when known.
        """

    @abstractmethod
    def complete(self, messages: list[dict], model: str | None = None, *, json_mode: bool = False) -> str:
        """Non-streaming completion (structured extraction, verification)."""