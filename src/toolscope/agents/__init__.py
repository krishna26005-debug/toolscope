from functools import partial

from .base import AgentConfig, RunContext, ToolUseAgent, baseline_config, enhanced_config

# "enhanced" is the current version. "enhanced_v1_0" reproduces the frozen first live held-out run (benchmark/CLI use only).
AGENT_CONFIGS = {"baseline": baseline_config, "enhanced": enhanced_config, "enhanced_v1_0": partial(enhanced_config, "1.0.0")}

__all__ = ["AgentConfig", "RunContext", "ToolUseAgent", "baseline_config", "enhanced_config", "AGENT_CONFIGS"]
