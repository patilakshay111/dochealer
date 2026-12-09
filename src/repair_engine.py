# repair_engine.py: uses LLMs to verify doc staleness and generate targeted corrections
import json
from typing import List, Dict, Optional, Tuple
from pydantic import BaseModel
from openai import OpenAI
from config import CONFIDENCE_THRESHOLD, AUTO_MERGE_HIGH_CONFIDENCE, resolve_llm
from logutil import get_logger
from parser import CodeChunk
from doc_parser import DocSection
from link_graph import Link

log = get_logger("repair")


class StalenessCheck(BaseModel):
    # Result of checking whether a doc section is still accurate given code changes
    is_stale: bool
    confidence: float
    explanation: str
    specific_issues: List[str]


class Correction(BaseModel):
    # A proposed correction for a stale doc section
    doc_section_id: str
    original_content: str
    corrected_content: str
    confidence: float
    correction_mode: str


def _parse_json_safely(raw: str) -> Dict:
    # Strip markdown fences like ```json ... ``` before json.loads
    text = (raw or "").strip()
    if text.startswith("```"):
        lines = text.split("\n")
        # drop first fence and last fence
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        return json.loads(text)
    except Exception:
        return {}


class RepairEngine:
    # Verifies staleness with an LLM and generates targeted corrections for doc sections
    # Provider-agnostic: OpenAI, GitHub Models (Copilot-powered), or any OpenAI-compatible endpoint

    def __init__(self, api_key: Optional[str] = None, base_url: Optional[str] = None,
                 model: Optional[str] = None):
        resolved = resolve_llm()
        self.provider = resolved["provider"]
        self.model = model or resolved["model"]
        self.base_url = base_url if base_url is not None else resolved["base_url"]
        self.api_key = api_key or resolved["api_key"]
        self.source = resolved["source"]
        self._client: Optional[OpenAI] = None

    @property
    def client(self) -> OpenAI:
        if self._client is None:
            if not self.api_key:
                raise RuntimeError(
                    "No LLM credentials. Set OPENAI_API_KEY (provider=openai) or "
                    "GITHUB_TOKEN with models:read (provider=github-models).")
            kwargs: Dict = {"api_key": self.api_key}
            if self.base_url:
                kwargs["base_url"] = self.base_url
            self._client = OpenAI(**kwargs)
        return self._client

    def _chat(self, prompt: str, temperature: float = 0.0, json_mode: bool = False) -> str:
        kwargs: Dict = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature,
        }
        if json_mode:
            # newer openai SDKs support response_format; fall back gracefully
            try:
                kwargs["response_format"] = {"type": "json_object"}
            except Exception:
                pass
        response = self.client.chat.completions.create(**kwargs)
        log.debug("LLM raw response: type=%s repr=%.200s", type(response).__name__, repr(response))
        if isinstance(response, str):
            return response
        choices = getattr(response, "choices", None) or []
        if not choices:
            return ""
        msg = getattr(choices[0], "message", None)
        content = getattr(msg, "content", None) if msg is not None else None
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = []
            for p in content:
                if isinstance(p, dict):
                    parts.append(str(p.get("text", "")))
                else:
                    parts.append(str(getattr(p, "text", "")))
            return "".join(parts)
        return ""

    def check_staleness(self, old_code: str, new_code: str, doc_section: DocSection) -> StalenessCheck:
        # Ask the LLM whether the doc section is still accurate given the code change
        prompt = f"""You are a documentation accuracy checker. Given the old code, new code, and a documentation section, determine if the documentation is still accurate.

OLD CODE:
{old_code[:4000]}

NEW CODE:
{new_code[:4000]}

DOCUMENTATION SECTION ({doc_section.heading_path}):
{doc_section.content[:4000]}

CODE REFERENCES IN DOC: {', '.join(doc_section.code_references[:20])}

Respond with JSON only, no markdown:
{{"is_stale": true or false, "confidence": 0.0 to 1.0, "explanation": "brief explanation", "specific_issues": ["issue1"]}}
"""
        content = ""
        try:
            content = self._chat(prompt, temperature=0, json_mode=True)
            data = _parse_json_safely(content)
        except Exception as e:
            log.warning("LLM staleness call failed (%s/%s): %s",
                        self.provider, self.model, str(e)[:300])
            data = {"is_stale": False, "confidence": 0.0, "explanation": "llm error", "specific_issues": []}
        if not data:
            log.info("LLM returned non-JSON (preview %.150r); treating as not-stale", content[:150])
            data = {"is_stale": False, "confidence": 0.0, "explanation": "parse error", "specific_issues": []}

        try:
            confidence = float(data.get("confidence", 0.0))
        except Exception:
            confidence = 0.0
        confidence = max(0.0, min(1.0, confidence))

        issues = data.get("specific_issues", []) or []
        if isinstance(issues, str):
            issues = [issues]

        return StalenessCheck(
            is_stale=bool(data.get("is_stale", False)),
            confidence=confidence,
            explanation=str(data.get("explanation", "")),
            specific_issues=[str(x) for x in issues],
        )

    def _correction_mode(self, confidence: float) -> str:
        # Distinct modes: high-confidence can auto-merge, medium needs PR review, low is flag-only
        if confidence >= 0.85:
            return "auto_fix_high" if AUTO_MERGE_HIGH_CONFIDENCE else "auto_fix"
        if confidence >= CONFIDENCE_THRESHOLD:
            return "auto_fix"
        return "human_review"

    def generate_correction(self, doc_section: DocSection, new_code: str, staleness: StalenessCheck) -> Correction:
        # Rewrite only the stale parts of a doc section, preserving style and structure
        prompt = f"""You are a documentation repair assistant. Rewrite only the stale parts of this documentation section based on the new code.

CURRENT DOC SECTION ({doc_section.heading_path}):
{doc_section.content[:4000]}

NEW CODE:
{new_code[:4000]}

STALENESS DIAGNOSIS:
{staleness.explanation}
Specific issues: {', '.join(staleness.specific_issues)}

Instructions:
- Preserve the original style, tone, and structure
- Only rewrite parts that are now inaccurate
- Do NOT rewrite parts that are still accurate
- Output only the corrected documentation section, no explanations

Return the corrected content as plain text.
"""
        corrected_content = self._chat(prompt, temperature=0.1) or doc_section.content
        return Correction(
            doc_section_id=doc_section.id,
            original_content=doc_section.content,
            corrected_content=corrected_content.strip() or doc_section.content,
            confidence=staleness.confidence,
            correction_mode=self._correction_mode(staleness.confidence),
        )

    def validate_correction(self, doc_section: DocSection, correction: Correction, new_code: str) -> bool:
        # Second LLM pass to verify the correction is accurate and preserves correct parts
        # human_review items skip the strict gate - they are flags, not auto-fixes
        if correction.correction_mode == "human_review":
            return True
        prompt = f"""You are a documentation quality gate. Check if the corrected documentation accurately describes the new code and preserves parts that were already correct.

ORIGINAL DOC:
{doc_section.content[:3000]}

CORRECTED DOC:
{correction.corrected_content[:3000]}

NEW CODE:
{new_code[:3000]}

Respond with JSON only, no markdown:
{{"accurate": true or false, "preserved_correct_parts": true or false, "style_consistent": true or false, "passes_quality_gate": true or false}}
"""
        try:
            content = self._chat(prompt, temperature=0, json_mode=True)
            data = _parse_json_safely(content)
        except Exception:
            return False
        if not data:
            return False
        return bool(data.get("passes_quality_gate", False))

    def process_suspects(self, suspects: List[DocSection], old_code: str, new_code: str) -> List[Correction]:
        # For each suspect doc section, check staleness and generate corrections if needed
        # Both auto_fix AND human_review corrections are returned; caller routes by mode
        corrections: List[Correction] = []
        log.info("Checking %d suspect doc sections for staleness...", len(suspects))
        for section in suspects:
            try:
                staleness = self.check_staleness(old_code, new_code, section)
            except Exception as e:
                log.warning("Staleness check failed for %s: %s", section.doc_section_id if hasattr(section, "doc_section_id") else section.id, e)
                continue
            sid = section.id
            log.info("Verdict %s: stale=%s confidence=%.2f (%s)",
                     sid, staleness.is_stale, staleness.confidence, staleness.explanation[:160])
            if not staleness.is_stale:
                continue
            try:
                correction = self.generate_correction(section, new_code, staleness)
            except Exception as e:
                log.warning("Correction generation failed for %s: %s", sid, e)
                continue
            if correction.correction_mode == "human_review":
                corrections.append(correction)
                continue
            try:
                if self.validate_correction(section, correction, new_code):
                    corrections.append(correction)
            except Exception:
                continue
        return corrections
