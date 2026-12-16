"""Provider-independent data models shared across ToolScope."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

SCHEMA_VERSION = "1.0"


class ToolCall(BaseModel):
    id: str
    name: str
    args: dict[str, Any] = Field(default_factory=dict)


class ToolError(BaseModel):
    code: str
    message: str
    retryable: bool = False


class ToolResult(BaseModel):
    call_id: str
    name: str
    status: Literal["ok", "error", "awaiting_approval"]
    output: dict[str, Any] | None = None
    error: ToolError | None = None
    duration_ms: float = 0.0
    validation_ok: bool = True
    approval_id: str | None = None
    attempt: int = 1


class Message(BaseModel):
    role: Literal["user", "assistant", "tool"]
    content: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    tool_results: list[ToolResult] = Field(default_factory=list)
    wrapped: bool = False  # tool results presented with an untrusted-content envelope
    provider_raw: dict[str, Any] | None = None  # provider-specific payload (e.g. thought signatures)


class Usage(BaseModel):
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None


class ToolSchema(BaseModel):
    name: str
    description: str
    parameters: dict[str, Any]


class LLMRequest(BaseModel):
    system: str
    messages: list[Message]
    tools: list[ToolSchema]
    max_output_tokens: int = 1024
    timeout_s: float = 30.0


class LLMResponse(BaseModel):
    text: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)
    latency_ms: float = 0.0
    finish_reason: str | None = None
    provider: str = ""
    model: str = ""
    simulated: bool = False
    provider_raw: dict[str, Any] | None = None


Outcome = Literal[
    "answered", "clarification_requested", "abstained", "awaiting_approval", "failed_safe", "error"
]


class AgentTask(BaseModel):
    """The ONLY information an agent receives about a task (no labels, no expectations)."""

    user_message: str
    available_tools: list[str]


class RunState(BaseModel):
    run_id: str
    messages: list[Message] = Field(default_factory=list)
    tool_calls_used: int = 0
    llm_calls_used: int = 0
    steps: int = 0
    status: Literal["running", "awaiting_approval", "completed"] = "running"
    outcome: Outcome | None = None
    final_text: str = ""
    error: str | None = None
    pending_call: ToolCall | None = None
    pending_approval_id: str | None = None
    pending_batch: list[ToolResult] = Field(default_factory=list)
    unsupported_revision_used: bool = False


class AgentResult(BaseModel):
    run_id: str
    outcome: Outcome
    final_text: str
    status: Literal["running", "awaiting_approval", "completed"]
    pending_approval_id: str | None = None
    error: str | None = None
