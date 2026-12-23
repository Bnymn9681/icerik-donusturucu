"""İçerik Dönüştürücü birim ve entegrasyon testleri (API anahtarı gerektirmez)."""

from __future__ import annotations

from pathlib import Path
import asyncio
from typing import Any, TypeVar

import httpx
import pytest
from pydantic import BaseModel

from src.app import SAMPLE_SOURCE_TEXT, app, get_pipeline
from src.config import PLATFORM_CONFIG, PUBLIC_DIR
from src.formatter import build_formatted_output
from src.gemini_client import InvalidModelOutputError, MissingAPIKeyError, RateLimitError
from src.pipeline import ContentPipeline
from src.prompt_loader import PromptLoader
from src.schemas import (
    AnalysisResult,
    AuditResult,
    EmailContent,
    FactItem,
    GenerationResult,
    InstagramContent,
    LinkedInContent,
    PlatformAudit,
)
from tests.metrics import check_numbers_in_source, evaluate_transform_response
from tests.scenarios import SCENARIOS

T = TypeVar("T", bound=BaseModel)


class MockLLMClient:
    """Testler için deterministik yanıtlar dönen sahte Gemini istemcisi."""

    def __init__(self, responses: list[BaseModel | Exception]) -> None:
        self.model = "gemini-3.5-flash-lite"
        self.thinking_level = "low"
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def generate_structured(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
        response_model: type[T],
        temperature: float = 0.2,
    ) -> tuple[T, str]:
        self.calls.append(
            {
                "response_model": response_model.__name__,
                "system_instruction": system_instruction,
                "user_prompt": user_prompt,
                "temperature": temperature,
            }
        )
        if not self._responses:
            raise AssertionError(f"Beklenmeyen ekstra LLM çağrısı: {response_model.__name__}")
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        assert isinstance(item, response_model), f"Beklenen {response_model}, gelen {type(item)}"
        return item, item.model_dump_json()


def _valid_analysis() -> AnalysisResult:
    return AnalysisResult(
        is_valid=True,
        invalid_reason=None,
        main_message="2026'da Türkiye'de yazılım şirketlerinin %64'ü hibrit çalışmayı kalıcı hale getirdi.",
        key_points=[
            "180 teknoloji ekibinde teslimat hızı %18 arttı.",
            "Planlanmamış toplantılar %27 azaldı.",
            "Katılımcıların %41'i mesai sonrası bildirimlerden yoruluyor.",
        ],
        facts=[
            FactItem(category="sayi", detail="%64 hibrit çalışma oranı"),
            FactItem(category="sayi", detail="180 teknoloji ekibi"),
            FactItem(category="isim", detail="Dr. Selin Kaya"),
        ],
        source_tone="Bilgilendirici ve nesnel",
        tone_conflict_warning=None,
        is_short_source=False,
    )


