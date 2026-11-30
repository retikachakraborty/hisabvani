import json
import httpx
from fastapi import HTTPException, UploadFile
from ..config import get_settings
from ..schemas import ExtractedProposal


class GroqService:
    base_url = "https://api.groq.com/openai/v1"
    def headers(self) -> dict[str, str]:
        key = get_settings().groq_api_key
        if not key: raise HTTPException(503, "Live voice AI is not configured. Add GROQ_API_KEY on the backend.")
        return {"Authorization": f"Bearer {key}"}
    async def transcribe(self, audio: UploadFile) -> dict[str, str]:
        if not audio.content_type or not audio.content_type.startswith("audio/"): raise HTTPException(415, "Upload a supported audio file")
        content = await audio.read()
        if not content: raise HTTPException(422, "Audio recording is empty")
        files = {"file": (audio.filename or "segment.webm", content, audio.content_type)}
        try:
            async with httpx.AsyncClient(timeout=45) as client:
                response = await client.post(f"{self.base_url}/audio/transcriptions", headers=self.headers(), data={"model": get_settings().groq_whisper_model, "response_format": "verbose_json"}, files=files)
            response.raise_for_status(); payload = response.json()
        except httpx.HTTPStatusError as exc: raise HTTPException(exc.response.status_code, "Speech transcription failed") from exc
        except httpx.HTTPError as exc: raise HTTPException(503, "Unable to reach the speech service") from exc
        text = payload.get("text")
        if not isinstance(text, str) or not text.strip(): raise HTTPException(422, "No speech could be transcribed")
        return {"transcript": text.strip(), "language": str(payload.get("language") or "unknown")}
    async def extract(self, transcript: str, language: str | None = None) -> ExtractedProposal:
        prompt = "Extract a potential Indian shop bookkeeping transaction. Return JSON only with type (sale|expense|purchase|payment|stock_adjustment|null), amount, payment_method (cash|upi|credit|bank|other|null), customer_name, category, product_name, quantity, language, is_transaction, clarification_needed, clarification_question. Never infer missing values. Normal conversation sets is_transaction false. Transcript: " + transcript
        try:
            async with httpx.AsyncClient(timeout=45) as client:
                response = await client.post(f"{self.base_url}/chat/completions", headers={**self.headers(), "Content-Type": "application/json"}, json={"model": get_settings().groq_extraction_model, "messages": [{"role": "system", "content": "Return strict JSON only."}, {"role": "user", "content": prompt}], "temperature": 0, "response_format": {"type": "json_object"}})
            response.raise_for_status(); raw = response.json()["choices"][0]["message"]["content"]
            result = ExtractedProposal.model_validate(json.loads(raw))
            if language and not result.language: result.language = language
            return result
        except (KeyError, json.JSONDecodeError, ValueError) as exc: raise HTTPException(502, "The extraction service returned invalid data") from exc
        except httpx.HTTPStatusError as exc: raise HTTPException(exc.response.status_code, "Transaction extraction failed") from exc
        except httpx.HTTPError as exc: raise HTTPException(503, "Unable to reach the extraction service") from exc


groq_service = GroqService()
