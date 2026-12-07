# Arabic OCR API (open-source, early prototype)
FastAPI service that extracts Arabic, French and English text from photos using Tesseract. Images are processed in memory and not stored by this code.
Endpoints: POST /v1/ocr, GET /v1/usage, GET /v1/health. Interactive docs at /docs.
Status: small prototype. Tested only on a small synthetic image set; no real-world accuracy claims. Can be wrong, especially with handwriting, blur, or mixed Arabic/Latin lines. Not a medical or safety device: do not rely on it for medication or crossing the road.
Run: `docker build -t ocr . && docker run -p 8000:8000 ocr`. Env: RAPIDAPI_PROXY_SECRET, DAILY_CAP, USER_MONTHLY.
License: MIT
