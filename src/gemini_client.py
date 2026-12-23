"""Google Gemini (google-genai) istemcisi: Structured Output, thinking_level ve hata yönetimi."""

from __future__ import annotations

import logging
import time
from typing import TypeVar

from google import genai
from google.genai import types
from google.genai.errors import APIError
from pydantic import BaseModel, ValidationError

from src.config import get_gemini_api_key, get_gemini_model, get_thinking_level

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

THINKING_LEVEL_MAP = {
    "minimal": types.ThinkingLevel.MINIMAL,
    "low": types.ThinkingLevel.LOW,
    "medium": types.ThinkingLevel.MEDIUM,
    "high": types.ThinkingLevel.HIGH,
}


class LLMServiceError(Exception):
    """Kullanıcıya anlaşılır Türkçe hata mesajı döndürmek için temel servis hatası."""

    def __init__(self, user_message: str, status_code: int = 502, error_code: str = "llm_error") -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.status_code = status_code
        self.error_code = error_code


class MissingAPIKeyError(LLMServiceError):
    def __init__(self) -> None:
        super().__init__(
            user_message=(
                "Gemini API anahtarı yapılandırılmamış. Lütfen proje klasöründeki .env dosyasına "
                "geçerli bir GEMINI_API_KEY değeri ekleyin ve sunucuyu yeniden başlatın."
            ),
            status_code=503,
            error_code="missing_api_key",
        )


class RateLimitError(LLMServiceError):
    def __init__(self) -> None:
        super().__init__(
            user_message=(
                "Gemini API istek limiti (429) aşıldı. Kısa bir süre bekleyip tekrar deneyin."
            ),
            status_code=429,
            error_code="rate_limit",
        )


class InvalidModelOutputError(LLMServiceError):
    def __init__(self, detail: str = "") -> None:
        msg = "Model beklenen yapılandırılmış JSON formatında geçerli bir yanıt üretmedi. Lütfen tekrar deneyin."
        if detail:
            msg = f"{msg} ({detail})"
        super().__init__(
            user_message=msg,
            status_code=502,
            error_code="invalid_model_output",
        )


