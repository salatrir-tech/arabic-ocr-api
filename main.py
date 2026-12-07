import os, time, collections
from fastapi import FastAPI, UploadFile, File, Form, Header, HTTPException
from providers import get_provider

MAX_BYTES = 5 * 1024 * 1024
ALLOWED = {"image/jpeg", "image/png", "image/webp"}
LANGS = {"ar", "ar-MA", "ar-EG", "ar-GULF", "fr", "en"}
FREE_LIMIT = int(os.environ.get("FREE_LIMIT", "100"))
PROXY_SECRET = os.environ.get("RAPIDAPI_PROXY_SECRET", "")
DAILY_CAP = int(os.environ.get("DAILY_CAP", "200"))  # hard global cap so free Gemini quota is never exceeded
USER_MONTHLY = int(os.environ.get("USER_MONTHLY", "50"))
KEYS = {k for k in os.environ.get("API_KEYS", "dev-test-key").split(",") if k}

app = FastAPI(title="Arabic Accessibility API (prototype)", version="0.1.0",
              description="Prototype. Images are processed in memory and never stored. Not a medical or safety device.")
usage = collections.defaultdict(lambda: {"requests": 0, "errors": 0, "tokens_in": 0, "tokens_out": 0})
provider = get_provider()

_day = {"d": None, "n": 0}
def auth(key, proxy_secret=None, rapid_user=None):
    if PROXY_SECRET:  # RapidAPI mode: only the Rapid proxy may call; quotas per Rapid user
        if proxy_secret != PROXY_SECRET:
            raise HTTPException(403, {"error": "forbidden"})
        key = "rapid:" + (rapid_user or "anon"); KEYS.add(key)
    elif key not in KEYS:
        raise HTTPException(401, {"error": "invalid_api_key"})
    import datetime
    today = datetime.date.today().isoformat()
    if _day["d"] != today: _day.update(d=today, n=0)
    if _day["n"] >= DAILY_CAP:
        raise HTTPException(429, {"error": "daily_capacity_reached"})
    if usage[key]["requests"] >= (USER_MONTHLY if PROXY_SECRET else FREE_LIMIT):
        raise HTTPException(429, {"error": "quota_exceeded"})
    _day["n"] += 1
    return key

async def read_image(file: UploadFile):
    if file.content_type not in ALLOWED:
        raise HTTPException(415, {"error": "unsupported_media_type", "allowed": sorted(ALLOWED)})
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, {"error": "image_too_large", "max_bytes": MAX_BYTES})
    return data

def call(kind, key, data, mime, lang, detail):
    t = time.time()
    usage[key]["requests"] += 1
    try:
        out, tok = provider.run(kind, data, mime, lang, detail)
    except NotImplementedError:
        usage[key]["requests"] -= 1
        raise HTTPException(501, {"error": "not_available", "detail": "image description is not offered by this deployment; use /v1/ocr"})
    except Exception:
        usage[key]["errors"] += 1
        raise HTTPException(502, {"error": "provider_failed"})  # no image data in errors
    usage[key]["tokens_in"] += tok["in"]; usage[key]["tokens_out"] += tok["out"]
    out["usage"] = {"tokens_in": tok["in"], "tokens_out": tok["out"], "latency_ms": int((time.time() - t) * 1000),
                    "provider": provider.name}
    out["disclaimer"] = "أداة مساعدة وليست بديلا عن الحكم البشري. قد تكون النتيجة غير دقيقة."
    return out

@app.post("/v1/image/describe", include_in_schema=False)
async def describe(image: UploadFile = File(...), lang: str = Form("ar"), detail: str = Form("short"),
                   x_api_key: str = Header(None), x_rapidapi_proxy_secret: str = Header(None), x_rapidapi_user: str = Header(None)):
    x_api_key = auth(x_api_key, x_rapidapi_proxy_secret, x_rapidapi_user)
    if lang not in LANGS or detail not in {"short", "full"}:
        raise HTTPException(422, {"error": "bad_params"})
    return call("describe", x_api_key, await read_image(image), image.content_type, lang, detail)

@app.post("/v1/ocr")
async def ocr(image: UploadFile = File(...), lang: str = Form("ar"), x_api_key: str = Header(None), x_rapidapi_proxy_secret: str = Header(None), x_rapidapi_user: str = Header(None)):
    x_api_key = auth(x_api_key, x_rapidapi_proxy_secret, x_rapidapi_user)
    if lang not in LANGS:
        raise HTTPException(422, {"error": "bad_params"})
    return call("ocr", x_api_key, await read_image(image), image.content_type, lang, "full")

@app.get("/v1/usage")
def get_usage(x_api_key: str = Header(None)):
    auth(x_api_key) if usage[x_api_key]["requests"] < FREE_LIMIT else None
    if x_api_key not in KEYS: raise HTTPException(401, {"error": "invalid_api_key"})
    return {**usage[x_api_key], "limit": FREE_LIMIT}

@app.get("/v1/health")
def health():
    return {"status": "ok", "provider": provider.name}
