"""İçerik Dönüştürücü 7 platformluk birim ve entegrasyon testleri (API anahtarı gerektirmez)."""

from __future__ import annotations

import asyncio
from collections import Counter
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel

from src.app import SAMPLE_SOURCE_TEXT, app, get_pipeline
from src.config import ALL_PLATFORM_IDS, PLATFORM_CONFIG, PUBLIC_DIR, format_platform_rules_for_prompt
from src.formatter import build_formatted_output, count_emojis
from src.gemini_client import InvalidModelOutputError, LLMServiceError, MissingAPIKeyError, RateLimitError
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
    MessagingContent,
    PlatformAudit,
    PlatformId,
    ShortVideoContent,
    StructuredGenerationResult,
    TextPostsGenerationResult,
    VideoScene,
    XThreadContent,
    YouTubeContent,
)
from tests.metrics import (
    check_numbers_in_source,
    check_youtube_fabricated_artifacts,
    evaluate_transform_response,
)
from tests.scenarios import ALL_SEVEN_PLATFORMS, SCENARIOS, EvalScenario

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


def _valid_group1() -> TextPostsGenerationResult:
    return TextPostsGenerationResult(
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
        x_thread=XThreadContent(
            posts=[
                "Türkiye'deki orta ölçekli yazılım şirketlerinin %64'ü 2026'da hibrit çalışmayı kalıcı hale getirdi. Peki veriler ne söylüyor?",
                "Ankara ve İstanbul'daki 180 teknoloji ekibinde haftada 2 gün ofis + 3 gün uzaktan modelle teslimat hızı %18 arttı, plansız toplantılar %27 azaldı.",
                "Dr. Selin Kaya'ya göre kısa karar belgeleri kullanan ekipler yeni geliştiricilerin uyum süresini 6 haftadan 3,5 haftaya indirdi.",
                "Ancak %41 mesai sonrası bildirimlerden yorgun. Sizin ekibinizde ortak odak saatleri uygulanıyor mu? #HibritÇalışma #Yazılım",
            ]
        ),
        messaging=MessagingContent(
            text=(
                "📊 2026 saha araştırması: Türkiye'deki yazılım şirketlerinin %64'ü hibrit çalışmayı kalıcı yaptı.\n\n"
                "180 ekipte teslimat hızı %18 arttı, plansız toplantılar %27 azaldı.\n"
                "Yeni geliştirici uyum süresi 6 haftadan 3,5 haftaya indi. 💡\n\n"
                "Mesai sonrası yorgunluğu önlemek için ekibinizle ortak odak saatleri belirleyin."
            )
        ),
    )