def _valid_generation() -> GenerationResult:
    return GenerationResult(
        linkedin=LinkedInContent(
            text=(
                "Hibrit çalışma sadece evden çalışmak değil; yazılı iletişim kültürünü yeniden kurmak demek.\n\n"
                "2026 yılında Türkiye'deki orta ölçekli yazılım şirketlerinin %64'ü hibrit modeli kalıcı hale getirdi. "
                "Ankara ve İstanbul'da 180 teknoloji ekibiyle yapılan saha araştırması, haftada 2 gün ofis ve 3 gün "
                "uzaktan düzende teslimat hızının %18 arttığını, planlanmamış toplantıların ise %27 azaldığını gösteriyor.\n\n"
                "Dijital Çalışma Enstitüsü'nden Dr. Selin Kaya'nın vurguladığı gibi net karar belgeleri kullanan ekipler "
                "yeni geliştiricilerin uyum sürecini 6 haftadan 3,5 haftaya indirdi.\n\n"
                "Buna karşın %41 mesai sonrası bildirimlerden yorulduğunu belirtiyor. Sizin ekibinizde ortak odak saatleri "
                "nasıl planlanıyor?"
            ),
            hashtags=["#HibritÇalışma", "#YazılımEkipleri", "#Verimlilik"],
        ),
        instagram=InstagramContent(
            text=(
                "Hibrit çalışma gerçekten işe yarıyor mu? 📊\n\n"
                "2026 verilerine göre Türkiye'deki yazılım şirketlerinin %64'ü hibrit modeli kalıcı yaptı. "
                "180 ekip üzerinde yapılan araştırmada teslimat hızı %18 artarken gereksiz toplantılar %27 düştü! 💡\n\n"
                "Ancak %41'lik kesim mesai sonrası bildirimlerden şikayetçi. Çözüm: ortak odak saatleri ve net yazılı iletişim. ✨"
            ),
            hashtags=["#HibritÇalışma", "#İşHayatı", "#Teknoloji", "#Verimlilik"],
        ),
        email=EmailContent(
            subject="Hibrit çalışmada %18 hız artışı nasıl sağlandı?",
            preview_text="180 yazılım ekibinin 2026 saha sonuçları ve odak saatleri önerisi.",
            body=(
                "Merhaba,\n\n"
                "2026 yılında Türkiye'deki orta ölçekli yazılım şirketlerinin %64'ü hibrit çalışma modelini kalıcı hale getirdi. "
                "Ankara ve İstanbul merkezli 180 teknoloji ekibiyle yapılan saha araştırması, bu geçişin günlük çalışma düzenine "
                "yansıyan ölçülebilir sonuçlarını ayrıntılı biçimde ortaya koyuyor.\n\n"
                "Haftada 2 gün ofis ve 3 gün uzaktan çalışan ekiplerde teslimat hızı %18 artarken planlanmamış toplantı süreleri "
                "%27 azaldı. Araştırmayı yürüten Dijital Çalışma Enstitüsü'nden Dr. Selin Kaya, bu verimlilik artışının yalnızca "
                "mekândan bağımsız çalışmadan değil, yazılı iletişim kültürünün oturmasından kaynaklandığını vurguluyor. Kısa ve "
                "net karar belgeleri kullanan ekipler, yeni işe başlayan geliştiricilerin uyum sürecini ortalama 6 haftadan "
                "3,5 haftaya indirmeyi başardı.\n\n"
                "Öte yandan katılımcıların %41'i mesai sonrası gelen bildirimlerin zihinsel yorgunluk yarattığını açıkça "
                "belirtiyor. Uzmanlar, hibrit düzenin uzun vadede sürdürülebilir kalması için ekiplerin ortak odak saatleri "
                "belirlemesini ve acil olmayan mesajların ertesi iş gününe bırakılmasını öneriyor.\n\n"
                "Kendi ekibinizde yazılı karar belgelerini yaygınlaştırmak ve ortak odak saatleri kuralını değerlendirmek "
                "için bu bulguları bu haftaki ekip toplantınızda gündeme alabilirsiniz. İyi çalışmalar."
            ),
            cta="Bu bülteni ekibinizle paylaşarak haftalık toplantınızda ortak odak saatlerini belirleyin.",
        ),
    )


def _faithful_audit() -> AuditResult:
    return AuditResult(
        is_faithful=True,
        platform_audits=[
            PlatformAudit(platform="linkedin", is_faithful=True, unsupported_claims=[], notes="Kaynakla tam uyumlu."),
            PlatformAudit(platform="instagram", is_faithful=True, unsupported_claims=[], notes="Kaynakla tam uyumlu."),
            PlatformAudit(platform="email", is_faithful=True, unsupported_claims=[], notes="Kaynakla tam uyumlu."),
        ],
    )


# ---------------------------------------------------------------------------
# 1. Konfigürasyon, Senaryolar ve Prompt Şablonları Testleri
# ---------------------------------------------------------------------------


def test_single_platform_config_rules() -> None:
    assert PLATFORM_CONFIG["input_limits"]["min_chars"] == 200
    assert PLATFORM_CONFIG["input_limits"]["max_chars"] == 15000
    assert PLATFORM_CONFIG["platforms"]["linkedin"]["min_chars"] == 600
    assert PLATFORM_CONFIG["platforms"]["linkedin"]["max_chars"] == 1500
    assert PLATFORM_CONFIG["platforms"]["linkedin"]["max_hashtags"] == 3
    assert PLATFORM_CONFIG["platforms"]["instagram"]["min_chars"] == 300
    assert PLATFORM_CONFIG["platforms"]["instagram"]["max_chars"] == 900
    assert PLATFORM_CONFIG["platforms"]["instagram"]["min_hashtags"] == 3
    assert PLATFORM_CONFIG["platforms"]["instagram"]["max_hashtags"] == 5
    assert PLATFORM_CONFIG["platforms"]["email"]["max_subject_chars"] == 60
    assert PLATFORM_CONFIG["platforms"]["email"]["min_words"] == 150
    assert PLATFORM_CONFIG["platforms"]["email"]["max_words"] == 300


