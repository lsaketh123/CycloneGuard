"""
utils/metrics.py — LLM and agent performance metrics.

Reads logs/llm_calls.jsonl to compute:
  - Total calls, success rate, fallback rate
  - Average latency (ms) overall and by agent
  - Per-agent breakdown
  - Recent call log (last N entries)

This module is read-only — it never writes to the log.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

LOG_PATH = Path(__file__).resolve().parent.parent / "logs" / "llm_calls.jsonl"


@dataclass
class AgentMetrics:
    agent: str
    total_calls: int = 0
    successful_calls: int = 0  # fallback_used=False
    fallback_calls: int = 0    # fallback_used=True
    total_latency_ms: float = 0.0

    @property
    def success_rate(self) -> float:
        if self.total_calls == 0:
            return 0.0
        return round(self.successful_calls / self.total_calls * 100, 1)

    @property
    def fallback_rate(self) -> float:
        if self.total_calls == 0:
            return 0.0
        return round(self.fallback_calls / self.total_calls * 100, 1)

    @property
    def avg_latency_ms(self) -> float:
        if self.total_calls == 0:
            return 0.0
        return round(self.total_latency_ms / self.total_calls, 1)


@dataclass
class SystemMetrics:
    total_calls: int = 0
    successful_calls: int = 0
    fallback_calls: int = 0
    error_calls: int = 0
    total_latency_ms: float = 0.0
    per_agent: dict[str, AgentMetrics] = field(default_factory=dict)
    recent_calls: list[dict] = field(default_factory=list)
    log_path_exists: bool = False

    @property
    def success_rate(self) -> float:
        if self.total_calls == 0:
            return 0.0
        return round(self.successful_calls / self.total_calls * 100, 1)

    @property
    def fallback_rate(self) -> float:
        if self.total_calls == 0:
            return 0.0
        return round(self.fallback_calls / self.total_calls * 100, 1)

    @property
    def avg_latency_ms(self) -> float:
        if self.total_calls == 0:
            return 0.0
        return round(self.total_latency_ms / self.total_calls, 1)


def load_metrics(last_n: int = 50) -> SystemMetrics:
    """
    Read llm_calls.jsonl and return computed SystemMetrics.
    Returns empty SystemMetrics if the log file does not exist.
    """
    metrics = SystemMetrics()

    if not LOG_PATH.exists():
        return metrics

    metrics.log_path_exists = True
    lines = []
    try:
        with open(LOG_PATH, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        lines.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
    except OSError:
        return metrics

    for entry in lines:
        metrics.total_calls += 1
        fallback = entry.get("fallback_used", True)
        latency = float(entry.get("latency_ms", 0.0))
        agent = entry.get("agent_hint", "unknown") or "unknown"
        error = bool(entry.get("error") or entry.get("error_type"))

        metrics.total_latency_ms += latency
        if error:
            metrics.error_calls += 1
        elif fallback:
            metrics.fallback_calls += 1
        else:
            metrics.successful_calls += 1

        # Per-agent
        if agent not in metrics.per_agent:
            metrics.per_agent[agent] = AgentMetrics(agent=agent)
        am = metrics.per_agent[agent]
        am.total_calls += 1
        am.total_latency_ms += latency
        if fallback:
            am.fallback_calls += 1
        else:
            am.successful_calls += 1

    # Recent calls (last N, reversed — newest first)
    metrics.recent_calls = lines[-last_n:][::-1]

    return metrics
