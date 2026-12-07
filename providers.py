import base64, os, time, httpx

SAFETY_PROMPT_AR = """أنت مساعد وصف صور لشخص كفيف أو ضعيف البصر. اكتب بالعربية الفصحى المبسطة (أو باللغة المطلوبة).
قواعد: صف ما هو ظاهر فقط ولا تخترع تفاصيل. ابدأ بجملة تلخيص ثم التفاصيل المهمة والمواقع (يمين/يسار/أمام) والألوان.
لا تحدد هوية أي شخص. لا تعطي تشخيصا طبيا ولا جرعات دواء. لا تقل إن الطريق آمن للعبور.
إذا كان شيء غير واضح فقل ذلك صراحة. أعد JSON فقط بالشكل:
{"description": str, "confidence": "high|medium|low", "uncertain_items": [str], "warnings": [str]}"""

OCR_PROMPT = """Extract all text from the image exactly as written (Arabic, French, English). Keep reading order, line breaks.
Do not translate, do not correct, do not invent. Mark unreadable parts as [unreadable].
Return JSON only: {"text": str, "numbers": [str], "dates": [str], "currencies": [str], "confidence": "high|medium|low"}"""

class MockProvider:
    name = "mock"
    def run(self, kind, image_bytes, mime, lang, detail):
        if kind == "describe":
            return {"description": "وصف تجريبي (مزود وهمي، ليس نتيجة حقيقية)", "confidence": "low",
                    "uncertain_items": [], "warnings": ["mock"]}, {"in": 0, "out": 0}
        return {"text": "", "numbers": [], "dates": [], "currencies": [], "confidence": "low"}, {"in": 0, "out": 0}

class GeminiProvider:
    name = "gemini"
    def __init__(self):
        self.key = os.environ["GEMINI_API_KEY"]
        self.model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
    def run(self, kind, image_bytes, mime, lang, detail):
        prompt = SAFETY_PROMPT_AR if kind == "describe" else OCR_PROMPT
        prompt += f"\nاللغة المطلوبة: {lang}. مستوى التفصيل: {detail}."
        body = {"contents": [{"parts": [{"text": prompt},
                {"inline_data": {"mime_type": mime, "data": base64.b64encode(image_bytes).decode()}}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}}
        r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
                       headers={"x-goog-api-key": self.key}, json=body, timeout=30)
        r.raise_for_status()
        j = r.json()
        import json
        txt = j["candidates"][0]["content"]["parts"][0]["text"]
        u = j.get("usageMetadata", {})
        return json.loads(txt), {"in": u.get("promptTokenCount", 0), "out": u.get("candidatesTokenCount", 0)}

def get_provider():
    p = os.environ.get("PROVIDER", "mock")
    return {"tesseract": TesseractProvider, "gemini": GeminiProvider}.get(p, MockProvider)()


class TesseractProvider:
    """Open-source OCR (Tesseract). Runs locally, no data leaves the server. No image description support."""
    name = "tesseract"
    LANG = {"ar": "ara+eng", "ar-MA": "ara+fra+eng", "ar-EG": "ara+eng", "ar-GULF": "ara+eng", "fr": "fra+eng", "en": "eng"}
    def run(self, kind, image_bytes, mime, lang, detail):
        import io, re, pytesseract
        from PIL import Image
        if kind != "ocr":
            raise NotImplementedError
        im = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        im.thumbnail((3000, 3000))
        d = pytesseract.image_to_data(im, lang=self.LANG.get(lang, "ara+eng"), config="--psm 6",
                                      output_type=pytesseract.Output.DICT)
        confs = [float(c) for c, t in zip(d["conf"], d["text"]) if t.strip() and float(c) >= 0]
        text = pytesseract.image_to_string(im, lang=self.LANG.get(lang, "ara+eng"), config="--psm 6").strip()
        avg = sum(confs) / len(confs) if confs else 0
        conf = "high" if avg >= 85 else "medium" if avg >= 65 else "low"
        return {"text": text,
                "numbers": re.findall(r"\d[\d.,]*", text),
                "dates": re.findall(r"\b\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}\b", text),
                "currencies": re.findall(r"(?:درهم|ريال|دينار|جنيه|MAD|EUR|USD|\$|€)", text),
                "confidence": conf, "mean_word_confidence": round(avg, 1)}, {"in": 0, "out": 0}
