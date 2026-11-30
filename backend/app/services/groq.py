import json
import logging
import httpx
from fastapi import HTTPException, UploadFile
from ..config import get_settings
from ..schemas import ExtractedProposal

logger = logging.getLogger(__name__)


class GroqService:
    base_url = "https://api.groq.com/openai/v1"

    def headers(self) -> dict[str, str]:
        key = get_settings().groq_api_key
        if not key:
            raise HTTPException(503, "Live voice AI is not configured. Add GROQ_API_KEY on the backend.")
        return {"Authorization": f"Bearer {key}"}

    async def transcribe(
        self, audio: UploadFile, language: str | None = None, prompt: str | None = None
    ) -> dict[str, str]:
        if not audio.content_type or not audio.content_type.startswith("audio/"):
            raise HTTPException(415, "Upload a supported audio file")
        content = await audio.read()
        if not content:
            raise HTTPException(422, "Audio recording is empty")
        files = {"file": (audio.filename or "segment.webm", content, audio.content_type)}

        # Map language names to Whisper ISO-639-1 codes
        iso_code = None
        if language and language.lower().strip() not in {"auto", "detect", "auto-detect", "unknown", ""}:
            l_lower = language.lower().strip()
            iso_map = {
                "hindi": "hi", "hi": "hi",
                "bengali": "bn", "bangla": "bn", "bn": "bn",
                "assamese": "as", "asamiya": "as", "as": "as",
                "english": "en", "en": "en",
                "marathi": "mr", "mr": "mr",
                "gujarati": "gu", "gu": "gu",
                "tamil": "ta", "ta": "ta",
                "telugu": "te", "te": "te",
                "kannada": "kn", "kn": "kn",
                "malayalam": "ml", "ml": "ml",
                "punjabi": "pa", "pa": "pa",
                "urdu": "ur", "ur": "ur",
            }
            iso_code = iso_map.get(l_lower)

        default_prompt = (
            "HisabVani kirana bookkeeping voice assistant in Hindi, Assamese, Bengali, English. "
            "Indian shopkeeping terms: Rajesh, Ramesh, Suresh, Rahim, Anita, Priya, Vikram, Sunita, Deepak, Manoj, Gupta, Sharma. "
            "Chawal, chaul, chal, rice, cheeni, chini, sugar, dal, toor, moong, tel, oil, doodh, dudh, gakhira, milk, atta, aata, "
            "haldi, mirch, sabun, soap, namak, salt, ghee, chai, cha, tea, biscuit, packet, kg, kilo, litre, piece, gram, bori, bag. "
            "Rupaye, rupees, rs, taka, tok, nagad, nogod, cash, UPI, gpay, phonepe, udhaar, baaki, baki, jama, hisaab, khata, "
            "bikri, becha, dilo, dilam, kharida, kharcha."
        )

        data: dict[str, str] = {
            "model": get_settings().groq_whisper_model,
            "response_format": "verbose_json",
            "prompt": prompt or default_prompt,
        }
        # If user explicitly specified language, pass it; otherwise let Whisper auto-detect
        if iso_code:
            data["language"] = iso_code

        try:
            async with httpx.AsyncClient(timeout=45) as client:
                response = await client.post(
                    f"{self.base_url}/audio/transcriptions",
                    headers=self.headers(),
                    data=data,
                    files=files,
                )
            response.raise_for_status()
            payload = response.json()
        except httpx.HTTPStatusError as exc:
            logger.warning("Groq operation=whisper_transcription status=%s detail=%s", exc.response.status_code, _safe_provider_detail(exc.response))
            # Preserve provider status codes so callers can distinguish a
            # retryable limit from an unavailable or invalid service.
            code = 429 if exc.response.status_code == 429 else 503
            raise HTTPException(code, f"Speech transcription failed: {exc.response.status_code}") from exc
        except httpx.HTTPError as exc:
            raise HTTPException(503, "Unable to reach the speech service") from exc

        text = payload.get("text")
        if not isinstance(text, str) or not text.strip():
            raise HTTPException(422, "No speech could be transcribed")

        returned_lang = str(payload.get("language") or "unknown")
        # Map ISO code or returned name to readable capitalized name if possible
        lang_display_map = {
            "hi": "Hindi", "hindi": "Hindi",
            "bn": "Bengali", "bengali": "Bengali", "bangla": "Bengali",
            "as": "Assamese", "assamese": "Assamese", "asamiya": "Assamese",
            "en": "English", "english": "English",
        }
        detected_readable = lang_display_map.get(returned_lang.lower(), returned_lang.capitalize())
        # If user explicitly specified language (not auto), keep their requested language
        if language and language.lower().strip() not in {"auto", "detect", "auto-detect", "unknown", ""}:
            res_lang = language
        else:
            res_lang = detected_readable if detected_readable != "Unknown" else "Hindi"

        return {"transcript": text.strip(), "language": res_lang}

    async def extract(
        self,
        transcript: str,
        language: str | None = None,
        context: dict | None = None,
    ) -> ExtractedProposal:
        ctx_lines = []
        if context:
            if context.get("customers"):
                ctx_lines.append(f"Known shop customers: {', '.join(context['customers'])}")
            if context.get("products"):
                ctx_lines.append(f"Known shop products: {', '.join(context['products'])}")
            if context.get("pending_txn"):
                ctx_lines.append(f"Pending transaction state: {json.dumps(context['pending_txn'])}")
            if context.get("previous_question"):
                ctx_lines.append(f"Previous assistant question asked: \"{context['previous_question']}\"")

        context_str = ("\nContext:\n" + "\n".join(ctx_lines)) if ctx_lines else ""

        sys_prompt = (
            "You are an expert multilingual bookkeeping assistant for Indian Kirana shopkeepers (HisabVani). "
            "You extract bookkeeping transactions from natural spoken conversations in Hindi, Assamese, Bengali, English, and code-mixed speech.\n\n"
            "Return strict JSON matching this schema:\n"
            "{\n"
            '  "type": "sale" | "payment" | "purchase" | "expense" | "stock_adjustment" | null,\n'
            '  "amount": number or null,\n'
            '  "payment_method": "cash" | "upi" | "credit" | "bank" | "other" | null,\n'
            '  "customer_name": string or null,\n'
            '  "supplier_name": string or null,\n'
            '  "category": string or null,\n'
            '  "product_name": string or null,\n'
            '  "quantity": number or null,\n'
            '  "unit": string or null,\n'
            '  "language": string,\n'
            '  "is_transaction": boolean,\n'
            '  "clarification_needed": boolean,\n'
            '  "clarification_question": string or null\n'
            "}\n\n"
            "CRITICAL EXTRACTION RULES:\n"
            "1. TRANSACTION TYPE:\n"
            "   - 'sale': Customer buying items ('becha', 'diya', 'sold', 'বিক্ৰী', 'দিলোঁ', 'দিলাম', 'উধাৰ', 'বাকী', 'বাকি', 'udhaar diya').\n"
            "   - 'payment': Customer settling/repaying credit ('jama', 'wapas', 'chukaya', 'paid back', 'repaid', 'ঘূৰাই দিলে', 'পরিশোধ').\n"
            "   - 'purchase': Shopkeeper buying goods/restocking ('kharida', 'bought', 'restock', 'stock aaya', 'ক্ৰয়', 'কেনাকাটা').\n"
            "   - 'expense': Shop operating expense ('kharcha', 'expense', 'petrol', 'rent', 'kiraya', 'electricity', 'bijli', 'খৰচ', 'খরচ').\n"
            "   - 'stock_adjustment': Damaged/spoiled stock ('damage', 'kharab', 'wastage').\n"
            "   - null: Only for purely non-transaction casual talk.\n\n"
            "2. PAYMENT METHOD:\n"
            "   - 'credit': 'udhaar', 'baaki', 'baki', 'khata', 'বাকী', 'বাকি', 'on credit'.\n"
            "   - 'cash': 'cash', 'nagad', 'nogod', 'নগদ', 'rokad', 'haath me'.\n"
            "   - 'upi': 'upi', 'gpay', 'phonepe', 'paytm', 'online', 'scanner', 'qr code'.\n"
            "   - 'bank': bank transfer, cheque, neft.\n"
            "   - null: when payment method is not mentioned.\n\n"
            "3. AMOUNT & CURRENCY:\n"
            "   - Amounts in rupees or taka ('rupaye', 'rupees', 'rs', 'taka', 'tok', 'টকা', 'টাকা').\n"
            "   - Words: 'sau' / 'eksho' / 'এশ' / 'একশো' = 100; 'do sau' / 'dui sho' = 200; 'paanch sau' = 500, etc.\n"
            "   - If amount is missing for a sale/payment/purchase/expense, set amount: null and clarification_needed: true.\n\n"
            "4. CUSTOMER MATCHING & NEW CUSTOMERS:\n"
            "   - Extract the customer name as spoken (e.g. 'Rajesh', 'Ramesh', 'Karan', 'Sneha', 'Deepak').\n"
            "   - Map to a known customer ONLY if it is an obvious alias/honorific (e.g. 'Rajesh ji' -> 'Rajesh Sharma').\n"
            "   - If the spoken customer name is NOT in the known customers list, NEVER substitute or guess a different customer from the list! Keep customer_name as the exact spoken name.\n"
            "   - Never invent or hallucinate missing details.\n\n"
            "5. CLARIFICATION QUESTIONS:\n"
            "   - If clarification_needed is true, formulate a short, natural question in the conversation's language (Hindi by default) asking ONLY for the missing piece.\n"
            "   - Missing amount: Hindi 'Kitne rupaye ka chawal diya?' / Assamese 'কিমান টকাৰ চাউল দিলে?' / Bengali 'কত টাকার চাল দিলেন?' / English 'What was the amount for the rice?'\n"
            "   - Missing payment method: Hindi 'Payment cash tha ya UPI?' / Assamese 'পেমেন্ট নগদ আছিল নে ইউপিআই?' / Bengali 'পেমেন্ট নগদ নাকি ইউপিআই?' / English 'Was the payment in cash or UPI?'\n"
            "   - Missing customer for credit: Hindi 'Udhaar kiske naam par darj karna hai?'\n"
            "   - Do NOT ask generic yes/no questions when transaction details are missing.\n"
        )

        user_content = (
            f"Extract bookkeeping details from the following transcript.\n"
            f"{context_str}\n"
            f"Language hint: {language or 'Hindi'}\n"
            f"Transcript: \"{transcript}\""
        )

        for attempt in range(3):
            try:
                async with httpx.AsyncClient(timeout=45) as client:
                    response = await client.post(
                        f"{self.base_url}/chat/completions",
                        headers={**self.headers(), "Content-Type": "application/json"},
                        json={
                            "model": get_settings().groq_extraction_model,
                            "messages": [
                                {"role": "system", "content": sys_prompt},
                                {"role": "user", "content": user_content},
                            ],
                            "temperature": 0,
                            "response_format": {"type": "json_object"},
                        },
                    )
                if response.status_code == 429:
                    logger.warning("Groq operation=llm_extraction status=429 detail=%s", _safe_provider_detail(response))
                    response.raise_for_status()
                if response.status_code in (500, 502, 503, 504) and attempt < 2:
                    import asyncio
                    await asyncio.sleep(1.5 * (attempt + 1))
                    continue
                response.raise_for_status()
                raw = response.json()["choices"][0]["message"]["content"]
                parsed = json.loads(raw)
                result = ExtractedProposal.model_validate(parsed)
                if language and not result.language:
                    result.language = language
                return result
            except (KeyError, json.JSONDecodeError, ValueError) as exc:
                raise HTTPException(502, "The extraction service returned invalid data") from exc
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code != 429:
                    logger.warning("Groq operation=llm_extraction status=%s detail=%s", exc.response.status_code, _safe_provider_detail(exc.response))
                if exc.response.status_code == 429:
                    raise HTTPException(429, "Transaction extraction rate limited") from exc
                if attempt == 2:
                    raise HTTPException(exc.response.status_code, "Transaction extraction failed") from exc
            except httpx.HTTPError as exc:
                if attempt == 2:
                    raise HTTPException(503, "Unable to reach the extraction service") from exc


groq_service = GroqService()


def _safe_provider_detail(response: httpx.Response) -> str:
    """Return only stable provider error identifiers, never echoed content."""
    try:
        payload = response.json()
    except ValueError:
        return "provider returned a non-JSON error"

    error = payload.get("error", {}) if isinstance(payload, dict) else {}
    if not isinstance(error, dict):
        return "provider returned an unstructured error"

    # Groq's message may include request material. Log only short enum-like
    # identifiers so diagnostics cannot accidentally expose prompts or keys.
    safe_fields = []
    for key in ("type", "code"):
        value = error.get(key)
        if isinstance(value, str) and value and len(value) <= 80 and value.replace("_", "").replace("-", "").isalnum():
            safe_fields.append(f"{key}={value}")
    return " ".join(safe_fields) if safe_fields else "provider error details omitted"
