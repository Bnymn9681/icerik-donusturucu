"""7 platformlu Prompt Chaining yürütücüsü: Analiz -> 2 Gruplu Üretim -> Tek Çağrı Denetim (+ Sorunlu Platformlara 1x Düzeltme)."""

from __future__ import annotations

import json
import logging
import time
from typing import Protocol, TypeVar

from pydantic import BaseModel

from src.config import (
    PLATFORM_CONFIG,
    format_platform_rules_for_prompt,
    get_default_prompt_version,
    split_platforms_by_group,
)
from src.formatter import build_formatted_output, get_platform_group, get_platform_label
from src.gemini_client import LLMServiceError
from src.prompt_loader import PromptLoader
from src.schemas import (
    AnalysisResult,
    AuditResult,
    GenerationResult,
    GroupError,
    GroupId,
    PlatformAudit,
    PlatformId,
    PlatformOutputPayload,
    RegenerateResponse,
    StructuredGenerationResult,
    TextPostsGenerationResult,
    ToneId,
    TransformResponse,
)

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

GROUP_SCHEMA_MAP: dict[GroupId, type[TextPostsGenerationResult] | type[StructuredGenerationResult]] = {
    "short_text": TextPostsGenerationResult,
    "long_structured": StructuredGenerationResult,
}


class StructuredLLMProtocol(Protocol):
    model: str
    thinking_level: str

    def generate_structured(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
        response_model: type[T],
        temperature: float = 0.2,
    ) -> tuple[T, str]: ...