def _valid_group2() -> StructuredGenerationResult:
    return StructuredGenerationResult(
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
        short_video=ShortVideoContent(
            estimated_duration_seconds=38,
            hook="Hibrit çalışan yazılım ekipleri gerçekten daha hızlı mı teslimat yapıyor?",
            scenes=[
                VideoScene(
                    scene_number=1,
                    spoken_text="2026 verilerine göre Türkiye'deki orta ölçekli yazılım şirketlerinin %64'ü hibrit çalışmayı kalıcı hale getirdi.",
                    on_screen_text="%64 Kalıcı Hibrit · 2026",
                    visual_suggestion="Ofis ve ev çalışma masalarını yan yana gösteren tempolu bölünmüş ekran.",
                ),
                VideoScene(
                    scene_number=2,
                    spoken_text="Ankara ve İstanbul'da 180 teknoloji ekibinde teslimat hızı %18 artarken planlanmamış toplantı süreleri %27 azaldı.",
                    on_screen_text="+%18 Hız · -%27 Plansız Toplantı",
                    visual_suggestion="Ekranda büyüyen yeşil ve mavi oran grafikleriyle dinamik yakın çekim.",
                ),
                VideoScene(
                    scene_number=3,
                    spoken_text="Dr. Selin Kaya'ya göre kısa karar belgeleri yeni geliştirici uyumunu 6 haftadan 3,5 haftaya düşürdü.",
                    on_screen_text="6 hafta → 3,5 hafta uyum",
                    visual_suggestion="Sade bir karar belgesi şablonunun üzerinden geçen ekran görüntüsü.",
                ),
                VideoScene(
                    scene_number=4,
                    spoken_text="Ancak %41 mesai sonrası bildirimlerden yorulduğunu söylüyor; çözüm ortak odak saatleri belirlemek.",
                    on_screen_text="%41 Bildirim Yorgunluğu",
                    visual_suggestion="Telefonu sessize alan çalışan planı ve ekranda 'Ortak Odak Saatleri' yazısı.",
                ),
            ],
            cta="Sizin ekibinizde hibrit model nasıl işliyor? Yorumlarda paylaşın.",
        ),
        youtube=YouTubeContent(
            title="Türkiye'de Hibrit Çalışan 180 Yazılım Ekibinin 2026 Verileri",
            description=(
                "Bu videoda 2026 yılında Türkiye'deki orta ölçekli yazılım şirketlerinin hibrit çalışma verilerini inceliyoruz. "
                "Ankara ve İstanbul merkezli 180 teknoloji ekibiyle yapılan saha araştırmasının teslimat hızı ve toplantı süreleri "
                "üzerindeki etkisini ele alıyoruz.\n\n"
                "Araştırma sonuçlarına göre şirketlerin %64'ü hibrit modeli kalıcı hale getirdi. Haftada 2 gün ofis ve 3 gün "
                "uzaktan çalışan ekiplerde teslimat hızı %18 artarken planlanmamış toplantılar %27 azaldı. Dijital Çalışma "
                "Enstitüsü'nden Dr. Selin Kaya, yazılı iletişim ve kısa karar belgeleri sayesinde yeni geliştiricilerin uyum "
                "süresinin 6 haftadan 3,5 haftaya indiğini belirtiyor.\n\n"
                "Buna karşın katılımcıların %41'i mesai sonrası bildirimlerin yorgunluk yarattığını ifade ediyor. "
                "Ekibinizde ortak odak saatleri uyguluyor musunuz? Görüşlerinizi yorumlarda paylaşabilirsiniz."
            ),
            tags=[
                "hibrit çalışma",
                "yazılım ekipleri",
                "uzaktan çalışma",
                "yazılı iletişim",
                "odak saatleri",
                "Türkiye yazılım sektörü",
            ],
        ),
    )


def _faithful_audit(platforms: list[PlatformId]) -> AuditResult:
    return AuditResult(
        is_faithful=True,
        platform_audits=[
            PlatformAudit(platform=p, is_faithful=True, unsupported_claims=[], notes="Kaynakla tam uyumlu.")
            for p in platforms
        ],
    )


# ---------------------------------------------------------------------------
# 1. Konfigürasyon, 7 Platform, Senaryolar ve Dinamik Prompt Testleri
# ---------------------------------------------------------------------------


def test_single_platform_config_has_seven_platforms_and_two_groups() -> None:
    assert len(ALL_PLATFORM_IDS) == 7
    assert PLATFORM_CONFIG["default_selected_platforms"] == ["linkedin", "instagram", "email"]
    assert set(PLATFORM_CONFIG["generation_groups"]["short_text"]["platforms"]) == {
        "linkedin",
        "instagram",
        "x_thread",
        "messaging",
    }
    assert set(PLATFORM_CONFIG["generation_groups"]["long_structured"]["platforms"]) == {
        "email",
        "short_video",
        "youtube",
    }
    assert PLATFORM_CONFIG["platforms"]["x_thread"]["max_post_chars"] == 270
    assert PLATFORM_CONFIG["platforms"]["x_thread"]["max_hashtags"] == 2
    assert PLATFORM_CONFIG["platforms"]["short_video"]["min_spoken_words"] == 70
    assert PLATFORM_CONFIG["platforms"]["short_video"]["max_spoken_words"] == 110
    assert PLATFORM_CONFIG["platforms"]["youtube"]["max_title_chars"] == 70
    assert PLATFORM_CONFIG["platforms"]["youtube"]["min_tags"] == 5
    assert PLATFORM_CONFIG["platforms"]["youtube"]["max_tags"] == 10
    assert PLATFORM_CONFIG["platforms"]["messaging"]["max_emojis"] == 3
    assert PLATFORM_CONFIG["platforms"]["messaging"]["max_hashtags"] == 0


