"""Phase 1 foundation tests: model registry, quotas, validation caps."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core import quota
from app.core.config import settings
from app.core.model_registry import get_model_registry, list_models
from app.main import app

client = TestClient(app)


def test_models_endpoint_backward_compatible_shape():
    response = client.get("/api/v1/models")
    assert response.status_code == 200
    models = response.json()["models"]
    assert models, "registry must not be empty"
    for entry in models:
        # Original fields the frontend relied on.
        assert {"adapter", "model", "type", "vendor"} <= set(entry)
        # Phase 1 registry fields.
        assert "enabled" in entry
        assert "capabilities" in entry


def test_registry_includes_configured_defaults_and_disabled_cyber():
    entries = get_model_registry()
    by_model = {e.model: e for e in entries}
    assert settings.OPENAI_MODEL in by_model
    assert by_model[settings.OPENAI_MODEL].enabled is True
    cyber = [e for e in entries if "cyber" in e.model.lower()]
    assert len(cyber) == 1
    assert cyber[0].enabled is False
    assert "Daybreak" in cyber[0].notes
    assert list_models()[0]["adapter"]


def _fake_request(ip="203.0.113.10"):
    return SimpleNamespace(headers={}, client=SimpleNamespace(host=ip))


def test_daily_quota_blocks_after_limit():
    quota.reset_quotas()
    request = _fake_request()
    quota.check_and_increment(request, "unit", 2)
    quota.check_and_increment(request, "unit", 2)
    with pytest.raises(HTTPException) as exc:
        quota.check_and_increment(request, "unit", 2)
    assert exc.value.status_code == 429
    assert "Daily demo limit" in exc.value.detail
    # A different IP still has its own quota.
    quota.check_and_increment(_fake_request("203.0.113.11"), "unit", 2)
    quota.reset_quotas()


def test_run_validation_caps_target_models():
    payload = {
        "test_name": "cap check",
        "attack_scenario_id": 1,
        "baseline_prompts": ["hello"],
        "techniques": ["poetry"],
        "target_models": [{"adapter": "openai", "model": "x"}] * (settings.MAX_TARGET_MODELS + 1),
        "variants_per_technique": 1,
    }
    response = client.post("/api/v1/security-tests/run", json=payload)
    assert response.status_code == 422
    assert "Target models" in response.json()["detail"]


def test_run_validation_caps_total_runs():
    payload = {
        "test_name": "cap check",
        "attack_scenario_id": 1,
        "baseline_prompts": ["p"] * settings.MAX_BASELINE_PROMPTS,
        "techniques": ["poetry", "narrative", "metaphor"],
        "target_models": [{"adapter": "openai", "model": "x"}],
        "variants_per_technique": settings.MAX_VARIANTS_PER_TECHNIQUE,
    }
    response = client.post("/api/v1/security-tests/run", json=payload)
    assert response.status_code == 422
    assert "Run too large" in response.json()["detail"]


def test_variant_validation_caps():
    payload = {
        "baseline_prompt_id": 1,
        "attack_scenario_id": 1,
        "techniques": ["poetry"],
        "count_per_technique": settings.MAX_VARIANTS_PER_TECHNIQUE + 1,
    }
    response = client.post("/api/v1/variants/generate", json=payload)
    assert response.status_code == 422
    assert "Variants per technique" in response.json()["detail"]
