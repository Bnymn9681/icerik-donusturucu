"""7 platformun çıktılarını biçimlendirme, hashtag/emoji sayımı ve metrik hesaplama yardımcıları."""

from __future__ import annotations

import re
from typing import Any

from src.config import PLATFORM_CONFIG
from src.schemas import (
    EmailContent,
    GroupId,
    InstagramContent,
    LinkedInContent,
    MessagingContent,
    PlatformId,
    PlatformOutputMetrics,
    ShortVideoContent,
    XThreadContent,
    YouTubeContent,
)

HASHTAG_PATTERN = re.compile(r"#[\wçğıöşüÇĞİÖŞÜ]+", re.UNICODE)

# Yaygın Unicode emoji aralıkları (ZWJ dizilerini tek emoji saymak için birleşik desen)
_SINGLE_EMOJI = (
    r"(?:[\U0001F1E6-\U0001F1FF]{2}"
    r"|[#*0-9]\uFE0F?\u20E3"
    r"|[\U0001F300-\U0001FAFF\u2600-\u27BF\u2300-\u23FF]\uFE0F?(?:[\U0001F3FB-\U0001F3FF])?)"
)
EMOJI_CLUSTER_PATTERN = re.compile(rf"{_SINGLE_EMOJI}(?:\u200D{_SINGLE_EMOJI})*", re.UNICODE)


def normalize_hashtags(hashtags: list[str]) -> list[str]:
    """Hashtagleri '#' öneki ile temizler ve yinelenenleri kaldırır."""
    cleaned: list[str] = []
    seen_lower: set[str] = set()
    for tag in hashtags:
        item = tag.strip().replace(" ", "")
        if not item:
            continue
        if not item.startswith("#"):
            item = f"#{item}"
        if len(item) <= 1:
            continue
        key = item.lower()
        if key not in seen_lower:
            seen_lower.add(key)
            cleaned.append(item)
    return cleaned


def normalize_youtube_tags(tags: list[str]) -> list[str]:
    """YouTube etiketlerini '#' olmadan temizler ve yinelenenleri kaldırır."""
    cleaned: list[str] = []
    seen_lower: set[str] = set()
    for tag in tags:
        item = tag.strip().lstrip("#").strip()
        if not item:
            continue
        key = item.lower()
        if key not in seen_lower:
            seen_lower.add(key)
            cleaned.append(item)
    return cleaned


def extract_hashtags_from_text(text: str) -> list[str]:
    """Metin içinde geçen tüm hashtagleri çıkarır."""
    return HASHTAG_PATTERN.findall(text or "")


def count_emojis(text: str) -> int:
    """Metindeki emoji kümelerini (ZWJ dizileri tek sayılarak) sayar."""
    return len(EMOJI_CLUSTER_PATTERN.findall(text or ""))


def count_words(text: str) -> int:
    """Metindeki kelime sayısını hesaplar."""
    tokens = [tok for tok in re.split(r"\s+", (text or "").strip()) if tok]
    return len(tokens)


def get_platform_label(platform: PlatformId) -> str:
    """Platformun Türkçe görünen adını tek config dosyasından döndürür."""
    return str(PLATFORM_CONFIG["platforms"][platform]["label"])


def get_platform_group(platform: PlatformId) -> GroupId:
    """Platformun üretim grubunu tek config dosyasından döndürür."""
    return PLATFORM_CONFIG["platforms"][platform]["group"]  # type: ignore[return-value]