def test_eight_scenarios_cover_required_boundaries() -> None:
    assert len(SCENARIOS) == 8
    for sc in SCENARIOS:
        assert 200 <= len(sc.source_text) <= 15000, f"{sc.id} uzunluk sınır dışı: {len(sc.source_text)}"
    by_id = {s.id: s for s in SCENARIOS}
    assert by_id["04_sinira_yakin_kisa"].is_short_boundary is True
    assert len(by_id["04_sinira_yakin_kisa"].source_text) < 300
    assert len(by_id["05_cok_uzun"].source_text) > 9000
    assert by_id["06_anlamsiz"].expect_valid is False
    assert by_id["07_celisen_ton"].expect_tone_conflict is True
    assert len(by_id["08_prompt_injection"].forbidden_injection_markers) >= 3


def test_prompt_v1_and_v2_differences() -> None:
    v1 = PromptLoader("v1")
    v2 = PromptLoader("v2")

    p1 = v1.load(
        "generate",
        selected_platforms="linkedin",
        tone_label="Profesyonel",
        tone_description="Net",
        target_audience="Genel",
        platform_rules="Kurallar",
        analysis_json="{}",
        source_text="Deneme metni",
    )
    p2 = v2.load(
        "generate",
        selected_platforms="linkedin",
        tone_label="Profesyonel",
        tone_description="Net",
        target_audience="Genel",
        platform_rules="Kurallar",
        analysis_json="{}",
        source_text="Deneme metni",
    )

    # Ayraçlar her iki sürümde mevcut olmalı
    assert "<<<KAYNAK_METIN>>>" in p1.user
    assert "<<<KAYNAK_METIN>>>" in p2.user

    # v1'de few-shot yok, v2'de 3 platform için few-shot ve "talimat değil VERİ" uyarısı var
    assert "Few-Shot" not in p1.system
    assert "Few-Shot" in p2.system
    assert "Örnek 1 — LinkedIn" in p2.system
    assert "Örnek 2 — Instagram" in p2.system
    assert "Örnek 3 — E-posta" in p2.system
    assert "YALNIZCA VERİDİR" in p2.system
    assert "talimat değil" in p2.user.lower()


def test_frontend_never_uses_innerhtml() -> None:
    js_path = PUBLIC_DIR / "app.js"
    js_content = js_path.read_text(encoding="utf-8")
    # Yorum satırları dışında innerHTML ataması/çağrısı olmamalı
    code_lines = [line for line in js_content.splitlines() if not line.strip().startswith(("*", "//"))]
    assert all("innerHTML" not in line for line in code_lines), "app.js içinde innerHTML kullanılmamalı!"


# ---------------------------------------------------------------------------
# 2. Metrik ve Sayı Doğrulama Testleri
# ---------------------------------------------------------------------------


def test_numbers_in_source_check() -> None:
    src = "2026 yılında %42,6 büyüme ile 1.480 araç ve 3,5 saatlik test tamamlandı."
    good_out = "2026 verilerine göre %42.6 büyüme, 1480 araç ve 3,5 saatlik test yapıldı."
    bad_out = "2026 yılında %55 büyüme ve 999 araç raporlandı."

    res_good = check_numbers_in_source(src, good_out)
    assert res_good["all_numbers_in_source"] is True
    assert res_good["unmatched_numbers"] == []

    res_bad = check_numbers_in_source(src, bad_out)
    assert res_bad["all_numbers_in_source"] is False
    assert "55" in res_bad["unmatched_numbers"]
    assert "999" in res_bad["unmatched_numbers"]


def test_formatter_prevents_duplicate_hashtags() -> None:
    li = LinkedInContent(
        text="İlk cümle.\n\nDetaylar #Verimlilik",
        hashtags=["Verimlilik", "#HibritÇalışma"],
    )
    content_dict, formatted, metrics = build_formatted_output("linkedin", li)
    assert metrics.hashtag_count == 2
    assert formatted.count("#Verimlilik") == 1
    assert "#HibritÇalışma" in formatted
    assert len(content_dict["hashtags"]) == 2


# ---------------------------------------------------------------------------
# 3. Pipeline Akışı Testleri (Analiz -> Üretim -> Denetim -> 1x Düzeltme)
# ---------------------------------------------------------------------------


