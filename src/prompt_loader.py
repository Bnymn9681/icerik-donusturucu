"""Prompt şablonlarını prompts/v1 veya prompts/v2 dizinlerinden yükler."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from src.config import PROMPTS_DIR

FEW_SHOT_HEADER = (
    "## Seçilen Platformlar İçin Kısa Özgün Örnekler (Few-Shot)\n"
    "Aşağıdaki örnekler yalnızca biçim, uzunluk dengesi, yapı ve sadakat standardını göstermek içindir. "
    "Örneklerdeki bilgileri, sayıları veya konuyu gerçek üretimde ASLA kullanma.\n\n"
    "Örnek Kaynak Özeti:\n"
    "\"Bursa'da 2025 yılında başlatılan Çatı Bahçeleri Projesi kapsamında 18 kamu binasının çatısına "
    "toplam 4.200 metrekare tarım alanı kuruldu. İlk yılda 6,5 ton sebze üretildi ve ürünler mahalle "
    "mutfaklarına bağışlandı.\""
)


@dataclass(frozen=True)
class PromptPair:
    system: str
    user: str


class PromptLoader:
    """Belirli bir prompt sürümünün (v1/v2) şablon dosyalarını okur ve seçili platformlara göre doldurur."""

    def __init__(self, version: str = "v2", base_dir: Path | None = None) -> None:
        if version not in {"v1", "v2"}:
            raise ValueError(f"Geçersiz prompt sürümü: {version}. Yalnızca 'v1' veya 'v2' desteklenir.")
        self.version = version
        self.version_dir = (base_dir or PROMPTS_DIR) / version
        if not self.version_dir.exists():
            raise FileNotFoundError(f"Prompt dizini bulunamadı: {self.version_dir}")

    def load_few_shot_examples(self, platforms: list[str]) -> str:
        """Yalnızca v2 için ve yalnızca seçilen platformların özgün few-shot örneklerini birleştirir."""
        if self.version != "v2":
            return ""
        examples_dir = self.version_dir / "examples"
        if not examples_dir.exists():
            return ""

        blocks: list[str] = []
        for p_id in platforms:
            ex_path = examples_dir / f"{p_id}.txt"
            if ex_path.exists():
                blocks.append(ex_path.read_text(encoding="utf-8").strip())

        if not blocks:
            return ""
        return FEW_SHOT_HEADER + "\n\n" + "\n\n".join(blocks)

    def load(self, stage: str, **variables: str) -> PromptPair:
        """Verilen aşama (analyze, generate, audit, revise, regenerate) için sistem ve kullanıcı promptlarını hazırlar."""
        sys_path = self.version_dir / f"{stage}_system.txt"
        usr_path = self.version_dir / f"{stage}_user.txt"
        if not sys_path.exists() or not usr_path.exists():
            raise FileNotFoundError(f"'{self.version}/{stage}' prompt dosyaları eksik.")

        rendered_system = sys_path.read_text(encoding="utf-8").strip()
        rendered_user = usr_path.read_text(encoding="utf-8").strip()

        # str.format yerine yalnızca bilinen anahtarları değiştirerek kullanıcı metnindeki süslü parantezlerin hata vermesini önle
        for key, value in variables.items():
            placeholder = "{" + key + "}"
            val_str = str(value)
            rendered_system = rendered_system.replace(placeholder, val_str)
            rendered_user = rendered_user.replace(placeholder, val_str)

        return PromptPair(system=rendered_system.strip(), user=rendered_user.strip())
