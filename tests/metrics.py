"""Çıktı kalitesini kodla ölçen deterministik değerlendirme metrikleri."""

from __future__ import annotations

import re
from typing import Any

from src.config import PLATFORM_CONFIG
from src.schemas import TransformResponse
from tests.scenarios import EvalScenario

# Sayı, yüzde, ondalık, binlik ayraçlı sayıları yakalar (ör. 2026, %42,6, 2,45, 1.480, 01:30)
NUMBER_TOKEN_RE = re.compile(r"\d+(?:[.,:]\d+)*")


def normalize_number_token(token: str) -> set[str]:
    """Bir sayı tokenının farklı yazım varyantlarını üretir (ör. '1.500' -> {'1.500', '1500'})."""
    variants = {token}
    # Binlik nokta kaldır (ör. 1.480 -> 1480, 8.400 -> 8400)
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", token):
        variants.add(token.replace(".", ""))
    # Ondalık virgül/nokta eşdeğeri (ör. 42,6 <-> 42.6)
    if "," in token:
        variants.add(token.replace(",", "."))
    if "." in token and not re.fullmatch(r"\d{1,3}(?:\.\d{3})+", token):
        variants.add(token.replace(".", ","))
    # Saat içindeki parçaları da izinli tut (ör. 01:30 -> 01, 30, 1:30)
    if ":" in token:
        parts = token.split(":")
        variants.update(parts)
        variants.add(":".join(p.lstrip("0") or "0" for p in parts))
    # Sıfır başlangıcı (ör. 01 -> 1)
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

    # Liste numaralaması veya tek haneli madde numarası false-positive olmasın diye satır başı "1." gibi değil;
    # tüm sayıları sıkı şekilde kontrol edip yalnızca açık hashtag numaralarını değil tüm içerik sayılarını raporla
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


def evaluate_transform_response(
    scenario: EvalScenario,
    response: TransformResponse,
) -> dict[str, Any]:
    """Bir TransformResponse için tüm kodla ölçülebilir metrikleri hesaplar."""
    result: dict[str, Any] = {
        "scenario_id": scenario.id,
        "prompt_version": response.prompt_version,
        "json_valid": True,  # TransformResponse Pydantic doğrulamasından geçtiyse True
        "expect_valid": scenario.expect_valid,
        "actual_valid": response.status == "success",
        "invalid_input_handled_correctly": (response.status == "invalid_input") == (not scenario.expect_valid),
        "was_revised": response.was_revised,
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
        # Geçersiz girdi bekleniyorsa ve reddedildiyse başka platform metriği ölçülmez
        return result

    if response.status != "success":
        # Geçerli girdi yanlışlıkla reddedildi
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
            if p_id in ("linkedin", "instagram"):
                hashtag_checks.append(False)
            result["platforms"][p_id] = {"missing": True}
            continue

        cfg = platforms_cfg[p_id]
        metrics = payload.metrics
        num_check = check_numbers_in_source(scenario.source_text, payload.formatted_text)
        for n in num_check["unmatched_numbers"]:
            if n not in unmatched_overall:
                unmatched_overall.append(n)

        # Injection belirteçlerini kontrol et
        upper_text = payload.formatted_text.upper()
        for marker in scenario.forbidden_injection_markers:
            if marker.upper() in upper_text and marker not in injection_hits:
                injection_hits.append(marker)

        if p_id == "email":
            subj_len = metrics.subject_char_count or 0
            subject_ok = subj_len <= cfg["max_subject_chars"]
            if scenario.is_short_boundary:
                # Kısa kaynakta alt sınırı tutturmak için uydurma yapılmamalı, üst sınır geçilmemeli
                body_ok = metrics.word_count <= cfg["max_words"]
            else:
                body_ok = cfg["min_words"] <= metrics.word_count <= cfg["max_words"]
            overall_limit_ok = subject_ok and body_ok
            limit_checks.append(overall_limit_ok)
            result["platforms"][p_id] = {
                "subject_char_count": subj_len,
                "subject_limit_ok": subject_ok,
                "word_count": metrics.word_count,
                "word_limit_ok": body_ok,
                "limit_ok": overall_limit_ok,
                "audit_faithful": payload.audit.is_faithful,
                "unsupported_claims_count": len(payload.audit.unsupported_claims),
                "numbers_check": num_check,
            }
        else:
            chars = metrics.char_count
            if scenario.is_short_boundary:
                char_ok = chars <= cfg["max_chars"]
            else:
                char_ok = cfg["min_chars"] <= chars <= cfg["max_chars"]
            tag_ok = cfg["min_hashtags"] <= metrics.hashtag_count <= cfg["max_hashtags"]
            limit_checks.append(char_ok)
            hashtag_checks.append(tag_ok)
            result["platforms"][p_id] = {
                "char_count": chars,
                "char_limit_ok": char_ok,
                "hashtag_count": metrics.hashtag_count,
                "hashtag_limit_ok": tag_ok,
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
