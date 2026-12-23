"""Prompt şablonlarını prompts/v1 veya prompts/v2 dizinlerinden yükler."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from src.config import PROMPTS_DIR


@dataclass(frozen=True)
class PromptPair:
    system: str
    user: str


class PromptLoader:
    """Belirli bir prompt sürümünün (v1/v2) şablon dosyalarını okur ve doldurur."""

    def __init__(self, version: str = "v2", base_dir: Path | None = None) -> None:
        if version not in {"v1", "v2"}:
            raise ValueError(f"Geçersiz prompt sürümü: {version}. Yalnızca 'v1' veya 'v2' desteklenir.")
        self.version = version
        self.version_dir = (base_dir or PROMPTS_DIR) / version
        if not self.version_dir.exists():
            raise FileNotFoundError(f"Prompt dizini bulunamadı: {self.version_dir}")

    def load(self, stage: str, **variables: str) -> PromptPair:
        """Verilen aşama (analyze, generate, audit, revise, regenerate) için sistem ve kullanıcı promptlarını hazırlar."""
        sys_path = self.version_dir / f"{stage}_system.txt"
        usr_path = self.version_dir / f"{stage}_user.txt"
        if not sys_path.exists() or not usr_path.exists():
            raise FileNotFoundError(f"'{self.version}/{stage}' prompt dosyaları eksik.")

        system_template = sys_path.read_text(encoding="utf-8").strip()
        user_template = usr_path.read_text(encoding="utf-8").strip()

        # str.format yerine yalnızca bilinen anahtarları değiştirerek kullanıcı metnindeki süslü parantezlerin hata vermesini önle
        rendered_user = user_template
        for key, value in variables.items():
            rendered_user = rendered_user.replace("{" + key + "}", str(value))

        return PromptPair(system=system_template, user=rendered_user)
