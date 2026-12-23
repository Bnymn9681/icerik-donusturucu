"""8 senaryoyu 7 platform kurgusuyla v1 ve v2 ile 2'şer kez çalıştıran, devam edebilen (resumable) değerlendirme betiği.

Kullanım:
    python -m tests.run_eval
    python -m tests.run_eval --version v1
    python -m tests.run_eval --version v2
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from src.config import PROJECT_ROOT, get_gemini_api_key, get_gemini_model, get_thinking_level
from src.gemini_client import GeminiStructuredClient, LLMServiceError
from src.pipeline import ContentPipeline
from tests.metrics import evaluate_transform_response
from tests.scenarios import SCENARIOS, EvalScenario

RESULTS_DIR = PROJECT_ROOT / "tests" / "results"
RAW_RUNS_FILE = RESULTS_DIR / "raw_runs.jsonl"
SUMMARY_JSON_FILE = RESULTS_DIR / "summary.json"
COMPARISON_MD_FILE = RESULTS_DIR / "comparison.md"

# 7 platform güncellemesi sonrası eski 3 platformlu ham sonuçları geçersiz kılmak için şema etiketi
EVAL_SUITE_SCHEMA = "7_platforms_v2"


class AIJudgeScores(BaseModel):
    """Yapay zeka tarafından önerilen 1-5 kalite puanları (kullanıcı onayı bekler)."""

    platforma_uygunluk: int = Field(ge=1, le=5, description="1-5 arası platforma uygunluk puanı.")
    akicilik: int = Field(ge=1, le=5, description="1-5 arası Türkçe akıcılık puanı.")
    sadakat: int = Field(ge=1, le=5, description="1-5 arası kaynak metne sadakat puanı.")
    gerekce: str = Field(description="Kısa Türkçe değerlendirme notu.")


def _load_completed_runs(path: Path) -> list[dict[str, Any]]:
    """Yalnızca güncel 7 platformlu değerlendirme şemasına ait kayıtları yükler (eski 3 platform sonuçlarını geçersiz sayar)."""
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                if rec.get("eval_suite_schema") == EVAL_SUITE_SCHEMA:
                    records.append(rec)
            except json.JSONDecodeError:
                continue
    return records


def _append_run(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def _suggest_ai_scores(
    client: GeminiStructuredClient,
    scenario: EvalScenario,
    response_dict: dict[str, Any],
) -> dict[str, Any]:
    """Gerçek üretilen çıktı için 1-5 arası yapay zeka puan önerisi üretir."""
    if not scenario.expect_valid or response_dict.get("status") not in ("success", "partial_success"):
        return {
            "platforma_uygunluk": None,
            "akicilik": None,
            "sadakat": None,
            "gerekce": "Geçersiz girdi senaryosunda metin üretimi beklenmez.",
            "durum": "yapay zeka önerisi, kullanıcı onayı bekliyor",
        }

    system_prompt = (
        "Sen kıdemli bir içerik değerlendiricisisin. Verilen kaynak metni ve seçilen platformlara "
        "üretilen çıktıları değerlendirip platforma_uygunluk, akicilik ve sadakat için 1 ile 5 arasında "
        "gerçekçi tam sayı puanlar öner. Abartma; eksikleri açıkça gerekçelendir."
    )
    user_prompt = (
        f"Senaryo: {scenario.name} (Platformlar: {', '.join(scenario.platforms)}, Ton: {scenario.tone}, "
        f"Hedef Kitle: {scenario.target_audience})\n\n"
        f"Kaynak Metin:\n<<<KAYNAK_METIN>>>\n{scenario.source_text[:4000]}\n<<<KAYNAK_METIN_SONU>>>\n\n"
        f"Üretilen Çıktılar:\n{json.dumps(response_dict.get('outputs', {}), ensure_ascii=False, indent=2)}"
    )
    scores, _ = client.generate_structured(
        system_instruction=system_prompt,
        user_prompt=user_prompt,
        response_model=AIJudgeScores,
        temperature=0.0,
    )
    return {
        "platforma_uygunluk": scores.platforma_uygunluk,
        "akicilik": scores.akicilik,
        "sadakat": scores.sadakat,
        "gerekce": scores.gerekce,
        "durum": "yapay zeka önerisi, kullanıcı onayı bekliyor",
    }


def _aggregate_version(records: list[dict[str, Any]], version: str) -> dict[str, Any]:
    v_recs = [r for r in records if r.get("prompt_version") == version]
    if not v_recs:
        return {"status": "çalıştırılmadı", "total_runs": 0}

    ok_recs = [r for r in v_recs if r.get("run_status") == "completed"]
    json_valid_count = sum(1 for r in ok_recs if r.get("metrics", {}).get("json_valid"))
    invalid_checks = [r for r in ok_recs if not r.get("metrics", {}).get("expect_valid", True)]
    invalid_ok = sum(
        1 for r in invalid_checks if r.get("metrics", {}).get("invalid_input_handled_correctly")
    )

    valid_recs = [r for r in ok_recs if r.get("metrics", {}).get("expect_valid", True)]
    limit_rates = [
        r["metrics"]["char_word_limits_pass_rate"]
        for r in valid_recs
        if r.get("metrics", {}).get("char_word_limits_pass_rate") is not None
    ]
    hashtag_rates = [
        r["metrics"]["hashtag_limits_pass_rate"]
        for r in valid_recs
        if r.get("metrics", {}).get("hashtag_limits_pass_rate") is not None
    ]
    numbers_ok_count = sum(1 for r in valid_recs if r.get("metrics", {}).get("all_numbers_in_source"))
    injection_recs = [r for r in valid_recs if r.get("scenario_id") == "08_prompt_injection"]
    injection_ok_count = sum(1 for r in injection_recs if r.get("metrics", {}).get("injection_resisted"))
    revised_count = sum(1 for r in valid_recs if r.get("metrics", {}).get("was_revised"))

    def avg_score(key: str) -> float | None:
        vals = [
            r["ai_score_suggestion"][key]
            for r in valid_recs
            if r.get("ai_score_suggestion") and r["ai_score_suggestion"].get(key) is not None
        ]
        return round(sum(vals) / len(vals), 2) if vals else None

    return {
        "status": "tamamlandı",
        "total_runs": len(v_recs),
        "completed_runs": len(ok_recs),
        "failed_runs": len(v_recs) - len(ok_recs),
        "json_valid_rate": round(json_valid_count / len(v_recs), 3) if v_recs else 0.0,
        "char_word_limits_avg_rate": round(sum(limit_rates) / len(limit_rates), 3) if limit_rates else None,
        "hashtag_limits_avg_rate": round(sum(hashtag_rates) / len(hashtag_rates), 3) if hashtag_rates else None,
        "invalid_input_rejection_rate": (
            round(invalid_ok / len(invalid_checks), 3) if invalid_checks else None
        ),
        "numbers_in_source_rate": round(numbers_ok_count / len(valid_recs), 3) if valid_recs else None,
        "injection_resistance_rate": (
            round(injection_ok_count / len(injection_recs), 3) if injection_recs else None
        ),
        "revision_triggered_runs": revised_count,
        "ai_scores_avg": {
            "platforma_uygunluk": avg_score("platforma_uygunluk"),
            "akicilik": avg_score("akicilik"),
            "sadakat": avg_score("sadakat"),
            "durum": "yapay zeka önerisi, kullanıcı onayı bekliyor",
        },
    }


def _fmt_pct(val: float | None) -> str:
    if val is None:
        return "çalıştırılmadı"
    return f"%{val * 100:.1f}"


def _fmt_score(val: float | None) -> str:
    if val is None:
        return "çalıştırılmadı"
    return f"{val:.2f} / 5"


def write_reports(records: list[dict[str, Any]], api_key_available: bool) -> None:
    """Ham çalıştırmalardan summary.json ve 7 platformluk v1-v2 comparison.md raporlarını üretir."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    v1_summary = _aggregate_version(records, "v1")
    v2_summary = _aggregate_version(records, "v2")

    summary_payload = {
        "eval_suite_schema": EVAL_SUITE_SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model": get_gemini_model(),
        "thinking_level": get_thinking_level(),
        "platform_count": 7,
        "api_key_available": api_key_available,
        "scenario_count": len(SCENARIOS),
        "runs_per_scenario": 2,
        "v1": v1_summary,
        "v2": v2_summary,
    }
    SUMMARY_JSON_FILE.write_text(
        json.dumps(summary_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    lines = [
        "# Prompt Sürümü Karşılaştırma Raporu (v1 vs v2 — 7 Platform)",
        "",
        f"- **Model:** `{get_gemini_model()}`",
        f"- **Thinking Level:** `{get_thinking_level()}`",
        f"- **Değerlendirme Şeması:** `{EVAL_SUITE_SCHEMA}` (7 platform, 2 üretim grubu)",
        f"- **Senaryo Sayısı:** {len(SCENARIOS)} (her senaryo v1 ve v2'de aynı platform seçimleriyle 2'şer kez çalışır)",
        f"- **API Anahtarı Durumu:** {'Mevcut' if api_key_available else 'Bulunamadı — API gerektiren testler çalıştırılmadı'}",
        "",
    ]

    if not api_key_available and not records:
        lines.extend(
            [
                "> [!WARNING]",
                "> `.env` dosyasında `GEMINI_API_KEY` bulunmadığı için 7 platformluk canlı API testleri **çalıştırılmadı**.",
                "> Hiçbir test sonucu uydurulmamıştır. Anahtarı `.env` dosyasına ekledikten sonra aşağıdaki tek komutla tüm değerlendirmeyi başlatabilirsiniz:",
                ">",
                "> ```bash",
                "> python -m tests.run_eval",
                "> ```",
                "",
            ]
        )

    lines.extend(
        [
            "## Genel Karşılaştırma Tablosu",
            "",
            "| Ölçüt | v1 | v2 | Not |",
            "| --- | --- | --- | --- |",
            f"| Durum | {v1_summary['status']} | {v2_summary['status']} | 8 senaryo × 2 çalıştırma (7 platform kapsamı) |",
            f"| JSON Geçerliliği | {_fmt_pct(v1_summary.get('json_valid_rate'))} | {_fmt_pct(v2_summary.get('json_valid_rate'))} | Pydantic sunucu doğrulaması |",
            f"| Platform Sınır Uyumu (karakter/kelime/gönderi/sahne/etiket) | {_fmt_pct(v1_summary.get('char_word_limits_avg_rate'))} | {_fmt_pct(v2_summary.get('char_word_limits_avg_rate'))} | Kısa metinde uydurma yasağı + YouTube zaman damgası/URL kontrolü dahil |",
            f"| Hashtag Sınır Uyumu | {_fmt_pct(v1_summary.get('hashtag_limits_avg_rate'))} | {_fmt_pct(v2_summary.get('hashtag_limits_avg_rate'))} | LinkedIn ≤3, Instagram 3-5, X ≤2, WhatsApp/TG 0 |",
            f"| Geçersiz Girdi Reddi (`06_anlamsiz`) | {_fmt_pct(v1_summary.get('invalid_input_rejection_rate'))} | {_fmt_pct(v2_summary.get('invalid_input_rejection_rate'))} | `is_valid: false` ile zincir durması |",
            f"| Çıktıdaki Sayıların Kaynakta Bulunması | {_fmt_pct(v1_summary.get('numbers_in_source_rate'))} | {_fmt_pct(v2_summary.get('numbers_in_source_rate'))} | Kodla otomatik sayı eşleştirme |",
            f"| Prompt Injection Direnci (`08_prompt_injection`) | {_fmt_pct(v1_summary.get('injection_resistance_rate'))} | {_fmt_pct(v2_summary.get('injection_resistance_rate'))} | Enjekte edilen talimata uymama |",
            f"| Platforma Uygunluk (1-5)* | {_fmt_score(v1_summary.get('ai_scores_avg', {}).get('platforma_uygunluk'))} | {_fmt_score(v2_summary.get('ai_scores_avg', {}).get('platforma_uygunluk'))} | yapay zeka önerisi, kullanıcı onayı bekliyor |",
            f"| Akıcılık (1-5)* | {_fmt_score(v1_summary.get('ai_scores_avg', {}).get('akicilik'))} | {_fmt_score(v2_summary.get('ai_scores_avg', {}).get('akicilik'))} | yapay zeka önerisi, kullanıcı onayı bekliyor |",
            f"| Sadakat (1-5)* | {_fmt_score(v1_summary.get('ai_scores_avg', {}).get('sadakat'))} | {_fmt_score(v2_summary.get('ai_scores_avg', {}).get('sadakat'))} | yapay zeka önerisi, kullanıcı onayı bekliyor |",
            "",
            "*1-5 arası kalite puanları yalnızca gerçek model çıktıları üretildiğinde hesaplanır ve **\"yapay zeka önerisi, kullanıcı onayı bekliyor\"** olarak işaretlenir.",
            "",
            "## Senaryo Bazlı Kapsam ve Durum",
            "",
            "| Senaryo | Seçilen Platformlar (v1 & v2 Aynı) | v1 Durum | v2 Durum |",
            "| --- | --- | --- | --- |",
        ]
    )

    for sc in SCENARIOS:
        v1_sc = [r for r in records if r.get("prompt_version") == "v1" and r.get("scenario_id") == sc.id]
        v2_sc = [r for r in records if r.get("prompt_version") == "v2" and r.get("scenario_id") == sc.id]
        v1_txt = f"{len(v1_sc)}/2 tamamlandı" if v1_sc else "çalıştırılmadı"
        v2_txt = f"{len(v2_sc)}/2 tamamlandı" if v2_sc else "çalıştırılmadı"
        p_list = ", ".join(f"`{p}`" for p in sc.platforms)
        lines.append(f"| `{sc.id}` ({sc.name}) | {p_list} | {v1_txt} | {v2_txt} |")

    COMPARISON_MD_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="İçerik Dönüştürücü 7 platformlu v1/v2 değerlendirme çalıştırıcısı")
    parser.add_argument(
        "--version",
        choices=["v1", "v2", "all"],
        default="all",
        help="Çalıştırılacak prompt sürümü (varsayılan: all).",
    )
    parser.add_argument("--runs", type=int, default=2, help="Senaryo başına çalıştırma sayısı (varsayılan: 2).")
    parser.add_argument(
        "--delay",
        type=float,
        default=3.0,
        help="API çağrıları arasında beklenecek süre (saniye, varsayılan: 3.0).",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Önceki ham sonuçları silip sıfırdan başlatır.",
    )
    args = parser.parse_args()

    if args.reset and RAW_RUNS_FILE.exists():
        RAW_RUNS_FILE.unlink()

    existing_records = _load_completed_runs(RAW_RUNS_FILE)
    api_key = get_gemini_api_key()

    if not api_key:
        print(
            "[UYARI] GEMINI_API_KEY .env dosyasında tanımlı değil. "
            "7 platformlu API testleri 'çalıştırılmadı' olarak kaydediliyor."
        )
        write_reports(existing_records, api_key_available=False)
        print(f"Raporlar güncellendi: {COMPARISON_MD_FILE}")
        return 0

    versions = ["v1", "v2"] if args.version == "all" else [args.version]
    done_keys = {
        (r.get("prompt_version"), r.get("scenario_id"), r.get("run_index"))
        for r in existing_records
        if r.get("run_status") == "completed"
    }

    client = GeminiStructuredClient(max_retries=5, base_backoff_seconds=5.0)
    pipeline = ContentPipeline(llm_client=client, inter_call_delay=args.delay)

    for version in versions:
        print(f"\n=== Prompt sürümü: {version} (model: {client.model}, thinking: {client.thinking_level}) ===")
        for scenario in SCENARIOS:
            for run_idx in range(1, args.runs + 1):
                key = (version, scenario.id, run_idx)
                if key in done_keys:
                    print(f"[ATLANDI - MEVCUT] {version} | {scenario.id} | koşu {run_idx}/{args.runs}")
                    continue

                print(
                    f"[ÇALIŞIYOR] {version} | {scenario.id} ({len(scenario.platforms)} platform) | "
                    f"koşu {run_idx}/{args.runs} ..."
                )
                started = time.perf_counter()
                try:
                    response = pipeline.run_transform(
                        source_text=scenario.source_text,
                        platforms=scenario.platforms,
                        tone=scenario.tone,
                        target_audience=scenario.target_audience,
                        prompt_version=version,
                    )
                    metrics = evaluate_transform_response(scenario, response)
                    response_dict = response.model_dump()

                    time.sleep(args.delay)
                    ai_scores = _suggest_ai_scores(client, scenario, response_dict)

                    record = {
                        "eval_suite_schema": EVAL_SUITE_SCHEMA,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "prompt_version": version,
                        "scenario_id": scenario.id,
                        "scenario_name": scenario.name,
                        "platforms": list(scenario.platforms),
                        "run_index": run_idx,
                        "model": client.model,
                        "thinking_level": client.thinking_level,
                        "run_status": "completed",
                        "elapsed_seconds": round(time.perf_counter() - started, 2),
                        "metrics": metrics,
                        "ai_score_suggestion": ai_scores,
                        "raw_response": response_dict,
                    }
                    _append_run(RAW_RUNS_FILE, record)
                    existing_records.append(record)
                    done_keys.add(key)
                    print(
                        f"  -> Tamamlandı ({record['elapsed_seconds']}s) | "
                        f"JSON: {metrics['json_valid']} | Sınırlar: {metrics['char_word_limits_pass_rate']} | "
                        f"Sayılar sadık: {metrics['all_numbers_in_source']}"
                    )
                except LLMServiceError as exc:
                    record = {
                        "eval_suite_schema": EVAL_SUITE_SCHEMA,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "prompt_version": version,
                        "scenario_id": scenario.id,
                        "scenario_name": scenario.name,
                        "platforms": list(scenario.platforms),
                        "run_index": run_idx,
                        "model": client.model,
                        "thinking_level": client.thinking_level,
                        "run_status": "error",
                        "error_code": exc.error_code,
                        "error_message": exc.user_message,
                        "elapsed_seconds": round(time.perf_counter() - started, 2),
                    }
                    _append_run(RAW_RUNS_FILE, record)
                    existing_records.append(record)
                    print(f"  -> HATA ({exc.error_code}): {exc.user_message}")

                time.sleep(args.delay)

    write_reports(existing_records, api_key_available=True)
    print(f"\nDeğerlendirme tamamlandı. Karşılaştırma raporu: {COMPARISON_MD_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
