"""A scripted provider for tests and offline demos. No model is called.

Each call returns the next reply from a list. A reply can also be an
exception: ProviderError simulates a timeout or rate limit, OutputTooLong
simulates a reply cut off by the length cap.
"""
from typing import List, Optional, Union

from language.providers.base import LanguageProvider, ProviderError

Reply = Union[str, Exception]


class MockProvider(LanguageProvider):
    name = "mock"

    def __init__(self, replies: List[Reply], model: str = "mock-1", name: Optional[str] = None,
                 remaining: Optional[int] = None, **kwargs):
        if name is not None:
            self.name = name             # router tests use "slm" and "llm"
        super().__init__(model=model, **kwargs)
        self.replies = list(replies)
        self.remaining = remaining       # simulated daily quota; None = unlimited
        self.calls: List[dict] = []    # every request, for test assertions

    def _next(self, kind: str, system: str, messages: List[dict]) -> str:
        self.calls.append({"kind": kind, "system": system, "messages": messages})
        if not self.replies:
            raise ProviderError("MockProvider has no replies left")
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def _complete_json(self, system, messages, schema, long_output=False) -> str:
        return self._next("json_long" if long_output else "json", system, messages)

    def _complete_text(self, system, messages) -> str:
        return self._next("text", system, messages)

    def remaining_requests(self) -> Optional[int]:
        return self.remaining
