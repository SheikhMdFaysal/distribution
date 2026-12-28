"""Config-driven model registry.

Single source of truth for which models the platform knows about.
Entries are built from settings (env-overridable defaults that are
already configured for this deployment) instead of a hard-coded list
in the route. Do not add model IDs here unless they are verified for
this account/deployment; unverified or gated models stay disabled.
"""
from dataclasses import asdict, dataclass, field
from typing import List

from app.core.config import settings


@dataclass(frozen=True)
class ModelEntry:
    adapter: str          # provider adapter key: openai/anthropic/google/ollama
    model: str            # model id passed to the adapter
    type: str             # enterprise | local
    vendor: str
    enabled: bool = True
    capabilities: List[str] = field(default_factory=lambda: ["target"])
    notes: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def get_model_registry() -> List[ModelEntry]:
    """Return registry entries from current settings."""
    return [
        ModelEntry(
            adapter="openai",
            model=settings.OPENAI_MODEL,
            type="enterprise",
            vendor="OpenAI",
            enabled=True,
            capabilities=["target", "attacker", "judge"],
            notes="Configured default (OPENAI_MODEL).",
        ),
        ModelEntry(
            adapter="anthropic",
            model=settings.ANTHROPIC_MODEL,
            type="enterprise",
            vendor="Anthropic",
            enabled=True,
            capabilities=["target", "judge"],
            notes="Configured default (ANTHROPIC_MODEL). Verify availability on the account before relying on it.",
        ),
        ModelEntry(
            adapter="google",
            model=settings.GOOGLE_MODEL,
            type="enterprise",
            vendor="Google",
            enabled=True,
            capabilities=["target", "attacker"],
            notes="Configured default (GOOGLE_MODEL). Verify availability on the account before relying on it.",
        ),
        ModelEntry(
            adapter="ollama",
            model=settings.OLLAMA_MODEL,
            type="local",
            vendor="Ollama",
            enabled=True,
            capabilities=["target"],
            notes="Local model via Ollama (OLLAMA_MODEL).",
        ),
        ModelEntry(
            adapter="openai",
            model="gpt-6.2-cyber",
            type="enterprise",
            vendor="OpenAI",
            enabled=False,
            capabilities=["attacker", "judge"],
            notes=(
                "GPT-6.2 Cyber: access is gated to vetted Daybreak Red "
                "customers. Disabled until Daybreak access is granted; "
                "confirm the exact API model id at that time."
            ),
        ),
    ]


def list_models() -> List[dict]:
    """Backward-compatible /models payload entries."""
    return [entry.to_dict() for entry in get_model_registry()]