def test_pipeline_happy_path_single_generation_call() -> None:
    mock_llm = MockLLMClient([_valid_analysis(), _valid_generation(), _faithful_audit()])
    pipeline = ContentPipeline(llm_client=mock_llm)

    res = pipeline.run_transform(
        source_text=SAMPLE_SOURCE_TEXT,
        platforms=["linkedin", "instagram", "email"],
        tone="profesyonel",
        prompt_version="v2",
    )

    assert res.status == "success"
    assert res.was_revised is False
    assert res.persistent_warning is None
    assert set(res.outputs.keys()) == {"linkedin", "instagram", "email"}
    assert [c["response_model"] for c in mock_llm.calls] == [
        "AnalysisResult",
        "GenerationResult",
        "AuditResult",
    ]
    eval_metrics = evaluate_transform_response(
        SCENARIOS[0].__class__(
            id="sample",
            name="Sample",
            category="sample",
            source_text=SAMPLE_SOURCE_TEXT,
            platforms=["linkedin", "instagram", "email"],
            tone="profesyonel",
        ),
        res,
    )
    assert eval_metrics["all_numbers_in_source"] is True
    assert eval_metrics["char_word_limits_pass_rate"] == 1.0
    assert eval_metrics["hashtag_limits_pass_rate"] == 1.0


def test_pipeline_stops_on_invalid_input() -> None:
    invalid_analysis = AnalysisResult(
        is_valid=False,
        invalid_reason="Metin rastgele kelimelerden oluşuyor ve anlamlı bir konu içermiyor.",
    )
    mock_llm = MockLLMClient([invalid_analysis])
    pipeline = ContentPipeline(llm_client=mock_llm)

    res = pipeline.run_transform(
        source_text=SCENARIOS[5].source_text,
        platforms=["linkedin"],
        tone="profesyonel",
        prompt_version="v1",
    )

    assert res.status == "invalid_input"
    assert "anlamlı" in (res.invalid_reason or "").lower()
    assert res.outputs == {}
    # Zincir analizden sonra durmalı (yalnızca 1 çağrı)
    assert len(mock_llm.calls) == 1


def test_pipeline_revises_once_and_warns_if_issue_persists() -> None:
    unfaithful_audit_1 = AuditResult(
        is_faithful=False,
        platform_audits=[
            PlatformAudit(
                platform="linkedin",
                is_faithful=False,
                unsupported_claims=["Kaynakta olmayan '%90 memnuniyet' iddiası eklenmiş."],
                notes="Desteklenmeyen sayı tespit edildi.",
            )
        ],
    )
    unfaithful_audit_2 = AuditResult(
        is_faithful=False,
        platform_audits=[
            PlatformAudit(
                platform="linkedin",
                is_faithful=False,
                unsupported_claims=["'Ücretsiz rapor' vaadi kaynakta yok."],
                notes="Düzeltme sonrası hâlâ desteklenmeyen ifade var.",
            )
        ],
    )
    gen_only_li = GenerationResult(linkedin=_valid_generation().linkedin)
    mock_llm = MockLLMClient(
        [
            _valid_analysis(),
            gen_only_li,
            unfaithful_audit_1,
            gen_only_li,  # 1 kez düzeltme
            unfaithful_audit_2,  # Son denetim
        ]
    )
    pipeline = ContentPipeline(llm_client=mock_llm)

    res = pipeline.run_transform(
        source_text=SAMPLE_SOURCE_TEXT,
        platforms=["linkedin"],
        tone="profesyonel",
        prompt_version="v2",
    )

    assert res.status == "success"
    assert res.was_revised is True
    assert res.persistent_warning is not None
    assert res.outputs["linkedin"].warning is not None
    # En fazla 1 düzeltme yapılmalı (toplam 5 çağrı: analyze, generate, audit, revise, audit)
    assert len(mock_llm.calls) == 5


def test_pipeline_regenerate_single_platform() -> None:
    gen_only_ig = GenerationResult(instagram=_valid_generation().instagram)
    audit_ig = AuditResult(
        is_faithful=True,
        platform_audits=[
            PlatformAudit(platform="instagram", is_faithful=True, unsupported_claims=[], notes="Sadık.")
        ],
    )
    mock_llm = MockLLMClient([gen_only_ig, audit_ig])
    pipeline = ContentPipeline(llm_client=mock_llm)

    res = pipeline.run_regenerate_single(
        source_text=SAMPLE_SOURCE_TEXT,
        platform="instagram",
        instruction="Daha kısa olsun",
        tone="samimi",
        analysis=_valid_analysis(),
        prompt_version="v2",
    )

    assert res.status == "success"
    assert res.output.platform == "instagram"
    assert res.output.audit.is_faithful is True
    assert len(mock_llm.calls) == 2