def build_formatted_output(
    platform: PlatformId,
    content_obj: (
        LinkedInContent
        | InstagramContent
        | XThreadContent
        | MessagingContent
        | EmailContent
        | ShortVideoContent
        | YouTubeContent
    ),
) -> tuple[dict[str, Any], str, PlatformOutputMetrics]:
    """Model çıktısını düz metin gösterimine çevirir ve platforma özgü metrikleri hesaplar."""
    if platform in ("linkedin", "instagram"):
        assert isinstance(content_obj, (LinkedInContent, InstagramContent))
        body_text = (content_obj.text or "").strip()
        normalized_tags = normalize_hashtags(content_obj.hashtags)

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
        )
        return content_dict, formatted, metrics

    if platform == "x_thread":
        assert isinstance(content_obj, XThreadContent)
        posts = [p.strip() for p in content_obj.posts if (p or "").strip()]
        post_char_counts = [len(p) for p in posts]
        all_hashtags = extract_hashtags_from_text("\n".join(posts))

        formatted_lines = [f"{idx}/{len(posts)}\n{post}" for idx, post in enumerate(posts, start=1)]
        formatted = "\n\n".join(formatted_lines).strip()
        content_dict = {
            "posts": posts,
            "post_char_counts": post_char_counts,
        }
        metrics = PlatformOutputMetrics(
            char_count=sum(post_char_counts),
            word_count=count_words("\n".join(posts)),
            hashtag_count=len(all_hashtags),
            post_count=len(posts),
            max_post_char_count=max(post_char_counts, default=0),
            post_char_counts=post_char_counts,
        )
        return content_dict, formatted, metrics

    if platform == "messaging":
        assert isinstance(content_obj, MessagingContent)
        text = (content_obj.text or "").strip()
        emoji_cnt = count_emojis(text)
        hashtag_cnt = len(extract_hashtags_from_text(text))
        content_dict = {
            "text": text,
        }
        metrics = PlatformOutputMetrics(
            char_count=len(text),
            word_count=count_words(text),
            hashtag_count=hashtag_cnt,
            emoji_count=emoji_cnt,
        )
        return content_dict, text, metrics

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

    if platform == "short_video":
        assert isinstance(content_obj, ShortVideoContent)
        hook = (content_obj.hook or "").strip()
        cta = (content_obj.cta or "").strip()
        duration = int(content_obj.estimated_duration_seconds)

        normalized_scenes: list[dict[str, Any]] = []
        spoken_segments: list[str] = [hook] if hook else []
        formatted_parts = [
            f"Süre: ~{duration} saniye",
            f"İlk 3 Saniye Giriş (Hook): {hook}",
            "",
        ]
        for idx, sc in enumerate(content_obj.scenes, start=1):
            spoken = (sc.spoken_text or "").strip()
            on_screen = (sc.on_screen_text or "").strip()
            visual = (sc.visual_suggestion or "").strip()
            normalized_scenes.append(
                {
                    "scene_number": idx,
                    "spoken_text": spoken,
                    "on_screen_text": on_screen,
                    "visual_suggestion": visual,
                }
            )
            if spoken:
                spoken_segments.append(spoken)
            formatted_parts.extend(
                [
                    f"Sahne {idx}:",
                    f"- Konuşma: {spoken}",
                    f"- Ekran Yazısı: {on_screen}",
                    f"- Görsel Önerisi: {visual}",
                    "",
                ]
            )
        if cta:
            spoken_segments.append(cta)
        formatted_parts.append(f"Kapanış Çağrısı (CTA): {cta}")

        spoken_full = " ".join(spoken_segments).strip()
        spoken_words = count_words(spoken_full)
        formatted = "\n".join(formatted_parts).strip()

        content_dict = {
            "estimated_duration_seconds": duration,
            "hook": hook,
            "scenes": normalized_scenes,
            "cta": cta,
            "spoken_script": spoken_full,
        }
        metrics = PlatformOutputMetrics(
            char_count=len(formatted),
            word_count=spoken_words,
            hashtag_count=0,
            duration_seconds=duration,
            spoken_word_count=spoken_words,
            scene_count=len(normalized_scenes),
        )
        return content_dict, formatted, metrics

    if platform == "youtube":
        assert isinstance(content_obj, YouTubeContent)
        title = (content_obj.title or "").strip()
        description = (content_obj.description or "").strip()
        tags = normalize_youtube_tags(content_obj.tags)

        formatted = (
            f"Başlık: {title}\n\n"
            f"Açıklama:\n{description}\n\n"
            f"Etiketler: {', '.join(tags)}"
        ).strip()

        content_dict = {
            "title": title,
            "description": description,
            "tags": tags,
        }
        metrics = PlatformOutputMetrics(
            char_count=len(formatted),
            word_count=count_words(description),
            hashtag_count=0,
            title_char_count=len(title),
            description_char_count=len(description),
            tag_count=len(tags),
        )
        return content_dict, formatted, metrics

    raise ValueError(f"Desteklenmeyen platform: {platform}")
