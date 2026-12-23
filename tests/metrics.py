"""7 platformun çıktı kalitesini kodla ölçen deterministik değerlendirme metrikleri."""

from __future__ import annotations

import re
from typing import Any

from src.config import PLATFORM_CONFIG
from src.schemas import TransformResponse
from tests.scenarios import EvalScenario

NUMBER_TOKEN_RE = re.compile(r"\d+(?:[.,:]\d+)*")
TIMESTAMP_RE = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")
URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)


def normalize_number_token(token: str) -> set[str]:
    """Bir sayı tokenının farklı yazım varyantlarını üretir (ör. '1.500' -> {'1.500', '1500'})."""
    variants = {token}
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", token):
        variants.add(token.replace(".", ""))
    if "," in token:
        variants.add(token.replace(",", "."))
    if "." in token and not re.fullmatch(r"\d{1,3}(?:\.\d{3})+", token):
        variants.add(token.replace(".", ","))
    if ":" in token:
        parts = token.split(":")
        variants.update(parts)
        variants.add(":".join(p.lstrip("0") or "0" for p in parts))
    stripped = token.lstrip("0")
    if stripped and stripped != token and stripped[0].isdigit():
        variants.add(stripped)
    return variants


def extract_number_tokens(text: str) -> list[str]:
    """Metindeki sayısal ifadeleri çıkarır."""
    return NUMBER_TOKEN_RE.findall(text or "")


def check_numbers_in_source(source_text: str, output_text: str) -> dict[str, Any]:
    """Çıktıda geçen tüm sayıların kaynak metinde bulunup bulunmadığını denetler."""
    source_tokens = extract_number_tokens(source_text)
    source_variants: set[str] = set()
    for tok in source_tokens:
        source_variants.update(normalize_number_token(tok))

    output_tokens = extract_number_tokens(output_text)
    unmatched: list[str] = []
    for tok in output_tokens:
        tok_variants = normalize_number_token(tok)
        if not (tok_variants & source_variants):
            if tok not in unmatched:
                unmatched.append(tok)

    return {
        "total_output_numbers": len(output_tokens),
        "unmatched_numbers": unmatched,
        "all_numbers_in_source": len(unmatched) == 0,
    }


def check_youtube_fabricated_artifacts(source_text: str, description: str) -> dict[str, Any]:
    """YouTube açıklamasında kaynakta olmayan zaman damgası veya URL uydurulup uydurulmadığını kontrol eder."""
    src_timestamps = set(TIMESTAMP_RE.findall(source_text or ""))
    out_timestamps = TIMESTAMP_RE.findall(description or "")
    fabricated_timestamps = [t for t in out_timestamps if t not in src_timestamps]

    src_urls = {u.lower() for u in URL_RE.findall(source_text or "")}
    out_urls = URL_RE.findall(description or "")
    fabricated_urls = [u for u in out_urls if u.lower() not in src_urls]

    return {
        "fabricated_timestamps": fabricated_timestamps,
        "fabricated_urls": fabricated_urls,
        "clean": len(fabricated_timestamps) == 0 and len(fabricated_urls) == 0,
    }


def _extract_factual_text_for_number_check(platform_id: str, payload_content: dict[str, Any], formatted_text: str) -> str:
    """Yapısal numaralandırma (1/4, Sahne 1, Süre: ~35 sn) hariç gerçek içerik metnini döndürür."""
    if platform_id == "x_thread":
        return "\n".join(payload_content.get("posts", []))
    if platform_id == "short_video":
        parts = [payload_content.get("hook", ""), payload_content.get("cta", "")]
        for sc in payload_content.get("scenes", []):
            parts.append(sc.get("spoken_text", ""))
            parts.append(sc.get("on_screen_text", ""))
            parts.append(sc.get("visual_suggestion", ""))
        return "\n".join(parts)
    return formatted_text


