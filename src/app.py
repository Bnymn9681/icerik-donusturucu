"""İçerik Dönüştürücü FastAPI web uygulaması ve 7 platformluk API uç noktaları."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from src.config import (
    ALL_PLATFORM_IDS,
    PLATFORM_CONFIG,
    PUBLIC_DIR,
    get_default_prompt_version,
    get_gemini_api_key,
    get_gemini_model,
    get_thinking_level,
)
from src.gemini_client import GeminiStructuredClient, LLMServiceError
from src.pipeline import ContentPipeline
from src.schemas import (
    PlatformId,
    RegenerateRequest,
    RegenerateResponse,
    ToneId,
    TransformRequest,
    TransformResponse,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

SAMPLE_SOURCE_TEXT = (
    "2026 yılında Türkiye'deki orta ölçekli yazılım şirketlerinin %64'ü hibrit çalışma modelini "
    "kalıcı hale getirdi. Ankara ve İstanbul merkezli 180 teknoloji ekibiyle yapılan saha araştırmasına "
    "göre, haftada 2 gün ofisten ve 3 gün uzaktan çalışan ekiplerde teslimat hızı %18 artarken, "
    "planlanmamış toplantı süreleri %27 azaldı.\n\n"
    "Araştırmayı yürüten Dijital Çalışma Enstitüsü'nden Dr. Selin Kaya, verimlilik artışının yalnızca "
    "mekândan bağımsız çalışmadan değil, yazılı iletişim kültürünün oturmasından kaynaklandığını "
    "vurguluyor. Kısa ve net karar belgeleri kullanan ekipler, yeni işe başlayan geliştiricilerin "
    "uyum sürecini ortalama 6 haftadan 3,5 haftaya indirmeyi başardı.\n\n"
    "Buna karşın katılımcıların %41'i mesai sonrası bildirimlerin zihinsel yorgunluk yarattığını "
    "belirtiyor. Uzmanlar, hibrit düzenin sürdürülebilir olması için ekiplerin ortak odak saatleri "
    "belirlemesini ve acil olmayan mesajları ertesi iş gününe bırakmasını öneriyor."
)

app = FastAPI(
    title="İçerik Dönüştürücü",
    description="Uzun metinleri 7 platforma (LinkedIn, Instagram, X zinciri, WhatsApp/Telegram, E-posta, Kısa Video, YouTube) dönüştüren ve sadakat denetimi yapan uygulama.",
    version="2.0.0",
)

if PUBLIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(PUBLIC_DIR)), name="static")


def get_pipeline() -> ContentPipeline:
    """Varsayılan Gemini istemcisiyle pipeline örneği döndürür (testlerde override edilebilir)."""
    client = GeminiStructuredClient()
    return ContentPipeline(llm_client=client)


def _validate_source_length(text: str) -> str:
    cleaned = text.strip()
    limits = PLATFORM_CONFIG["input_limits"]
    min_chars = limits["min_chars"]
    max_chars = limits["max_chars"]
    if len(cleaned) < min_chars:
        raise HTTPException(
            status_code=400,
            detail=f"Kaynak metin çok kısa ({len(cleaned)} karakter). Lütfen en az {min_chars} karakter girin.",
        )
    if len(cleaned) > max_chars:
        raise HTTPException(
            status_code=400,
            detail=f"Kaynak metin çok uzun ({len(cleaned)} karakter). Lütfen en fazla {max_chars} karakter girin.",
        )
    return cleaned


async def _read_uploaded_text_file(file: UploadFile) -> str:
    limits = PLATFORM_CONFIG["input_limits"]
    allowed_ext = set(limits["allowed_extensions"])
    max_bytes = int(limits["max_file_size_bytes"])

    filename = (file.filename or "").strip()
    suffix = Path(filename).suffix.lower()
    if suffix not in allowed_ext:
        raise HTTPException(
            status_code=400,
            detail="Yalnızca .txt ve .md uzantılı metin dosyaları yüklenebilir.",
        )

    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Yüklenen dosya boş.")
    if len(raw_bytes) > max_bytes:
        raise HTTPException(
            status_code=400,
            detail="Dosya boyutu çok büyük. Lütfen en fazla 512 KB boyutunda bir .txt veya .md dosyası yükleyin.",
        )

    for encoding in ("utf-8-sig", "utf-8", "cp1254", "latin-1"):
        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue

    raise HTTPException(
        status_code=400,
        detail="Dosya metin olarak okunamadı. Lütfen UTF-8 kodlamalı bir .txt veya .md dosyası seçin.",
    )


@app.exception_handler(LLMServiceError)
async def llm_error_handler(_request: Request, exc: LLMServiceError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "detail": exc.user_message,
            "error_code": exc.error_code,
        },
    )


@app.get("/", include_in_schema=False)
def serve_index() -> FileResponse:
    index_path = PUBLIC_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Arayüz dosyası bulunamadı.")
    return FileResponse(str(index_path))


@app.get("/api/health")
def health_check() -> dict:
    return {
        "status": "ok",
        "model": get_gemini_model(),
        "thinking_level": get_thinking_level(),
        "default_prompt_version": get_default_prompt_version(),
        "platform_count": len(ALL_PLATFORM_IDS),
        "api_key_configured": get_gemini_api_key() is not None,
    }


@app.get("/api/config")
def get_ui_config() -> dict:
    return {
        "input_limits": PLATFORM_CONFIG["input_limits"],
        "default_selected_platforms": PLATFORM_CONFIG["default_selected_platforms"],
        "generation_groups": PLATFORM_CONFIG["generation_groups"],
        "tones": PLATFORM_CONFIG["tones"],
        "platforms": PLATFORM_CONFIG["platforms"],
        "shared_rules": PLATFORM_CONFIG["shared_rules"],
        "default_prompt_version": get_default_prompt_version(),
        "model": get_gemini_model(),
        "api_key_configured": get_gemini_api_key() is not None,
        "sample_text": SAMPLE_SOURCE_TEXT,
    }


@app.post("/api/parse-file")
async def parse_uploaded_file(file: UploadFile = File(...)) -> dict:
    """Yüklenen .txt veya .md dosyasının metnini okuyup ön yüze döndürür."""
    text = await _read_uploaded_text_file(file)
    cleaned = text.strip()
    return {
        "filename": file.filename,
        "text": cleaned,
        "char_count": len(cleaned),
    }


@app.post("/api/transform", response_model=TransformResponse)
def transform_content(
    payload: TransformRequest,
    pipeline: ContentPipeline = Depends(get_pipeline),
) -> TransformResponse:
    cleaned_source = _validate_source_length(payload.source_text)
    try:
        return pipeline.run_transform(
            source_text=cleaned_source,
            platforms=payload.platforms,
            tone=payload.tone,
            target_audience=payload.target_audience,
            prompt_version=payload.prompt_version,
        )
    except LLMServiceError:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/transform-file", response_model=TransformResponse)
async def transform_file_content(
    file: UploadFile = File(...),
    platforms: Annotated[str, Form()] = "linkedin,instagram,email",
    tone: Annotated[ToneId, Form()] = "profesyonel",
    target_audience: Annotated[str | None, Form()] = None,
    prompt_version: Annotated[str | None, Form()] = None,
    pipeline: ContentPipeline = Depends(get_pipeline),
) -> TransformResponse:
    """Doğrudan .txt/.md dosya yükleyerek 7 platformdan seçilenlere dönüştürme yapmak için multipart uç nokta."""
    raw_text = await _read_uploaded_text_file(file)
    cleaned_source = _validate_source_length(raw_text)

    valid_platforms = set(ALL_PLATFORM_IDS)
    parsed_platforms: list[PlatformId] = []
    for item in platforms.split(","):
        p = item.strip().lower()
        if p in valid_platforms and p not in parsed_platforms:
            parsed_platforms.append(p)  # type: ignore[arg-type]

    if not parsed_platforms:
        raise HTTPException(status_code=400, detail="En az bir geçerli platform seçilmelidir.")

    req = TransformRequest(
        source_text=cleaned_source,
        platforms=parsed_platforms,
        tone=tone,
        target_audience=target_audience,
        prompt_version=prompt_version if prompt_version in {"v1", "v2"} else None,  # type: ignore[arg-type]
    )
    return pipeline.run_transform(
        source_text=req.source_text,
        platforms=req.platforms,
        tone=req.tone,
        target_audience=req.target_audience,
        prompt_version=req.prompt_version,
    )


@app.post("/api/regenerate", response_model=RegenerateResponse)
def regenerate_platform(
    payload: RegenerateRequest,
    pipeline: ContentPipeline = Depends(get_pipeline),
) -> RegenerateResponse:
    cleaned_source = _validate_source_length(payload.source_text)
    instruction = payload.instruction.strip()
    if len(instruction) < 2:
        raise HTTPException(
            status_code=400,
            detail="Lütfen yeniden üretim için kısa bir düzenleme talimatı yazın.",
        )

    try:
        return pipeline.run_regenerate_single(
            source_text=cleaned_source,
            platform=payload.platform,
            instruction=instruction,
            tone=payload.tone,
            target_audience=payload.target_audience,
            current_content=payload.current_content,
            analysis=payload.analysis,
            prompt_version=payload.prompt_version,
        )
    except LLMServiceError:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