def test_eight_scenarios_platform_distribution_rules() -> None:
    assert len(SCENARIOS) == 8
    all_seven_count = 0
    platform_usage: Counter[str] = Counter()

    for sc in SCENARIOS:
        assert 200 <= len(sc.source_text) <= 15000
        if len(sc.platforms) == 7:
            all_seven_count += 1
        else:
            assert 2 <= len(sc.platforms) <= 4, f"{sc.id} 2-4 platform aralığında değil: {len(sc.platforms)}"
        for p in sc.platforms:
            platform_usage[p] += 1

    assert all_seven_count >= 2, "En az iki senaryo 7 platformun tamamını kullanmalıdır."
    for p in ALL_PLATFORM_IDS:
        assert platform_usage[p] >= 2, f"{p} en az iki senaryoda test edilmelidir."


def test_dynamic_rules_and_few_shot_injection_only_for_selected_platforms() -> None:
    selected = ["x_thread", "messaging"]
    rules_text = format_platform_rules_for_prompt(selected)
    assert "X (Twitter) Zinciri" in rules_text
    assert "WhatsApp / Telegram Duyurusu" in rules_text
    assert "YouTube" not in rules_text
    assert "Kısa Video Senaryosu" not in rules_text

    v1_loader = PromptLoader("v1")
    v2_loader = PromptLoader("v2")

    assert v1_loader.load_few_shot_examples(selected) == ""

    v2_examples = v2_loader.load_few_shot_examples(selected)
    assert "Örnek — X (Twitter) Zinciri" in v2_examples
    assert "Örnek — WhatsApp / Telegram Duyurusu" in v2_examples
    assert "Örnek — YouTube" not in v2_examples
    assert "Örnek — Kısa Video Senaryosu" not in v2_examples
    assert "Örnek — LinkedIn" not in v2_examples

    # Tüm 7 platformun ayrı özgün v2 örneği olmalı
    all_examples = v2_loader.load_few_shot_examples(list(ALL_PLATFORM_IDS))
    for marker in (
        "Örnek — LinkedIn",
        "Örnek — Instagram",
        "Örnek — X (Twitter) Zinciri",
        "Örnek — WhatsApp / Telegram Duyurusu",
        "Örnek — E-posta Bülteni",
        "Örnek — Kısa Video Senaryosu",
        "Örnek — YouTube",
    ):
        assert marker in all_examples


def test_frontend_never_uses_innerhtml() -> None:
    js_content = (PUBLIC_DIR / "app.js").read_text(encoding="utf-8")
    code_lines = [line for line in js_content.splitlines() if not line.strip().startswith(("*", "//"))]
    assert all("innerHTML" not in line for line in code_lines), "app.js içinde innerHTML kullanılmamalı!"


# ---------------------------------------------------------------------------
# 2. Yeni Platform Metrikleri ve Doğrulama Testleri
# ---------------------------------------------------------------------------


def test_emoji_counter_and_youtube_fabricated_artifacts_check() -> None:
    assert count_emojis("Merhaba 🌱 bugün 📊 güzel ✨") == 3
    assert count_emojis("Sade metin") == 0

    src = "2026 raporunda 180 ekip incelendi."
    bad_desc = "00:00 Giriş\n01:30 Detaylar\nDaha fazlası: https://ornek.com"
    good_desc = "2026 raporunda 180 ekip incelendi ve veriler paylaşıldı."

    bad_check = check_youtube_fabricated_artifacts(src, bad_desc)
    assert bad_check["clean"] is False
    assert "00:00" in bad_check["fabricated_timestamps"]
    assert "https://ornek.com" in bad_check["fabricated_urls"]

    good_check = check_youtube_fabricated_artifacts(src, good_desc)
    assert good_check["clean"] is True