class ContentPipeline:
    """7 platformlu, iki gruplu İçerik Dönüştürücü prompt zincirini yönetir."""

    def __init__(
        self,
        llm_client: StructuredLLMProtocol,
        inter_call_delay: float = 0.0,
    ) -> None:
        self.llm = llm_client
        self.inter_call_delay = inter_call_delay

    def _pause(self) -> None:
        if self.inter_call_delay > 0:
            time.sleep(self.inter_call_delay)

    def _tone_info(self, tone: ToneId) -> tuple[str, str]:
        tone_cfg = PLATFORM_CONFIG["tones"][tone]
        return tone_cfg["label"], tone_cfg["description"]

    @staticmethod
    def _audience_text(target_audience: str | None) -> str:
        cleaned = (target_audience or "").strip()
        return cleaned if cleaned else "Belirtilmedi (genel okur kitlesi)"

    def analyze(
        self,
        *,
        source_text: str,
        tone: ToneId,
        target_audience: str | None,
        loader: PromptLoader,
    ) -> AnalysisResult:
        tone_label, tone_desc = self._tone_info(tone)
        pair = loader.load(
            "analyze",
            source_text=source_text,
            tone_label=tone_label,
            tone_description=tone_desc,
            target_audience=self._audience_text(target_audience),
        )
        result, _ = self.llm.generate_structured(
            system_instruction=pair.system,
            user_prompt=pair.user,
            response_model=AnalysisResult,
            temperature=0.1,
        )
        return result

    def generate_group(
        self,
        *,
        group_id: GroupId,
        source_text: str,
        analysis: AnalysisResult,
        platforms: list[PlatformId],
        tone: ToneId,
        target_audience: str | None,
        loader: PromptLoader,
    ) -> TextPostsGenerationResult | StructuredGenerationResult:
        """Verilen grup (short_text veya long_structured) için yalnızca seçili platform kuralları ve örnekleriyle tek çağrı yapar."""
        tone_label, tone_desc = self._tone_info(tone)
        response_schema = GROUP_SCHEMA_MAP[group_id]
        pair = loader.load(
            "generate",
            selected_platforms=", ".join(platforms),
            tone_label=tone_label,
            tone_description=tone_desc,
            target_audience=self._audience_text(target_audience),
            platform_rules=format_platform_rules_for_prompt(platforms),
            few_shot_examples=loader.load_few_shot_examples(platforms),
            analysis_json=analysis.model_dump_json(indent=2),
            source_text=source_text,
        )
        result, _ = self.llm.generate_structured(
            system_instruction=pair.system,
            user_prompt=pair.user,
            response_model=response_schema,
            temperature=0.4,
        )
        return result

    def audit(
        self,
        *,
        source_text: str,
        analysis: AnalysisResult,
        generated: GenerationResult,
        platforms: list[PlatformId],
        loader: PromptLoader,
    ) -> AuditResult:
        """Tüm üretilen çıktıları tek çağrıda kaynak metinle karşılaştırır."""
        selected_payload = {
            p: getattr(generated, p).model_dump()
            for p in platforms
            if getattr(generated, p) is not None
        }
        facts_json = json.dumps(
            [f.model_dump() for f in analysis.facts],
            ensure_ascii=False,
            indent=2,
        )
        pair = loader.load(
            "audit",
            selected_platforms=", ".join(platforms),
            source_text=source_text,
            facts_json=facts_json,
            generated_json=json.dumps(selected_payload, ensure_ascii=False, indent=2),
        )
        result, _ = self.llm.generate_structured(
            system_instruction=pair.system,
            user_prompt=pair.user,
            response_model=AuditResult,
            temperature=0.0,
        )
        return result

    def revise(
        self,
        *,
        source_text: str,
        generated: GenerationResult,
        audit_result: AuditResult,
        problematic_platforms: list[PlatformId],
        tone: ToneId,
        target_audience: str | None,
        loader: PromptLoader,
    ) -> GenerationResult:
        """Yalnızca denetimde sorun bulunan platformları tek çağrıda bir kez düzeltir."""
        tone_label, tone_desc = self._tone_info(tone)
        selected_payload = {
            p: getattr(generated, p).model_dump()
            for p in problematic_platforms
            if getattr(generated, p) is not None
        }
        filtered_audits = AuditResult(
            is_faithful=False,
            platform_audits=[
                a for a in audit_result.platform_audits if a.platform in problematic_platforms
            ],
        )
        pair = loader.load(
            "revise",
            selected_platforms=", ".join(problematic_platforms),
            tone_label=tone_label,
            tone_description=tone_desc,
            target_audience=self._audience_text(target_audience),
            platform_rules=format_platform_rules_for_prompt(problematic_platforms),
            audit_json=filtered_audits.model_dump_json(indent=2),
            generated_json=json.dumps(selected_payload, ensure_ascii=False, indent=2),
            source_text=source_text,
        )
        result, _ = self.llm.generate_structured(
            system_instruction=pair.system,
            user_prompt=pair.user,
            response_model=GenerationResult,
            temperature=0.2,
        )
        return result

    @staticmethod
    def _audit_map(audit_result: AuditResult, platforms: list[PlatformId]) -> dict[PlatformId, PlatformAudit]:
        mapped: dict[PlatformId, PlatformAudit] = {
            item.platform: item for item in audit_result.platform_audits if item.platform in platforms
        }
        for p in platforms:
            if p not in mapped:
                mapped[p] = PlatformAudit(
                    platform=p,
                    is_faithful=audit_result.is_faithful,
                    unsupported_claims=[],
                    notes="Denetim tamamlandı.",
                )
        return mapped

    @staticmethod
    def _find_problematic_platforms(
        audit_by_platform: dict[PlatformId, PlatformAudit],
        platforms: list[PlatformId],
        overall_faithful: bool,
    ) -> list[PlatformId]:
        problematic: list[PlatformId] = []
        for p in platforms:
            item = audit_by_platform[p]
            if not item.is_faithful or len(item.unsupported_claims) > 0:
                problematic.append(p)
        # Üst seviye is_faithful=False dönüp platform listesinde detay işaretlemediyse tümünü sorunlu say
        if not problematic and not overall_faithful:
            return list(platforms)
        return problematic

    def _assemble_platform_payloads(
        self,
        *,
        generated: GenerationResult,
        audit_by_platform: dict[PlatformId, PlatformAudit],
        platforms: list[PlatformId],
        revised_platforms: set[PlatformId],
    ) -> tuple[dict[str, PlatformOutputPayload], str | None]:
        outputs: dict[str, PlatformOutputPayload] = {}
        warning_platforms: list[str] = []

        for p in platforms:
            content_obj = getattr(generated, p)
            if content_obj is None:
                continue
            content_dict, formatted_text, metrics = build_formatted_output(p, content_obj)
            p_audit = audit_by_platform[p]
            was_p_revised = p in revised_platforms

            p_warning: str | None = None
            if not p_audit.is_faithful or p_audit.unsupported_claims:
                p_warning = (
                    "Otomatik düzeltmeye rağmen kaynak metinde doğrudan doğrulanamayan ifadeler tespit edildi. "
                    "Yayınlamadan önce işaretlenen iddiaları kontrol edin."
                )
                warning_platforms.append(get_platform_label(p))

            outputs[p] = PlatformOutputPayload(
                platform=p,
                label=get_platform_label(p),
                group=get_platform_group(p),
                content=content_dict,
                formatted_text=formatted_text,
                metrics=metrics,
                audit=p_audit,
                was_revised=was_p_revised,
                warning=p_warning,
            )

        persistent_warning: str | None = None
        if warning_platforms:
            joined = ", ".join(warning_platforms)
            persistent_warning = (
                f"Sadakat denetiminde düzeltme sonrasında da bazı uyarılar kaldı ({joined}). "
                "Lütfen ilgili sekmelerdeki denetim notlarını inceleyin."
            )

        return outputs, persistent_warning

    def run_transform(
        self,
        *,
        source_text: str,
        platforms: list[PlatformId],
        tone: ToneId = "profesyonel",
        target_audience: str | None = None,
        prompt_version: str | None = None,
    ) -> TransformResponse:
        """Tam zinciri yürütür: Analiz -> 2 Gruplu Üretim (kısmi hata toleranslı) -> Tek Denetim -> Sorunlu Platformlarda 1x Düzeltme."""
        version = prompt_version or get_default_prompt_version()
        loader = PromptLoader(version=version)

        # 1. Aşama: Analiz
        analysis = self.analyze(
            source_text=source_text,
            tone=tone,
            target_audience=target_audience,
            loader=loader,
        )
        if not analysis.is_valid:
            reason = (
                (analysis.invalid_reason or "").strip()
                or "Girilen metin içerik üretimi için yetersiz veya anlamsız görünüyor."
            )
            return TransformResponse(
                status="invalid_input",
                prompt_version=version,
                model=self.llm.model,
                thinking_level=self.llm.thinking_level,
                invalid_reason=reason,
                analysis=analysis,
                outputs={},
                group_errors=[],
                was_revised=False,
                revised_platforms=[],
                persistent_warning=None,
            )

        # 2. Aşama: İki gruba bölerek yalnızca seçimi olan grupları çağır
        grouped = split_platforms_by_group(list(platforms))
        merged_generated = GenerationResult()
        succeeded_platforms: list[PlatformId] = []
        group_errors: list[GroupError] = []
        first_llm_error: LLMServiceError | None = None

        for group_id_raw, group_platforms_raw in grouped.items():
            group_id: GroupId = group_id_raw  # type: ignore[assignment]
            group_platforms: list[PlatformId] = group_platforms_raw  # type: ignore[assignment]
            group_label = PLATFORM_CONFIG["generation_groups"][group_id]["label"]

            self._pause()
            try:
                group_result = self.generate_group(
                    group_id=group_id,
                    source_text=source_text,
                    analysis=analysis,
                    platforms=group_platforms,
                    tone=tone,
                    target_audience=target_audience,
                    loader=loader,
                )
                for p in group_platforms:
                    val = getattr(group_result, p, None)
                    if val is not None:
                        setattr(merged_generated, p, val)
                        succeeded_platforms.append(p)
            except LLMServiceError as exc:
                logger.warning("'%s' üretim grubu başarısız oldu: %s", group_id, exc.error_code)
                if first_llm_error is None:
                    first_llm_error = exc
                group_errors.append(
                    GroupError(
                        group_id=group_id,
                        group_label=group_label,
                        platforms=group_platforms,
                        error_code=exc.error_code,
                        message=exc.user_message,
                    )
                )
            except Exception as exc:
                logger.exception("'%s' üretim grubunda beklenmeyen hata.", group_id)
                wrapped = LLMServiceError(
                    user_message=f"{group_label} grubu üretilirken beklenmeyen bir hata oluştu.",
                    status_code=502,
                    error_code="group_generation_error",
                )
                if first_llm_error is None:
                    first_llm_error = wrapped
                group_errors.append(
                    GroupError(
                        group_id=group_id,
                        group_label=group_label,
                        platforms=group_platforms,
                        error_code=wrapped.error_code,
                        message=wrapped.user_message,
                    )
                )

        # Hiçbir gruptan çıktı alınamadıysa ilk hatayı yükselt
        if not succeeded_platforms:
            if first_llm_error is not None:
                raise first_llm_error
            raise LLMServiceError(
                user_message="Model seçilen platformlar için içerik üretmedi. Lütfen tekrar deneyin.",
                status_code=502,
                error_code="empty_generation",
            )

        # Kullanıcının seçtiği sırayı koru
        ordered_succeeded: list[PlatformId] = [p for p in platforms if p in succeeded_platforms]

        # 3. Aşama: Tüm başarılı çıktılar için TEK çağrıda sadakat denetimi
        self._pause()
        initial_audit = self.audit(
            source_text=source_text,
            analysis=analysis,
            generated=merged_generated,
            platforms=ordered_succeeded,
            loader=loader,
        )
        audit_by_platform = self._audit_map(initial_audit, ordered_succeeded)
        problematic = self._find_problematic_platforms(
            audit_by_platform,
            ordered_succeeded,
            initial_audit.is_faithful,
        )

        revised_set: set[PlatformId] = set()
        if problematic:
            # Sorun varsa YALNIZCA sorunlu platformları 1 kez yeniden üret
            self._pause()
            revised_result = self.revise(
                source_text=source_text,
                generated=merged_generated,
                audit_result=initial_audit,
                problematic_platforms=problematic,
                tone=tone,
                target_audience=target_audience,
                loader=loader,
            )
            for p in problematic:
                revised_val = getattr(revised_result, p, None)
                if revised_val is not None:
                    setattr(merged_generated, p, revised_val)
            revised_set.update(problematic)

            # Düzeltilen sorunlu platformları tek çağrıda son kez denetle
            self._pause()
            followup_audit = self.audit(
                source_text=source_text,
                analysis=analysis,
                generated=merged_generated,
                platforms=problematic,
                loader=loader,
            )
            updated_map = self._audit_map(followup_audit, problematic)
            audit_by_platform.update(updated_map)

        outputs, persistent_warning = self._assemble_platform_payloads(
            generated=merged_generated,
            audit_by_platform=audit_by_platform,
            platforms=ordered_succeeded,
            revised_platforms=revised_set,
        )

        return TransformResponse(
            status="partial_success" if group_errors else "success",
            prompt_version=version,
            model=self.llm.model,
            thinking_level=self.llm.thinking_level,
            invalid_reason=None,
            analysis=analysis,
            outputs=outputs,
            group_errors=group_errors,
            was_revised=len(revised_set) > 0,
            revised_platforms=[p for p in ordered_succeeded if p in revised_set],
            persistent_warning=persistent_warning,
        )

    def run_regenerate_single(
        self,
        *,
        source_text: str,
        platform: PlatformId,
        instruction: str,
        tone: ToneId = "profesyonel",
        target_audience: str | None = None,
        current_content: dict | None = None,
        analysis: AnalysisResult | None = None,
        prompt_version: str | None = None,
    ) -> RegenerateResponse:
        """Kullanıcının kısa talimatıyla 7 platformdan yalnızca seçili tek platformu yeniden üretir ve denetler."""
        version = prompt_version or get_default_prompt_version()
        loader = PromptLoader(version=version)

        effective_analysis = analysis
        if effective_analysis is None:
            effective_analysis = self.analyze(
                source_text=source_text,
                tone=tone,
                target_audience=target_audience,
                loader=loader,
            )
            self._pause()

        tone_label, tone_desc = self._tone_info(tone)
        pair = loader.load(
            "regenerate",
            platform_id=platform,
            tone_label=tone_label,
            tone_description=tone_desc,
            target_audience=self._audience_text(target_audience),
            platform_rules=format_platform_rules_for_prompt([platform]),
            few_shot_examples=loader.load_few_shot_examples([platform]),
            user_instruction=instruction.strip(),
            current_content_json=json.dumps(current_content, ensure_ascii=False, indent=2)
            if current_content
            else "Yok",
            analysis_json=effective_analysis.model_dump_json(indent=2),
            source_text=source_text,
        )

        generated, _ = self.llm.generate_structured(
            system_instruction=pair.system,
            user_prompt=pair.user,
            response_model=GenerationResult,
            temperature=0.4,
        )

        self._pause()
        audit_result = self.audit(
            source_text=source_text,
            analysis=effective_analysis,
            generated=generated,
            platforms=[platform],
            loader=loader,
        )
        audit_by_platform = self._audit_map(audit_result, [platform])
        problematic = self._find_problematic_platforms(
            audit_by_platform,
            [platform],
            audit_result.is_faithful,
        )

        revised_set: set[PlatformId] = set()
        if problematic:
            self._pause()
            revised = self.revise(
                source_text=source_text,
                generated=generated,
                audit_result=audit_result,
                problematic_platforms=[platform],
                tone=tone,
                target_audience=target_audience,
                loader=loader,
            )
            if getattr(revised, platform) is not None:
                generated = revised
            revised_set.add(platform)
            self._pause()
            followup = self.audit(
                source_text=source_text,
                analysis=effective_analysis,
                generated=generated,
                platforms=[platform],
                loader=loader,
            )
            audit_by_platform = self._audit_map(followup, [platform])

        outputs, persistent_warning = self._assemble_platform_payloads(
            generated=generated,
            audit_by_platform=audit_by_platform,
            platforms=[platform],
            revised_platforms=revised_set,
        )
        if platform not in outputs:
            raise ValueError(f"Model '{platform}' platformu için içerik döndürmedi.")

        return RegenerateResponse(
            status="success",
            prompt_version=version,
            model=self.llm.model,
            thinking_level=self.llm.thinking_level,
            output=outputs[platform],
            was_revised=len(revised_set) > 0,
            persistent_warning=persistent_warning,
        )
