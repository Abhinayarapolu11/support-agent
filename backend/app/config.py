"""Application settings."""
from __future__ import annotations

from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT: Path = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    # The repo-root .env, whatever folder the process starts in (uvicorn from the root, evals from backend/).
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    data_dir: Path = REPO_ROOT / "data"
    demo_today: date = date(2026, 12, 1)

    llm_mode: Literal["live", "fake"] = "fake"
    embedder: Literal["fastembed", "hash"] = "fastembed"
    database_url: str | None = None

    tool_timeout_s: float = 3.0
    llm_first_token_timeout_s: float = 6.0
    llm_total_timeout_s: float = 15.0
    llm_max_wait_s: float = 2.0
    stt_model: str = "whisper-large-v3-turbo"    # voice transcription on Groq
    stt_per_minute: int = 18                     # whole app; Groq's free tier allows 20

    # Measured 2026-12-02 on 55 help questions + 20 off-topic ones: help questions score 0.66-0.90,
    # off-topic ones at most 0.63. See rag/confidence.py for how keywords are counted.
    retrieval_high: float = 0.70
    retrieval_mid: float = 0.65
    retrieval_low: float = 0.60
    retrieval_k: int = 5                  # more chunks, same evidence cap: vague questions find every tier
    max_evidence_tokens: int = 400
    max_evidence_items: int = 6
    answer_max_tokens: int = 600          # room for reasoning models' hidden reasoning tokens
    max_history_turns_for_llm: int = 2
    max_verification_attempts: int = 3
    intent_sim_threshold: float = 0.75    # bge-small scores unrelated text ~0.65-0.70
    intent_sim_margin: float = 0.05

    # guardrails (app/guard/guardrails.py)
    max_message_chars: int = 1500
    turns_per_minute: int = 12
    max_actions_per_session: int = 3
    confirm_ttl_s: int = 600
    # Total refunded in one conversation. At least the largest per-refund policy limit (Enterprise
    # $5,000), so one refund the policy allows never trips it; it stops refunds stacking up.
    session_refund_cap_usd: float = 5000.0
    allowed_link_domains: list[str] = ["nimbusdesk.example"]

    # The "Show traces" drawer in the customer chat (their own conversation only). It shows prompts, so
    # turn it off for a real product.
    show_traces: bool = True
    enable_admin: bool = True
    admin_token: str | None = None        # when set, /api/admin/* needs header X-Admin-Token
    cors_origins: list[str] = ["http://localhost:3000"]
    console_dir: Path = REPO_ROOT / "console" / "dist"   # built operator console, served at /console
    chaos_seed: int = 7


@lru_cache
def get_settings() -> Settings:
    return Settings()