def test_numbers_in_source_and_formatter_for_new_platforms() -> None:
    src = "2026 yılında %42,6 büyüme ile 1.480 araç ve 3,5 saatlik test tamamlandı."
    assert check_numbers_in_source(src, "2026 yılında %42.6 büyüme, 1480 araç")["all_numbers_in_source"] is True
    assert check_numbers_in_source(src, "2026 yılında %99 büyüme")["all_numbers_in_source"] is False

    x_dict, x_fmt, x_metrics = build_formatted_output("x_thread", _valid_group1().x_thread)  # type: ignore[arg-type]
    assert x_metrics.post_count == 4
    assert x_metrics.hashtag_count == 2
    assert (x_metrics.max_post_char_count or 0) <= 270
    assert "1/4" in x_fmt
    assert len(x_dict["posts"]) == 4

    yt_dict, _, yt_metrics = build_formatted_output("youtube", _valid_group2().youtube)  # type: ignore[arg-type]
    assert (yt_metrics.title_char_count or 0) <= 70
    assert 5 <= (yt_metrics.tag_count or 0) <= 10
    assert len(yt_dict["tags"]) == 6


# ---------------------------------------------------------------------------
# 3. İki Gruplu Pipeline, Kısmi Hata, Tek Denetim ve Hedefli Düzeltme Testleri
# ---------------------------------------------------------------------------


def test_pipeline_all_seven_platforms_uses_two_group_calls_and_one_audit() -> None:
    mock_llm = MockLLMClient(
        [
            _valid_analysis(),
            _valid_group1(),
            _valid_group2(),
            _faithful_audit(ALL_SEVEN_PLATFORMS),
        ]
    )
    pipeline = ContentPipeline(llm_client=mock_llm)

    res = pipeline.run_transform(
        source_text=SAMPLE_SOURCE_TEXT,
        platforms=list(ALL_SEVEN_PLATFORMS),
        tone="profesyonel",
        prompt_version="v2",
    )

    assert res.status == "success"
    assert res.group_errors == []
    assert list(res.outputs.keys()) == ALL_SEVEN_PLATFORMS
    assert [c["response_model"] for c in mock_llm.calls] == [
        "AnalysisResult",
        "TextPostsGenerationResult",
        "StructuredGenerationResult",
        "AuditResult",
    ]

    # Grup 1 promptunda yalnızca Grup 1 örnekleri, Grup 2 promptunda yalnızca Grup 2 örnekleri olmalı
    g1_sys = mock_llm.calls[1]["system_instruction"]
    g2_sys = mock_llm.calls[2]["system_instruction"]
    assert "Örnek — X (Twitter) Zinciri" in g1_sys
    assert "Örnek — YouTube" not in g1_sys
    assert "Örnek — YouTube" in g2_sys
    assert "Örnek — X (Twitter) Zinciri" not in g2_sys

    eval_metrics = evaluate_transform_response(
        EvalScenario(
            id="all7",
            name="All 7",
            category="sample",
            source_text=SAMPLE_SOURCE_TEXT,
            platforms=list(ALL_SEVEN_PLATFORMS),
            tone="profesyonel",
        ),
        res,
    )
    assert eval_metrics["all_numbers_in_source"] is True
    assert eval_metrics["char_word_limits_pass_rate"] == 1.0
    assert eval_metrics["hashtag_limits_pass_rate"] == 1.0


def test_pipeline_skips_unselected_group() -> None:
    only_group2_platforms: list[PlatformId] = ["short_video", "youtube"]
    g2_partial = StructuredGenerationResult(
        short_video=_valid_group2().short_video,
        youtube=_valid_group2().youtube,
    )
    mock_llm = MockLLMClient(
        [
            _valid_analysis(),
            g2_partial,
            _faithful_audit(only_group2_platforms),
        ]
    )
    pipeline = ContentPipeline(llm_client=mock_llm)

    res = pipeline.run_transform(
        source_text=SAMPLE_SOURCE_TEXT,
        platforms=only_group2_platforms,
        tone="egitici",
        prompt_version="v2",
    )

    assert res.status == "success"
    assert list(res.outputs.keys()) == ["short_video", "youtube"]
    # TextPostsGenerationResult hiç çağrılmamalı!
    assert [c["response_model"] for c in mock_llm.calls] == [
        "AnalysisResult",
        "StructuredGenerationResult",
        "AuditResult",
    ]


