"""Uygulama yapılandırması, tek kaynaklı platform kuralları ve grup yönlendirme yardımcıları."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
PROMPTS_DIR = PROJECT_ROOT / "prompts"
PUBLIC_DIR = PROJECT_ROOT / "public"
PLATFORM_RULES_PATH = SRC_DIR / "platform_rules.json"

# .env dosyasını yalnızca sunucu tarafında yükle (değerleri asla loglama)
load_dotenv(PROJECT_ROOT / ".env", override=False)

VALID_THINKING_LEVELS = {"minimal", "low", "medium", "high"}


def load_platform_rules() -> dict[str, Any]:
    """Tek bir config dosyasından (platform_rules.json) tüm platform kurallarını okur."""
    with PLATFORM_RULES_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


PLATFORM_CONFIG: dict[str, Any] = load_platform_rules()
ALL_PLATFORM_IDS: tuple[str, ...] = tuple(PLATFORM_CONFIG["platforms"].keys())


def get_gemini_api_key() -> str | None:
    """GEMINI_API_KEY ortam değişkenini döndürür; yoksa veya boşsa None döner."""
    raw = os.getenv("GEMINI_API_KEY", "").strip()
    if not raw or raw == "your_gemini_api_key_here":
        return None
    return raw


def get_gemini_model() -> str:
    """Kullanılacak Gemini model adını .env üzerinden okur."""
    return os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"


def get_thinking_level() -> str:
    """Kullanılacak thinking_level ayarını doğrular ve döndürür."""
    level = os.getenv("GEMINI_THINKING_LEVEL", "low").strip().lower()
    return level if level in VALID_THINKING_LEVELS else "low"


def get_default_prompt_version() -> str:
    """Varsayılan aktif prompt sürümünü döndürür (v1 veya v2)."""
    version = os.getenv("PROMPT_VERSION", "v2").strip().lower()
    return version if version in {"v1", "v2"} else "v2"


def split_platforms_by_group(platforms: list[str]) -> dict[str, list[str]]:
    """Seçilen platformları iki üretim grubuna (short_text, long_structured) ayırır."""
    groups = PLATFORM_CONFIG["generation_groups"]
    grouped: dict[str, list[str]] = {}
    for group_id, group_cfg in groups.items():
        allowed = set(group_cfg["platforms"])
        selected_in_group = [p for p in platforms if p in allowed]
        if selected_in_group:
            grouped[group_id] = selected_in_group
    return grouped


def format_platform_rules_for_prompt(platforms: list[str]) -> str:
    """Yalnızca seçilen platformların kurallarını prompt içine eklenecek biçimde metne dönüştürür."""
    blocks: list[str] = []
    all_platforms = PLATFORM_CONFIG["platforms"]
    for p_id in platforms:
        p = all_platforms[p_id]
        lines = [f"### {p['label']} (`{p['id']}`)"]
        for rule in p["rules"]:
            lines.append(f"- {rule}")
        blocks.append("\n".join(lines))

    shared = PLATFORM_CONFIG["shared_rules"]
    blocks.append(
        "### Ortak Zorunlu Kurallar\n"
        f"- {shared['short_source_rule']}\n"
        f"- {shared['faithfulness_rule']}"
    )
    return "\n\n".join(blocks)