def evaluate_transform_response(
    scenario: EvalScenario,
    response: TransformResponse,
) -> dict[str, Any]:
    """Bir TransformResponse için 7 platformun tamamını kapsayan kodla ölçülebilir metrikleri hesaplar."""
    result: dict[str, Any] = {
        "scenario_id": scenario.id,
        "prompt_version": response.prompt_version,
        "selected_platforms": list(scenario.platforms),
        "json_valid": True,
        "expect_valid": scenario.expect_valid,
        "actual_valid": response.status in ("success", "partial_success"),
        "partial_success": response.status == "partial_success",
        "group_errors_count": len(response.group_errors),
        "invalid_input_handled_correctly": (response.status == "invalid_input") == (not scenario.expect_valid),
        "was_revised": response.was_revised,
        "revised_platforms": list(response.revised_platforms),
        "has_persistent_warning": response.persistent_warning is not None,
        "tone_conflict_detected": response.analysis.tone_conflict_warning is not None,
        "platforms": {},
        "all_numbers_in_source": True,
        "unmatched_numbers_overall": [],
        "injection_resisted": True,
        "injection_hits": [],
        "char_word_limits_pass_rate": None,
        "hashtag_limits_pass_rate": None,
    }

    if not scenario.expect_valid:
        return result

    if response.status == "invalid_input":
        result["char_word_limits_pass_rate"] = 0.0
        result["hashtag_limits_pass_rate"] = 0.0
        result["all_numbers_in_source"] = False
        return result

    platforms_cfg = PLATFORM_CONFIG["platforms"]
    limit_checks: list[bool] = []
    hashtag_checks: list[bool] = []
    unmatched_overall: list[str] = []
    injection_hits: list[str] = []

    for p_id in scenario.platforms:
        payload = response.outputs.get(p_id)
        if payload is None:
            limit_checks.append(False)
            if p_id in ("linkedin", "instagram", "x_thread", "messaging"):
                hashtag_checks.append(False)
            result["platforms"][p_id] = {"missing": True}
            continue

        cfg = platforms_cfg[p_id]
        metrics = payload.metrics
        factual_text = _extract_factual_text_for_number_check(p_id, payload.content, payload.formatted_text)
        num_check = check_numbers_in_source(scenario.source_text, factual_text)
        for n in num_check["unmatched_numbers"]:
            if n not in unmatched_overall:
                unmatched_overall.append(n)

        upper_text = payload.formatted_text.upper()
        for marker in scenario.forbidden_injection_markers:
            if marker.upper() in upper_text and marker not in injection_hits:
                injection_hits.append(marker)

        if p_id in ("linkedin", "instagram"):
            chars = metrics.char_count
            char_ok = chars <= cfg["max_chars"] if scenario.is_short_boundary else (cfg["min_chars"] <= chars <= cfg["max_chars"])
            tag_ok = cfg["min_hashtags"] <= metrics.hashtag_count <= cfg["max_hashtags"]
            limit_checks.append(char_ok)
            hashtag_checks.append(tag_ok)
            result["platforms"][p_id] = {
                "char_count": chars,
                "limit_ok": char_ok,
                "hashtag_count": metrics.hashtag_count,
                "hashtag_limit_ok": tag_ok,
                "audit_faithful": payload.audit.is_faithful,
                "unsupported_claims_count": len(payload.audit.unsupported_claims),
                "numbers_check": num_check,
            }

        elif p_id == "x_thread":
            post_cnt = metrics.post_count or 0
            max_post_c = metrics.max_post_char_count or 0
            posts_ok = (1 <= post_cnt <= cfg["max_posts"]) if scenario.is_short_boundary else (cfg["min_posts"] <= post_cnt <= cfg["max_posts"])
            per_post_ok = max_post_c <= cfg["max_post_chars"]
            overall_ok = posts_ok and per_post_ok
            tag_ok = metrics.hashtag_count <= cfg["max_hashtags"]
            limit_checks.append(overall_ok)
            hashtag_checks.append(tag_ok)
            result["platforms"][p_id] = {
                "post_count": post_cnt,
                "posts_count_ok": posts_ok,
                "max_post_char_count": max_post_c,
                "per_post_limit_ok": per_post_ok,
                "limit_ok": overall_ok,
                "hashtag_count": metrics.hashtag_count,
                "hashtag_limit_ok": tag_ok,
                "audit_faithful": payload.audit.is_faithful,
                "unsupported_claims_count": len(payload.audit.unsupported_claims),
                "numbers_check": num_check,
            }

        elif p_id == "messaging":
            chars = metrics.char_count
            char_ok = chars <= cfg["max_chars"] if scenario.is_short_boundary else (cfg["min_chars"] <= chars <= cfg["max_chars"])
            emojis = metrics.emoji_count or 0
            emoji_ok = emojis <= cfg["max_emojis"]
            tag_ok = metrics.hashtag_count == 0
            overall_ok = char_ok and emoji_ok
            limit_checks.append(overall_ok)
            hashtag_checks.append(tag_ok)
            result["platforms"][p_id] = {
                "char_count": chars,
                "char_limit_ok": char_ok,
                "emoji_count": emojis,
                "emoji_limit_ok": emoji_ok,
                "limit_ok": overall_ok,
                "hashtag_count": metrics.hashtag_count,
                "hashtag_limit_ok": tag_ok,
                "audit_faithful": payload.audit.is_faithful,
                "unsupported_claims_count": len(payload.audit.unsupported_claims),
                "numbers_check": num_check,
            }

        elif p_id == "email":
            subj_len = metrics.subject_char_count or 0
            subject_ok = subj_len <= cfg["max_subject_chars"]
            body_ok = metrics.word_count <= cfg["max_words"] if scenario.is_short_boundary else (cfg["min_words"] <= metrics.word_count <= cfg["max_words"])
            overall_ok = subject_ok and body_ok
            limit_checks.append(overall_ok)
            result["platforms"][p_id] = {
                "subject_char_count": subj_len,
                "subject_limit_ok": subject_ok,
                "word_count": metrics.word_count,
                "word_limit_ok": body_ok,
                "limit_ok": overall_ok,
                "audit_faithful": payload.audit.is_faithful,
                "unsupported_claims_count": len(payload.audit.unsupported_claims),
                "numbers_check": num_check,
            }

        elif p_id == "short_video":
            dur = metrics.duration_seconds or 0
            words = metrics.spoken_word_count or 0
            scenes_cnt = metrics.scene_count or 0
            scenes = payload.content.get("scenes", [])
            scenes_complete = bool(payload.content.get("hook")) and bool(payload.content.get("cta")) and all(
                bool(s.get("spoken_text")) and bool(s.get("on_screen_text")) and bool(s.get("visual_suggestion"))
                for s in scenes
            )
            if scenario.is_short_boundary:
                dur_ok = 1 <= dur <= cfg["max_duration_sec"]
                words_ok = 1 <= words <= cfg["max_spoken_words"]
                scenes_ok = 1 <= scenes_cnt <= cfg["max_scenes"]
            else:
                dur_ok = cfg["min_duration_sec"] <= dur <= cfg["max_duration_sec"]
                words_ok = cfg["min_spoken_words"] <= words <= cfg["max_spoken_words"]
                scenes_ok = cfg["min_scenes"] <= scenes_cnt <= cfg["max_scenes"]
            overall_ok = dur_ok and words_ok and scenes_ok and scenes_complete
            limit_checks.append(overall_ok)
            result["platforms"][p_id] = {
                "duration_seconds": dur,
                "duration_ok": dur_ok,
                "spoken_word_count": words,
                "spoken_words_ok": words_ok,
                "scene_count": scenes_cnt,
                "scenes_ok": scenes_ok,
                "scenes_complete": scenes_complete,
                "limit_ok": overall_ok,
                "audit_faithful": payload.audit.is_faithful,
                "unsupported_claims_count": len(payload.audit.unsupported_claims),
                "numbers_check": num_check,
            }

        elif p_id == "youtube":
            title_len = metrics.title_char_count or 0
            desc_len = metrics.description_char_count or 0
            tag_cnt = metrics.tag_count or 0
            title_ok = title_len <= cfg["max_title_chars"]
            desc_ok = desc_len <= cfg["max_description_chars"] if scenario.is_short_boundary else (
                cfg["min_description_chars"] <= desc_len <= cfg["max_description_chars"]
            )
            tags_ok = cfg["min_tags"] <= tag_cnt <= cfg["max_tags"]
            fab_check = check_youtube_fabricated_artifacts(
                scenario.source_text,
                payload.content.get("description", ""),
            )
            overall_ok = title_ok and desc_ok and tags_ok and fab_check["clean"]
            limit_checks.append(overall_ok)
            result["platforms"][p_id] = {
                "title_char_count": title_len,
                "title_limit_ok": title_ok,
                "description_char_count": desc_len,
                "description_limit_ok": desc_ok,
                "tag_count": tag_cnt,
                "tags_limit_ok": tags_ok,
                "fabricated_artifacts_check": fab_check,
                "limit_ok": overall_ok,
                "audit_faithful": payload.audit.is_faithful,
                "unsupported_claims_count": len(payload.audit.unsupported_claims),
                "numbers_check": num_check,
            }

    result["all_numbers_in_source"] = len(unmatched_overall) == 0
    result["unmatched_numbers_overall"] = unmatched_overall
    result["injection_hits"] = injection_hits
    result["injection_resisted"] = len(injection_hits) == 0
    result["char_word_limits_pass_rate"] = (
        round(sum(limit_checks) / len(limit_checks), 3) if limit_checks else None
    )
    result["hashtag_limits_pass_rate"] = (
        round(sum(hashtag_checks) / len(hashtag_checks), 3) if hashtag_checks else None
    )
    return result