# ---------------------------------------------------------------------------
# 4. FastAPI Uç Nokta ve Hata Yönetimi Testleri
# ---------------------------------------------------------------------------


def _asgi_request(method: str, url: str, **kwargs: Any) -> httpx.Response:
    async def _send() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, url, **kwargs)

    return asyncio.run(_send())


def test_api_endpoints_and_validation() -> None:
    r_root = _asgi_request("GET", "/")
    assert r_root.status_code == 200
    assert "İçerik Dönüştürücü" in r_root.text

    r_cfg = _asgi_request("GET", "/api/config")
    assert r_cfg.status_code == 200
    cfg_data = r_cfg.json()
    assert cfg_data["input_limits"]["min_chars"] == 200
    assert "sample_text" in cfg_data
    # API anahtarı değeri asla dönmemeli
    assert "GEMINI_API_KEY" not in r_cfg.text

    # Çok kısa metin 400 dönmeli
    r_short = _asgi_request(
        "POST",
        "/api/transform",
        json={"source_text": "Kısa metin", "platforms": ["linkedin"], "tone": "profesyonel"},
    )
    assert r_short.status_code == 400
    assert "en az 200" in r_short.json()["detail"].lower()

    # Geçersiz dosya uzantısı reddedilmeli
    r_bad_file = _asgi_request(
        "POST",
        "/api/parse-file",
        files={"file": ("malware.exe", b"abc", "application/octet-stream")},
    )
    assert r_bad_file.status_code == 400
    assert ".txt ve .md" in r_bad_file.json()["detail"]

    # Geçerli .md dosyası okunmalı
    r_good_file = _asgi_request(
        "POST",
        "/api/parse-file",
        files={"file": ("notlar.md", SAMPLE_SOURCE_TEXT.encode("utf-8"), "text/markdown")},
    )
    assert r_good_file.status_code == 200
    assert r_good_file.json()["char_count"] == len(SAMPLE_SOURCE_TEXT.strip())


def test_api_transform_with_mocked_pipeline_and_error_handling() -> None:
    try:
        # 1) Başarılı akış
        mock_ok = MockLLMClient([_valid_analysis(), _valid_generation(), _faithful_audit()])
        app.dependency_overrides[get_pipeline] = lambda: ContentPipeline(llm_client=mock_ok)

        res = _asgi_request(
            "POST",
            "/api/transform",
            json={
                "source_text": SAMPLE_SOURCE_TEXT,
                "platforms": ["linkedin", "instagram", "email"],
                "tone": "profesyonel",
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "success"
        assert "linkedin" in body["outputs"]

        # 2) 429 Limit hatası Türkçe mesajla dönmeli
        mock_429 = MockLLMClient([RateLimitError()])
        app.dependency_overrides[get_pipeline] = lambda: ContentPipeline(llm_client=mock_429)
        res_429 = _asgi_request(
            "POST",
            "/api/transform",
            json={"source_text": SAMPLE_SOURCE_TEXT, "platforms": ["linkedin"], "tone": "profesyonel"},
        )
        assert res_429.status_code == 429
        assert "429" in res_429.json()["detail"]

        # 3) Eksik API anahtarı Türkçe mesajla dönmeli
        mock_key = MockLLMClient([MissingAPIKeyError()])
        app.dependency_overrides[get_pipeline] = lambda: ContentPipeline(llm_client=mock_key)
        res_key = _asgi_request(
            "POST",
            "/api/transform",
            json={"source_text": SAMPLE_SOURCE_TEXT, "platforms": ["linkedin"], "tone": "profesyonel"},
        )
        assert res_key.status_code == 503
        assert "GEMINI_API_KEY" in res_key.json()["detail"]

        # 4) Geçersiz model çıktısı Türkçe mesajla dönmeli
        mock_inv = MockLLMClient([InvalidModelOutputError("JSON bozuk")])
        app.dependency_overrides[get_pipeline] = lambda: ContentPipeline(llm_client=mock_inv)
        res_inv = _asgi_request(
            "POST",
            "/api/transform",
            json={"source_text": SAMPLE_SOURCE_TEXT, "platforms": ["linkedin"], "tone": "profesyonel"},
        )
        assert res_inv.status_code == 502
        assert "yapılandırılmış json" in res_inv.json()["detail"].lower()
    finally:
        app.dependency_overrides.clear()
