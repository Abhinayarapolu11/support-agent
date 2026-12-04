"""Build the LLM router from data/providers.yaml and environment keys."""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Mapping

import yaml
from dotenv import dotenv_values

from app.config import REPO_ROOT, Settings
from app.llm.fake import DemoFakeLLM
from app.llm.limits import RateLimiter
from app.llm.openai_compat import OpenAICompatProvider
from app.llm.pricing import ModelPrice
from app.llm.router import LLMRouter, ProviderSlot
from app.tools.chaos import ChaosConfig

log = logging.getLogger(__name__)


def load_providers(path: Path, env: Mapping[str, str], *, first_token_timeout_s: float = 6.0,
                   total_timeout_s: float = 15.0) -> list[ProviderSlot]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    reference = raw["reference_price"]
    slots: list[ProviderSlot] = []
    for entry in raw["providers"]:
        key = env.get(entry["api_key_env"])
        if not key:
            continue
        provider = OpenAICompatProvider(
            name=entry["name"],
            base_url=entry["base_url"],
            api_key=key,
            model=entry["model"],
            first_token_timeout_s=first_token_timeout_s,
            total_timeout_s=total_timeout_s,
            extra_body=entry.get("extra_body") or {},
        )
        limiter = RateLimiter(int(entry["rpm"] * entry["safety"]), int(entry["tpm"] * entry["safety"]))
        price = ModelPrice(reference["input_per_m"], reference["output_per_m"], entry["free_tier"])
        slots.append(ProviderSlot(provider=provider, limiter=limiter, price=price))
    return slots


def build_router(settings: Settings, env: Mapping[str, str] | None = None,
                 chaos: ChaosConfig | None = None) -> LLMRouter:
    if env is None:
        # Keys come from the real environment (Render) or, locally, the repo-root .env. The shell wins.
        env = {**{k: v for k, v in dotenv_values(REPO_ROOT / ".env").items() if v}, **os.environ}
    chaos = chaos or ChaosConfig()
    if settings.llm_mode == "fake":
        slots = [ProviderSlot(provider=DemoFakeLLM(), limiter=None, price=ModelPrice(0.0, 0.0, True))]
        return LLMRouter(slots, chaos=chaos)

    slots = load_providers(
        settings.data_dir / "providers.yaml",
        env,
        first_token_timeout_s=settings.llm_first_token_timeout_s,
        total_timeout_s=settings.llm_total_timeout_s,
    )
    if not slots:
        log.warning("No LLM provider keys set; using the demo fake LLM.")
        slots = [ProviderSlot(provider=DemoFakeLLM(), limiter=None, price=ModelPrice(0.0, 0.0, True))]
    return LLMRouter(slots, max_wait_s=settings.llm_max_wait_s, chaos=chaos)