def test_pipeline_partial_group_failure_returns_other_group_results() -> None:
    g1_partial = TextPostsGenerationResult(
        linkedin=_valid_group1().linkedin,
        x_thread=_valid_group1().x_thread,
    )
    mock_llm = MockLLMClient(
        [
            _valid_analysis(),
            g1_partial,
            LLMServiceError("Grup 2 geçici API hatası", status_code=502, error_code="api_error"),
            _faithful_audit(["linkedin", "x_thread"]),
        ]
    )
    pipeline = ContentPipeline(llm_client=mock_llm)

    res = pipeline.run_transform(
        source_text=SAMPLE_SOURCE_TEXT,
        platforms=["linkedin", "x_thread", "youtube", "short_video"],
        tone="profesyonel",
        prompt_version="v2",
    )

    assert res.status == "partial_success"
    assert list(res.outputs.keys()) == ["linkedin", "x_thread"]
    assert len(res.group_errors) == 1
    assert res.group_errors[0].group_id == "long_structured"
    assert set(res.group_errors[0].platforms) == {"youtube", "short_video"}


def test_pipeline_revises_only_problematic_platforms_once() -> None:
    selected: list[PlatformId] = ["linkedin", "x_thread", "youtube"]
    g1 = TextPostsGenerationResult(linkedin=_valid_group1().linkedin, x_thread=_valid_group1().x_thread)
    g2 = StructuredGenerationResult(youtube=_valid_group2().youtube)

    audit_1 = AuditResult(
        is_faithful=False,
        platform_audits=[
            PlatformAudit(platform="linkedin", is_faithful=True, unsupported_claims=[], notes="Sadık."),
            PlatformAudit(platform="x_thread", is_faithful=True, unsupported_claims=[], notes="Sadık."),
            PlatformAudit(
                platform="youtube",
                is_faithful=False,
                unsupported_claims=["Kaynakta olmayan 00:00 zaman damgası eklenmiş."],
                notes="YouTube açıklamasında uydurma zaman damgası var.",
            ),
        ],
    )
    revised_only_youtube = GenerationResult(youtube=_valid_group2().youtube)
    audit_2 = AuditResult(
        is_faithful=True,
        platform_audits=[
            PlatformAudit(platform="youtube", is_faithful=True, unsupported_claims=[], notes="Düzeltildi."),
        ],
    )

    mock_llm = MockLLMClient([_valid_analysis(), g1, g2, audit_1, revised_only_youtube, audit_2])
    pipeline = ContentPipeline(llm_client=mock_llm)

    res = pipeline.run_transform(
        source_text=SAMPLE_SOURCE_TEXT,
        platforms=selected,
        tone="profesyonel",
        prompt_version="v2",
    )

    assert res.status == "success"
    assert res.was_revised is True
    assert res.revised_platforms == ["youtube"]
    assert res.outputs["youtube"].was_revised is True
    assert res.outputs["linkedin"].was_revised is False
    assert res.outputs["x_thread"].was_revised is False
    # Revise çağrısı yalnızca youtube için yapılmış olmalı
    revise_prompt = mock_llm.calls[4]["user_prompt"]
    assert "Seçilen Platformlar: youtube" in revise_prompt


