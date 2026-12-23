"""Prompt Chaining yürütücüsü: Analiz -> Üretim -> Denetim (+ en fazla 1 düzeltme)."""

from __future__ import annotations

import json
import time
from typing import Protocol, TypeVar

from pydantic import BaseModel

from src.config import (
    PLATFORM_CONFIG,
    format_platform_rules_for_prompt,
    get_default_prompt_version,
)
from src.formatter import build_formatted_output, get_platform_label
from src.prompt_loader import PromptLoader
from src.schemas import (
    AnalysisResult,
    AuditResult,
    GenerationResult,
    PlatformAudit,
    PlatformId,
    PlatformOutputPayload,
    RegenerateResponse,
    ToneId,
    TransformResponse,
)

T = TypeVar("T", bound=BaseModel)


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
    """3 aşamalı İçerik Dönüştürücü prompt zincirini yönetir."""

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

    def generate(
        self,
        *,
        source_text: str,
        analysis: AnalysisResult,
        platforms: list[PlatformId],
        tone: ToneId,
        target_audience: str | None,
        loader: PromptLoader,
    ) -> GenerationResult:
        tone_label, tone_desc = self._tone_info(tone)
        pair = loader.load(
            "generate",
            selected_platforms=", ".join(platforms),
            tone_label=tone_label,
            tone_description=tone_desc,
            target_audience=self._audience_text(target_audience),
            platform_rules=format_platform_rules_for_prompt(platforms),
            analysis_json=analysis.model_dump_json(indent=2),
            source_text=source_text,
        )
        result, _ = self.llm.generate_structured(
            system_instruction=pair.system,
            user_prompt=pair.user,
            response_model=GenerationResult,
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
        platforms: list[PlatformId],
        tone: ToneId,
        target_audience: str | None,
        loader: PromptLoader,
    ) -> GenerationResult:
        tone_label, tone_desc = self._tone_info(tone)
        selected_payload = {
            p: getattr(generated, p).model_dump()
            for p in platforms
            if getattr(generated, p) is not None
        }
        pair = loader.load(
            "revise",
            selected_platforms=", ".join(platforms),
            tone_label=tone_label,
            tone_description=tone_desc,
            target_audience=self._audience_text(target_audience),
            platform_rules=format_platform_rules_for_prompt(platforms),
            audit_json=audit_result.model_dump_json(indent=2),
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
    def _audit_has_issues(audit_result: AuditResult, platforms: list[PlatformId]) -> bool:
        if not audit_result.is_faithful:
            return True
        for item in audit_result.platform_audits:
            if item.platform in platforms and (not item.is_faithful or len(item.unsupported_claims) > 0):
                return True
        return False

    @staticmethod
    def _audit_map(audit_result: AuditResult, platforms: list[PlatformId]) -> dict[str, PlatformAudit]:
        mapped = {item.platform: item for item in audit_result.platform_audits}
        for p in platforms:
            if p not in mapped:
                mapped[p] = PlatformAudit(
                    platform=p,
                    is_faithful=audit_result.is_faithful,
                    unsupported_claims=[],
                    notes="Denetim tamamlandı.",
                )
        return mapped

    def _assemble_platform_payloads(
        self,
        *,
        generated: GenerationResult,
        audit_result: AuditResult,
        platforms: list[PlatformId],
        was_revised: bool,
    ) -> tuple[dict[str, PlatformOutputPayload], str | None]:
        audit_by_platform = self._audit_map(audit_result, platforms)
        outputs: dict[str, PlatformOutputPayload] = {}
        warning_platforms: list[str] = []

        for p in platforms:
            content_obj = getattr(generated, p)
            if content_obj is None:
                continue
            content_dict, formatted_text, metrics = build_formatted_output(p, content_obj)
            p_audit = audit_by_platform[p]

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
                content=content_dict,
                formatted_text=formatted_text,
                metrics=metrics,
                audit=p_audit,
                was_revised=was_revised,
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
        """Tam zinciri çalıştırır: Analiz -> Üretim -> Denetim -> (Gerekirse 1x Düzeltme + Tekrar Denetim)."""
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
                was_revised=False,
                persistent_warning=None,
            )

        # 2. Aşama: Tek çağrıda seçilen tüm platformların üretimi
        self._pause()
        generated = self.generate(
            source_text=source_text,
            analysis=analysis,
            platforms=platforms,
            tone=tone,
            target_audience=target_audience,
            loader=loader,
        )

        # 3. Aşama: Sadakat denetimi
        self._pause()
        audit_result = self.audit(
            source_text=source_text,
            analysis=analysis,
            generated=generated,
            platforms=platforms,
            loader=loader,
        )

        was_revised = False
        if self._audit_has_issues(audit_result, platforms):
            # Sorun varsa üretim tam olarak BİR kez düzeltilir
            self._pause()
            revised = self.revise(
                source_text=source_text,
                generated=generated,
                audit_result=audit_result,
                platforms=platforms,
                tone=tone,
                target_audience=target_audience,
                loader=loader,
            )
            # Yalnızca dolu dönen alanları güncelle (boş dönen olursa önceki metni koru)
            for p in platforms:
                if getattr(revised, p) is None and getattr(generated, p) is not None:
                    setattr(revised, p, getattr(generated, p))
            generated = revised
            was_revised = True

            # Düzeltme sonrası son sadakat kontrolü
            self._pause()
            audit_result = self.audit(
                source_text=source_text,
                analysis=analysis,
                generated=generated,
                platforms=platforms,
                loader=loader,
            )

        outputs, persistent_warning = self._assemble_platform_payloads(
            generated=generated,
            audit_result=audit_result,
            platforms=platforms,
            was_revised=was_revised,
        )

        return TransformResponse(
            status="success",
            prompt_version=version,
            model=self.llm.model,
            thinking_level=self.llm.thinking_level,
            invalid_reason=None,
            analysis=analysis,
            outputs=outputs,
            was_revised=was_revised,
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
        """Kullanıcının kısa talimatıyla yalnızca tek bir platformun içeriğini yeniden üretir ve denetler."""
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

        was_revised = False
        if self._audit_has_issues(audit_result, [platform]):
            self._pause()
            revised = self.revise(
                source_text=source_text,
                generated=generated,
                audit_result=audit_result,
                platforms=[platform],
                tone=tone,
                target_audience=target_audience,
                loader=loader,
            )
            if getattr(revised, platform) is not None:
                generated = revised
            was_revised = True
            self._pause()
            audit_result = self.audit(
                source_text=source_text,
                analysis=effective_analysis,
                generated=generated,
                platforms=[platform],
                loader=loader,
            )

        outputs, persistent_warning = self._assemble_platform_payloads(
            generated=generated,
            audit_result=audit_result,
            platforms=[platform],
            was_revised=was_revised,
        )
        if platform not in outputs:
            raise ValueError(f"Model '{platform}' platformu için içerik döndürmedi.")

        return RegenerateResponse(
            status="success",
            prompt_version=version,
            model=self.llm.model,
            thinking_level=self.llm.thinking_level,
            output=outputs[platform],
            was_revised=was_revised,
            persistent_warning=persistent_warning,
        )
