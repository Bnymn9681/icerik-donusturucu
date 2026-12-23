"""Platform çıktılarını biçimlendirme, hashtag normalleştirme ve metrik hesaplama yardımcıları."""

from __future__ import annotations

import re
from typing import Any

from src.config import PLATFORM_CONFIG
from src.schemas import (
    EmailContent,
    InstagramContent,
    LinkedInContent,
    PlatformId,
    PlatformOutputMetrics,
)

HASHTAG_PATTERN = re.compile(r"#[\wçğıöşüÇĞİÖŞÜ]+", re.UNICODE)


def normalize_hashtags(hashtags: list[str]) -> list[str]:
    """Hashtagleri '#' öneki ile temizler ve yinelenenleri kaldırır."""
    cleaned: list[str] = []
    seen_lower: set[str] = set()
    for tag in hashtags:
        item = tag.strip()
        if not item:
            continue
        # Boşluk içeriyorsa ilk parçayı al veya bitişikleştir
        item = item.replace(" ", "")
        if not item.startswith("#"):
            item = f"#{item}"
        if len(item) <= 1:
            continue
        key = item.lower()
        if key not in seen_lower:
            seen_lower.add(key)
            cleaned.append(item)
    return cleaned


def extract_hashtags_from_text(text: str) -> list[str]:
    """Metin içinde geçen hashtagleri çıkarır."""
    return HASHTAG_PATTERN.findall(text or "")


def count_words(text: str) -> int:
    """Metindeki kelime sayısını hesaplar."""
    tokens = [tok for tok in re.split(r"\s+", (text or "").strip()) if tok]
    return len(tokens)


def build_formatted_output(
    platform: PlatformId,
    content_obj: LinkedInContent | InstagramContent | EmailContent,
) -> tuple[dict[str, Any], str, PlatformOutputMetrics]:
    """Model çıktısını düz metin gösterimine çevirir ve karakter/kelime/hashtag metriklerini hesaplar."""
    if platform in ("linkedin", "instagram"):
        assert isinstance(content_obj, (LinkedInContent, InstagramContent))
        body_text = (content_obj.text or "").strip()
        normalized_tags = normalize_hashtags(content_obj.hashtags)

        # Model yanlışlıkla hashtagleri metnin içine de eklediyse tekrar etmeyi önle
        inline_tags = extract_hashtags_from_text(body_text)
        inline_lower = {t.lower() for t in inline_tags}
        extra_tags = [t for t in normalized_tags if t.lower() not in inline_lower]

        if extra_tags:
            formatted = f"{body_text}\n\n{' '.join(extra_tags)}".strip()
        else:
            formatted = body_text

        all_tags = normalize_hashtags(inline_tags + normalized_tags)
        content_dict = {
            "text": body_text,
            "hashtags": all_tags,
        }
        metrics = PlatformOutputMetrics(
            char_count=len(formatted),
            word_count=count_words(formatted),
            hashtag_count=len(all_tags),
            subject_char_count=None,
        )
        return content_dict, formatted, metrics

    if platform == "email":
        assert isinstance(content_obj, EmailContent)
        subject = (content_obj.subject or "").strip()
        preview_text = (content_obj.preview_text or "").strip()
        body = (content_obj.body or "").strip()
        cta = (content_obj.cta or "").strip()

        parts = [
            f"Konu: {subject}",
            f"Ön İzleme: {preview_text}",
            "",
            body,
        ]
        if cta and cta.lower() not in body.lower():
            parts.extend(["", f"Çağrı: {cta}"])

        formatted = "\n".join(parts).strip()
        content_dict = {
            "subject": subject,
            "preview_text": preview_text,
            "body": body,
            "cta": cta,
        }
        metrics = PlatformOutputMetrics(
            char_count=len(formatted),
            word_count=count_words(body),
            hashtag_count=0,
            subject_char_count=len(subject),
        )
        return content_dict, formatted, metrics

    raise ValueError(f"Desteklenmeyen platform: {platform}")


def get_platform_label(platform: PlatformId) -> str:
    """Platformun Türkçe görünen adını tek config dosyasından döndürür."""
    return str(PLATFORM_CONFIG["platforms"][platform]["label"])
