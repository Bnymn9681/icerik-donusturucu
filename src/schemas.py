"""Structured Output (Gemini JSON şeması) ve API istek/yanıt Pydantic modelleri."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

PlatformId = Literal["linkedin", "instagram", "email"]
ToneId = Literal["profesyonel", "samimi", "egitici"]
FactCategory = Literal["sayi", "tarih", "isim", "iddia"]


# ---------------------------------------------------------------------------
# 1. Analiz Aşaması Şeması (Gemini Structured Output)
# ---------------------------------------------------------------------------


class FactItem(BaseModel):
    category: FactCategory = Field(
        description="Olgunun türü: sayi, tarih, isim veya iddia."
    )
    detail: str = Field(
        description="Kaynak metinde doğrudan yer alan somut olgu."
    )


class AnalysisResult(BaseModel):
    is_valid: bool = Field(
        description="Metin anlamlı ve içerik üretimi için yeterliyse true, anlamsız veya yetersizse false."
    )
    invalid_reason: Optional[str] = Field(
        default=None,
        description="is_valid false ise kullanıcıya gösterilecek kısa Türkçe gerekçe; geçerliyse null.",
    )
    main_message: str = Field(
        default="",
        description="Kaynak metnin tek cümlelik ana mesajı.",
    )
    key_points: list[str] = Field(
        default_factory=list,
        description="Kaynak metinden çıkarılan en önemli noktalar listesi.",
    )
    facts: list[FactItem] = Field(
        default_factory=list,
        description="Kaynakta geçen sayı, tarih, isim ve somut iddialar.",
    )
    source_tone: str = Field(
        default="",
        description="Kaynak metnin kendi doğası ve duygusal tonu (örn. nötr/bilgilendirici, ciddi/üzücü, teknik).",
    )
    tone_conflict_warning: Optional[str] = Field(
        default=None,
        description="İstenen ton kaynak metnin konusuyla ciddi şekilde çelişiyorsa kısa Türkçe uyarı; çelişmiyorsa null.",
    )
    is_short_source: bool = Field(
        default=False,
        description="Kaynak metin bilgi yoğunluğu açısından kısaysa ve alt karakter/kelime sınırlarını uydurmadan tutturmak zorsa true.",
    )


# ---------------------------------------------------------------------------
# 2. Üretim Aşaması Şeması (Gemini Structured Output)
# ---------------------------------------------------------------------------


class LinkedInContent(BaseModel):
    text: str = Field(
        description="LinkedIn gönderisinin tam gövde metni (hashtagler hariç; dikkat çeken ilk cümle, kısa paragraflar ve sonda soru/çağrı)."
    )
    hashtags: list[str] = Field(
        default_factory=list,
        description="En fazla 3 adet, '#' ile başlayan ilgili hashtag.",
    )


class InstagramContent(BaseModel):
    text: str = Field(
        description="Instagram açıklamasının tam metni (hashtagler hariç; samimi dil ve ölçülü emoji)."
    )
    hashtags: list[str] = Field(
        default_factory=list,
        description="3 ile 5 arasında, '#' ile başlayan ilgili hashtag.",
    )


class EmailContent(BaseModel):
    subject: str = Field(
        description="En fazla 60 karakterlik e-posta konu satırı."
    )
    preview_text: str = Field(
        description="Gelen kutusunda konu satırını tamamlayan kısa ön izleme metni."
    )
    body: str = Field(
        description="150-300 kelimelik e-posta gövde metni."
    )
    cta: str = Field(
        description="E-postanın tek bir net eylem çağrısı (CTA)."
    )


class GenerationResult(BaseModel):
    """Seçilen tüm platformların içeriğini tek çağrıda taşıyan şema (v1 ve v2'de aynı)."""

    linkedin: Optional[LinkedInContent] = Field(
        default=None,
        description="LinkedIn seçildiyse doldurulur, seçilmediyse null.",
    )
    instagram: Optional[InstagramContent] = Field(
        default=None,
        description="Instagram seçildiyse doldurulur, seçilmediyse null.",
    )
    email: Optional[EmailContent] = Field(
        default=None,
        description="E-posta seçildiyse doldurulur, seçilmediyse null.",
    )


# ---------------------------------------------------------------------------
# 3. Sadakat Denetimi Şeması (Gemini Structured Output)
# ---------------------------------------------------------------------------


class PlatformAudit(BaseModel):
    platform: PlatformId = Field(description="Denetlenen platform kimliği.")
    is_faithful: bool = Field(
        description="Bu platformun içeriği kaynak metne tamamen sadıksa true, desteklenmeyen bilgi varsa false."
    )
    unsupported_claims: list[str] = Field(
        default_factory=list,
        description="Kaynakta bulunmayan veya çarpıtılan her iddianın açık Türkçe listesi.",
    )
    notes: str = Field(
        default="",
        description="Kısa Türkçe denetim değerlendirmesi.",
    )


class AuditResult(BaseModel):
    is_faithful: bool = Field(
        description="Denetlenen tüm platformlar kaynağa tamamen sadıksa true, herhangi birinde sorun varsa false."
    )
    platform_audits: list[PlatformAudit] = Field(
        default_factory=list,
        description="Her seçili platform için ayrı sadakat denetimi sonucu.",
    )


# ---------------------------------------------------------------------------
# 4. API İstek / Yanıt Modelleri (FastAPI)
# ---------------------------------------------------------------------------


class TransformRequest(BaseModel):
    source_text: str = Field(..., description="Dönüştürülecek kaynak metin (200-15.000 karakter).")
    platforms: list[PlatformId] = Field(..., min_length=1, description="Hedef platformlar.")
    tone: ToneId = Field(default="profesyonel", description="İstenen anlatım tonu.")
    target_audience: Optional[str] = Field(
        default=None,
        max_length=200,
        description="İsteğe bağlı hedef kitle tanımı.",
    )
    prompt_version: Optional[Literal["v1", "v2"]] = Field(
        default=None,
        description="Kullanılacak prompt sürümü (boşsa sunucu varsayılanı).",
    )

    @field_validator("platforms")
    @classmethod
    def deduplicate_platforms(cls, value: list[PlatformId]) -> list[PlatformId]:
        seen: list[PlatformId] = []
        for item in value:
            if item not in seen:
                seen.append(item)
        return seen


class RegenerateRequest(BaseModel):
    source_text: str = Field(..., description="Özgün kaynak metin.")
    platform: PlatformId = Field(..., description="Yeniden üretilecek tek platform.")
    instruction: str = Field(..., min_length=2, max_length=500, description="Kullanıcının kısa düzeltme talimatı.")
    tone: ToneId = Field(default="profesyonel")
    target_audience: Optional[str] = Field(default=None, max_length=200)
    current_content: Optional[dict] = Field(
        default=None,
        description="Mevcut platform çıktısı (referans için).",
    )
    analysis: Optional[AnalysisResult] = Field(
        default=None,
        description="Önceki analiz sonucu (varsa yeniden analiz çağrısı yapılmaz).",
    )
    prompt_version: Optional[Literal["v1", "v2"]] = Field(default=None)


class PlatformOutputMetrics(BaseModel):
    char_count: int
    word_count: int
    hashtag_count: int = 0
    subject_char_count: Optional[int] = None


class PlatformOutputPayload(BaseModel):
    platform: PlatformId
    label: str
    content: dict
    formatted_text: str
    metrics: PlatformOutputMetrics
    audit: PlatformAudit
    was_revised: bool = False
    warning: Optional[str] = None


class TransformResponse(BaseModel):
    status: Literal["success", "invalid_input"]
    prompt_version: str
    model: str
    thinking_level: str
    invalid_reason: Optional[str] = None
    analysis: AnalysisResult
    outputs: dict[str, PlatformOutputPayload] = Field(default_factory=dict)
    was_revised: bool = False
    persistent_warning: Optional[str] = None


class RegenerateResponse(BaseModel):
    status: Literal["success"]
    prompt_version: str
    model: str
    thinking_level: str
    output: PlatformOutputPayload
    was_revised: bool = False
    persistent_warning: Optional[str] = None