def test_pipeline_stops_on_invalid_input() -> None:
    invalid_analysis = AnalysisResult(
        is_valid=False,
        invalid_reason="Metin rastgele kelimelerden oluşuyor ve anlamlı bir konu içermiyor.",
    )
    mock_llm = MockLLMClient([invalid_analysis])
    pipeline = ContentPipeline(llm_client=mock_llm)

    res = pipeline.run_transform(
        source_text=SCENARIOS[5].source_text,
        platforms=["linkedin", "messaging", "email"],
        tone="profesyonel",
        prompt_version="v1",
    )

    assert res.status == "invalid_input"
    assert res.outputs == {}
    assert len(mock_llm.calls) == 1


def test_pipeline_regenerate_single_new_platform() -> None:
    gen_only_video = GenerationResult(short_video=_valid_group2().short_video)
    mock_llm = MockLLMClient([gen_only_video, _faithful_audit(["short_video"])])
    pipeline = ContentPipeline(llm_client=mock_llm)

    res = pipeline.run_regenerate_single(
        source_text=SAMPLE_SOURCE_TEXT,
        platform="short_video",
        instruction="Daha enerjik bir açılış ekle",
        tone="samimi",
        analysis=_valid_analysis(),
        prompt_version="v2",
    )

    assert res.status == "success"
    assert res.output.platform == "short_video"
    assert res.output.metrics.scene_count == 4
    assert "Örnek — Kısa Video Senaryosu" in mock_llm.calls[0]["system_instruction"]
    assert "Örnek — YouTube" not in mock_llm.calls[0]["system_instruction"]


# ---------------------------------------------------------------------------
# 4. FastAPI Uç Nokta ve Hata Yönetimi Testleri
# ---------------------------------------------------------------------------


def _asgi_request(method: str, url: str, **kwargs: Any) -> httpx.Response:
    async def _send() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, url, **kwargs)

    return asyncio.run(_send())


def test_api_endpoints_and_seven_platform_config() -> None:
    r_root = _asgi_request("GET", "/")
    assert r_root.status_code == 200
    assert "Tümünü seç" in r_root.text
    assert "X (Twitter) Zinciri" in r_root.text
    assert "Kısa Video Senaryosu" in r_root.text
    assert "WhatsApp / Telegram" in r_root.text

    r_cfg = _asgi_request("GET", "/api/config")
    assert r_cfg.status_code == 200
    cfg_data = r_cfg.json()
    assert len(cfg_data["platforms"]) == 7
    assert cfg_data["default_selected_platforms"] == ["linkedin", "instagram", "email"]
    assert "GEMINI_API_KEY" not in r_cfg.text

    r_short = _asgi_request(
        "POST",
        "/api/transform",
        json={"source_text": "Kısa metin", "platforms": ["x_thread"], "tone": "profesyonel"},
    )
    assert r_short.status_code == 400


def test_api_transform_seven_platforms_and_error_handling() -> None:
    try:
        mock_ok = MockLLMClient(
            [
                _valid_analysis(),
                _valid_group1(),
                _valid_group2(),
                _faithful_audit(ALL_SEVEN_PLATFORMS),
            ]
        )
        app.dependency_overrides[get_pipeline] = lambda: ContentPipeline(llm_client=mock_ok)

        res = _asgi_request(
            "POST",
            "/api/transform",
            json={
                "source_text": SAMPLE_SOURCE_TEXT,
                "platforms": ALL_SEVEN_PLATFORMS,
                "tone": "profesyonel",
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "success"
        assert len(body["outputs"]) == 7

        def _override_with(err: Exception):
            def _factory() -> ContentPipeline:
                return ContentPipeline(llm_client=MockLLMClient([err]))
            return _factory

        # 429, 503, 502 hata eşlemeleri
        for err_obj, expected_code in (
            (RateLimitError(), 429),
            (MissingAPIKeyError(), 503),
            (InvalidModelOutputError("JSON bozuk"), 502),
        ):
            app.dependency_overrides[get_pipeline] = _override_with(err_obj)
            r_err = _asgi_request(
                "POST",
                "/api/transform",
                json={"source_text": SAMPLE_SOURCE_TEXT, "platforms": ["youtube"], "tone": "profesyonel"},
            )
            assert r_err.status_code == expected_code
    finally:
        app.dependency_overrides.clear()
