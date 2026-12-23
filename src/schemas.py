"""Structured Output (Gemini JSON şeması) ve 7 platformluk API istek/yanıt Pydantic modelleri."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

PlatformId = Literal[
    "linkedin",
    "instagram",
    "x_thread",
    "messaging",
    "email",
    "short_video",
    "youtube",
]
GroupId = Literal["short_text", "long_structured"]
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
        description="Kaynak metin bilgi yoğunluğu açısından kısaysa ve alt karakter/kelime/gönderi/sahne sınırlarını uydurmadan tutturmak zorsa true.",
    )


# ---------------------------------------------------------------------------
# 2. Üretim Aşaması Şemaları (7 Platform + 2 Grup Şeması)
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


class XThreadContent(BaseModel):
    posts: list[str] = Field(
        default_factory=list,
        description="3 ile 6 arasında (kaynak kısaysa daha az olabilir), her biri en fazla 270 karakterlik X gönderisi. İlk gönderi dikkat çekici, son gönderi soru/çağrı içermeli; zincirin tamamında en fazla 2 hashtag kullanılabilir.",
    )


class MessagingContent(BaseModel):
    text: str = Field(
        description="WhatsApp/Telegram duyuru metni: 200-500 karakter, en önemli bilgi en başta, kısa satırlar, en fazla 3 emoji, kesinlikle hashtag yok, sonda tek bir net çağrı."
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


class VideoScene(BaseModel):
    scene_number: int = Field(description="1'den başlayan sahne numarası.")
    spoken_text: str = Field(description="Bu sahnede seslendirilecek konuşma metni.")
    on_screen_text: str = Field(description="Bu sahnede ekranda görünecek kısa yazı.")
    visual_suggestion: str = Field(description="Bu sahne için çekim veya görsel önerisi.")


class ShortVideoContent(BaseModel):
    estimated_duration_seconds: int = Field(
        description="Planlanan video süresi (30 ile 45 saniye arası; kaynak çok kısaysa daha kısa olabilir)."
    )
    hook: str = Field(
        description="İlk 3 saniyede izleyiciyi durduran dikkat çekici giriş konuşması."
    )
    scenes: list[VideoScene] = Field(
        default_factory=list,
        description="3 ile 5 arasında (kaynak kısaysa daha az olabilir) yapılandırılmış video sahnesi.",
    )
    cta: str = Field(
        description="Videonun sonunda yer alan tek bir net kapanış çağrısı."
    )


class YouTubeContent(BaseModel):
    title: str = Field(
        description="En fazla 70 karakterlik YouTube video başlığı."
    )
    description: str = Field(
        description="500-1.200 karakterlik YouTube açıklaması; ilk iki cümle videonun konusunu net anlatır; kaynakta olmayan zaman damgası veya bağlantı içermez."
    )
    tags: list[str] = Field(
        default_factory=list,
        description="5 ile 10 arasında, '#' işareti olmadan ilgili YouTube arama etiketi.",
    )


class TextPostsGenerationResult(BaseModel):
    """Grup 1 (Metin Gönderileri) tek çağrı şeması — v1 ve v2'de aynı."""

    linkedin: Optional[LinkedInContent] = Field(
        default=None,
        description="LinkedIn seçildiyse doldurulur, seçilmediyse null.",
    )
    instagram: Optional[InstagramContent] = Field(
        default=None,
        description="Instagram seçildiyse doldurulur, seçilmediyse null.",
    )
    x_thread: Optional[XThreadContent] = Field(
        default=None,
        description="X (Twitter) zinciri seçildiyse doldurulur, seçilmediyse null.",
    )
    messaging: Optional[MessagingContent] = Field(
        default=None,
        description="WhatsApp/Telegram duyurusu seçildiyse doldurulur, seçilmediyse null.",
    )


class StructuredGenerationResult(BaseModel):
    """Grup 2 (Uzun/Yapılandırılmış İçerikler) tek çağrı şeması — v1 ve v2'de aynı."""

    email: Optional[EmailContent] = Field(
        default=None,
        description="E-posta seçildiyse doldurulur, seçilmediyse null.",
    )
    short_video: Optional[ShortVideoContent] = Field(
        default=None,
        description="Kısa video senaryosu seçildiyse doldurulur, seçilmediyse null.",
    )
    youtube: Optional[YouTubeContent] = Field(
        default=None,
        description="YouTube seçildiyse doldurulur, seçilmediyse null.",
    )


class GenerationResult(BaseModel):
    """Tüm 7 platformu birleştiren şema (düzeltme, tekil yeniden üretim ve birleştirilmiş durum için)."""

    linkedin: Optional[LinkedInContent] = Field(default=None)
    instagram: Optional[InstagramContent] = Field(default=None)
    x_thread: Optional[XThreadContent] = Field(default=None)
    messaging: Optional[MessagingContent] = Field(default=None)
    email: Optional[EmailContent] = Field(default=None)
    short_video: Optional[ShortVideoContent] = Field(default=None)
    youtube: Optional[YouTubeContent] = Field(default=None)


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
        description="Her denetlenen platform için ayrı sadakat denetimi sonucu.",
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


class GroupError(BaseModel):
    group_id: GroupId
    group_label: str
    platforms: list[PlatformId]
    error_code: str
    message: str


class PlatformOutputMetrics(BaseModel):
    char_count: int
    word_count: int
    hashtag_count: int = 0
    emoji_count: Optional[int] = None
    subject_char_count: Optional[int] = None
    post_count: Optional[int] = None
    max_post_char_count: Optional[int] = None
    post_char_counts: Optional[list[int]] = None
    duration_seconds: Optional[int] = None
    spoken_word_count: Optional[int] = None
    scene_count: Optional[int] = None
    title_char_count: Optional[int] = None
    description_char_count: Optional[int] = None
    tag_count: Optional[int] = None


class PlatformOutputPayload(BaseModel):
    platform: PlatformId
    label: str
    group: GroupId
    content: dict
    formatted_text: str
    metrics: PlatformOutputMetrics
    audit: PlatformAudit
    was_revised: bool = False
    warning: Optional[str] = None


class TransformResponse(BaseModel):
    status: Literal["success", "partial_success", "invalid_input"]
    prompt_version: str
    model: str
    thinking_level: str
    invalid_reason: Optional[str] = None
    analysis: AnalysisResult
    outputs: dict[str, PlatformOutputPayload] = Field(default_factory=dict)
    group_errors: list[GroupError] = Field(default_factory=list)
    was_revised: bool = False
    revised_platforms: list[PlatformId] = Field(default_factory=list)
    persistent_warning: Optional[str] = None


class RegenerateResponse(BaseModel):
    status: Literal["success"]
    prompt_version: str
    model: str
    thinking_level: str
    output: PlatformOutputPayload
    was_revised: bool = False
    persistent_warning: Optional[str] = None