class GeminiStructuredClient:
    """google-genai SDK üzerinden Structured Output + Pydantic doğrulamalı çağrılar yapar."""

    def __init__(
        self,
        model: str | None = None,
        thinking_level: str | None = None,
        max_retries: int = 4,
        base_backoff_seconds: float = 4.0,
    ) -> None:
        self.model = model or get_gemini_model()
        raw_level = (thinking_level or get_thinking_level()).lower()
        self.thinking_level = raw_level if raw_level in THINKING_LEVEL_MAP else "low"
        self.max_retries = max_retries
        self.base_backoff_seconds = base_backoff_seconds
        self._client: genai.Client | None = None

    def _get_client(self) -> genai.Client:
        api_key = get_gemini_api_key()
        if not api_key:
            raise MissingAPIKeyError()
        if self._client is None:
            # Anahtar yalnızca sunucuda bellek içi istemciye aktarılır; loglanmaz
            self._client = genai.Client(api_key=api_key)
        return self._client

    def _build_config(self, system_instruction: str, response_model: type[T], temperature: float) -> types.GenerateContentConfig:
        config_kwargs: dict = {
            "system_instruction": system_instruction,
            "response_mime_type": "application/json",
            "response_schema": response_model,
            "temperature": temperature,
        }
        # thinking_level Gemini 3+ modelleriyle uyumludur (2.5 modellerde thinking_budget kullanılır)
        if "2.5" not in self.model and "2.0" not in self.model and "1.5" not in self.model:
            config_kwargs["thinking_config"] = types.ThinkingConfig(
                thinking_level=THINKING_LEVEL_MAP[self.thinking_level]
            )
        return types.GenerateContentConfig(**config_kwargs)

    def generate_structured(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
        response_model: type[T],
        temperature: float = 0.2,
    ) -> tuple[T, str]:
        """Gemini'ye structured output çağrısı yapar, 429'da artan sürelerle dener ve Pydantic ile doğrular."""
        client = self._get_client()
        config = self._build_config(system_instruction, response_model, temperature)

        last_api_error: APIError | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = client.models.generate_content(
                    model=self.model,
                    contents=user_prompt,
                    config=config,
                )
                return self._parse_and_validate(response, response_model)
            except APIError as exc:
                last_api_error = exc
                status_code = getattr(exc, "code", None)
                message_lower = str(exc).lower()

                if status_code == 429 or "429" in message_lower or "resource_exhausted" in message_lower:
                    if attempt < self.max_retries:
                        wait_sec = self.base_backoff_seconds * (2 ** attempt)
                        logger.warning(
                            "Gemini 429 limit hatası alındı; %.1f sn beklenip yeniden deneniyor (%d/%d).",
                            wait_sec,
                            attempt + 1,
                            self.max_retries,
                        )
                        time.sleep(wait_sec)
                        continue
                    raise RateLimitError() from exc

                if status_code in (401, 403):
                    raise LLMServiceError(
                        user_message="Gemini API anahtarı geçersiz veya bu model için yetkisiz. Lütfen .env dosyasındaki GEMINI_API_KEY değerini kontrol edin.",
                        status_code=401,
                        error_code="auth_error",
                    ) from exc

                if status_code == 404:
                    raise LLMServiceError(
                        user_message=f"Seçilen Gemini modeli ('{self.model}') bulunamadı veya erişilemiyor. .env dosyasındaki GEMINI_MODEL değerini kontrol edin.",
                        status_code=400,
                        error_code="model_not_found",
                    ) from exc

                if status_code and 500 <= int(status_code) < 600 and attempt < self.max_retries:
                    wait_sec = self.base_backoff_seconds * (2 ** attempt)
                    logger.warning("Gemini sunucu hatası (%s); %.1f sn sonra tekrar deneniyor.", status_code, wait_sec)
                    time.sleep(wait_sec)
                    continue

                raise LLMServiceError(
                    user_message="Gemini API isteği sırasında bir hata oluştu. Lütfen kısa süre sonra tekrar deneyin.",
                    status_code=502,
                    error_code="api_error",
                ) from exc
            except LLMServiceError:
                raise
            except Exception as exc:
                logger.exception("Beklenmeyen Gemini istemci hatası.")
                raise LLMServiceError(
                    user_message="Yapay zeka servisine bağlanırken beklenmeyen bir sorun oluştu. İnternet bağlantınızı ve sunucu ayarlarını kontrol edin.",
                    status_code=502,
                    error_code="connection_error",
                ) from exc

        if last_api_error is not None:
            raise RateLimitError() from last_api_error
        raise LLMServiceError("Gemini API isteği tamamlanamadı.")

    @staticmethod
    def _parse_and_validate(response: object, response_model: type[T]) -> tuple[T, str]:
        """Hem SDK parsed sonucunu hem ham JSON metnini sunucu tarafında Pydantic ile doğrular."""
        raw_text = getattr(response, "text", None) or ""
        parsed = getattr(response, "parsed", None)

        try:
            if isinstance(parsed, response_model):
                raw_json = raw_text.strip() or parsed.model_dump_json(ensure_ascii=False)
                # Sunucuda yeniden doğrulama
                validated = response_model.model_validate(parsed.model_dump())
                return validated, raw_json

            if raw_text.strip():
                validated = response_model.model_validate_json(raw_text.strip())
                return validated, raw_text.strip()
        except ValidationError as exc:
            logger.warning("Model JSON çıktısı Pydantic doğrulamasından geçemedi: %s", exc.error_count())
            raise InvalidModelOutputError("Şema doğrulaması başarısız") from exc

        raise InvalidModelOutputError("Boş model yanıtı")
