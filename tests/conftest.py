import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from toolscope.models import LLMResponse, ToolCall, Usage  # noqa: E402
from toolscope.providers.base import LLMProvider, ProviderError  # noqa: E402
from toolscope.service import RunService  # noqa: E402
from toolscope.storage.db import make_repo  # noqa: E402
from toolscope.utils.clock import FakeClock  # noqa: E402
from toolscope.utils.config import Settings  # noqa: E402


class ScriptedProvider(LLMProvider):
    """Test double: returns pre-scripted responses; records the requests it received."""
    name, model, simulated = "scripted-test", "test", True

    def __init__(self, steps):
        self.steps, self.requests = list(steps), []

    def generate(self, request):
        self.requests.append(request)
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


def call(name, args=None, id_=None):
    return ToolCall(id=id_ or f"c-{name}", name=name, args=args or {})


def calls(*cs):
    return LLMResponse(tool_calls=list(cs), provider="scripted-test", model="test", usage=Usage())


def text(t):
    return LLMResponse(text=t, provider="scripted-test", model="test", usage=Usage())


@pytest.fixture
def settings():
    return Settings(_env_file=None, toolscope_max_tool_calls=8)


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def repo():
    return make_repo()


@pytest.fixture
def svc(repo, settings, clock):
    return RunService(repo, settings, clock)


@pytest.fixture
def svc_with():
    def _make(provider, **kw):
        return RunService(make_repo(), Settings(_env_file=None), kw.pop("clock", FakeClock()), provider_override=provider, **kw)
    return _make
