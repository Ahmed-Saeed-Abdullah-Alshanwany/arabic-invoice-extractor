# Invoice Extractor

Accountants and studio managers in Egypt still receive invoices as phone photos, scans, and PDFs, in Arabic and in English, and retype them into Excel. This service reads the file and returns the invoice as checked JSON: invoice number, date, vendor, tax number, buyer, currency, line items, subtotal, tax, and grand total. Each field has a confidence and a review flag. A reviewer corrects anything that looks wrong, then exports one invoice or a batch to Excel.

Built by Ahmed as a client deliverable for freelance work (Upwork, Mostaql).

**Live demo:** _add the deployed URL here_

**Demo:** _replace this line with a 20–30 second GIF of an upload, a correction, and an Excel export (`docs/demo.gif`)._

## What it does

- Accepts JPG, PNG, and PDF, including a mildly blurry photo.
- Reads Arabic and English, and converts Arabic-Indic digits (٠١٢٣) and Persian digits (۰۱۲۳) to Western digits before parsing.
- Normalizes dates to ISO `YYYY-MM-DD`. Day/month order is day-first. When both numbers are 12 or less, the date is flagged for review.
- Checks `quantity × unit price` against the line total, and `subtotal + tax` against the grand total. Printed numbers are kept. A mismatch is a warning, not a silent rewrite.
- Exports `.xlsx` with an Invoices sheet and a Line items sheet.
- Ships with nine synthetic invoices (five Arabic, four English) and an eval script. The default score is the offline parser on those drawings, not a model score on real invoices.

## Why OCR, then a text model

A vision model can read a page in one call. It is a poor default for this job.

The files that actually arrive are phone photos and Arabic scans. Tesseract with `ara+eng` runs on the same machine and reads Arabic words and Western digits well enough to structure. Arabic-Indic digits printed on the page are a weaker spot for this OCR build: the normalizer converts them when the engine emits them, and several synthetic pages exist so that miss is visible. The chat model then only has to structure text it has already been given. That call fits Groq's free tier or a local Ollama model, and the arithmetic check does not trust the model to add.

Digital PDFs skip OCR. If the PDF has a text layer, that text is used directly.

The offline parser (`LLM_PROVIDER=heuristic`) is the default so the sample set, the tests, and the review UI run with no API key. It is a fallback, not the production reader. It expects one label per line. Real client photos should use Groq or Ollama. The provider is an environment variable. The HTTP API does not change.

A vision model can be added later behind the same provider setting. v1 does not ship one, on purpose.

```mermaid
flowchart LR
  upload[JPG PNG or PDF] --> check[Validate file]
  check --> kind{PDF with a text layer?}
  kind -->|yes| text[Read the text layer]
  kind -->|no| prep[Contrast and upscale]
  prep --> ocr[Tesseract ara plus eng]
  text --> digits[Normalize digits]
  ocr --> digits
  digits --> reader{LLM_PROVIDER}
  reader -->|heuristic| rules[Label parser]
  reader -->|ollama or groq| model[Chat completion]
  rules --> math[Arithmetic checks]
  model --> math
  math --> json[Validated JSON]
  json --> ui[Streamlit review]
  json --> xlsx[Excel workbook]
```

## Run it

Python 3.11 or newer. Tesseract with English and Arabic:

```bash
sudo apt-get install tesseract-ocr tesseract-ocr-eng tesseract-ocr-ara
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

API:

```bash
uvicorn invoice_extractor.api:app --reload --port 8000
```

Review UI, in another terminal:

```bash
streamlit run streamlit_app.py
```

Open `http://127.0.0.1:8501`. Leave `INVOICE_API_URL` empty to extract inside the UI. Set it to `http://127.0.0.1:8000` to send files to the API instead.

Docker, from the repo root:

```bash
docker build -t invoice-extractor .
docker run --rm -p 8000:8000 --env-file .env invoice-extractor
docker run --rm -p 8501:8501 --env-file .env invoice-extractor \
  streamlit run streamlit_app.py --server.address 0.0.0.0 --server.port 8501
```

## API

`POST /v1/extract` with a multipart part named `file`.

```bash
curl -s -F "file=@data/samples/en_digital.pdf" http://127.0.0.1:8000/v1/extract
```

Every field has the same shape. Dates are ISO. `buyer_name` may be null when the invoice has no buyer. `needs_review` is true when a required field is missing, confidence is under 0.6, or the arithmetic does not agree.

```json
{
  "invoice_number": {"value": "INV-4410", "confidence": 0.9, "needs_review": false, "review_reason": null},
  "invoice_date": {"value": "2026-04-09", "confidence": 0.9, "needs_review": false, "review_reason": null},
  "vendor_name": {"value": "Red Sea Consulting", "confidence": 0.9, "needs_review": false, "review_reason": null},
  "vendor_tax_number": {"value": "778-221-903", "confidence": 0.9, "needs_review": false, "review_reason": null},
  "buyer_name": {"value": "Luxor Hotels", "confidence": 0.9, "needs_review": false, "review_reason": null},
  "currency": {"value": "USD", "confidence": 0.9, "needs_review": false, "review_reason": null},
  "line_items": [
    {
      "description": {"value": "Workshop day", "confidence": 0.86, "needs_review": false, "review_reason": null},
      "quantity": {"value": 2.0, "confidence": 0.86, "needs_review": false, "review_reason": null},
      "unit_price": {"value": 400.0, "confidence": 0.86, "needs_review": false, "review_reason": null},
      "line_total": {"value": 800.0, "confidence": 0.86, "needs_review": false, "review_reason": null}
    }
  ],
  "subtotal": {"value": 920.0, "confidence": 0.9, "needs_review": false, "review_reason": null},
  "tax": {"value": 0.0, "confidence": 0.9, "needs_review": false, "review_reason": null},
  "grand_total": {"value": 920.0, "confidence": 0.9, "needs_review": false, "review_reason": null},
  "warnings": [],
  "needs_review": false,
  "provider": "heuristic",
  "source": "pdf_text"
}
```

`source` is `pdf_text` or `ocr`. `source_text` is the text that was parsed, after digit normalization. `provider` is the reader that produced the fields.

Several files, one bad file does not reject the rest:

```bash
curl -s \
  -F "files=@data/samples/en_clinic.png" \
  -F "files=@notes.txt" \
  http://127.0.0.1:8000/v1/extract/batch
```

Excel for one or many invoices already in the JSON shape:

```bash
curl -s -X POST http://127.0.0.1:8000/v1/export \
  -H "content-type: application/json" \
  -d @invoice.json \
  -o invoices.xlsx
```

The body is `{"invoices": [ ...extraction objects... ]}`.

A bad upload returns JSON and the process stays up:

```bash
curl -s -F "file=@notes.txt" http://127.0.0.1:8000/v1/extract
```

```json
{"error": {"code": "unsupported_file", "message": "Upload a JPG, PNG, or PDF invoice."}}
```

| Code | Status | When |
| --- | --- | --- |
| `unsupported_file` | 415 | Not a JPG, PNG, or PDF |
| `empty_file` | 422 | Empty upload |
| `corrupt_file` | 422 | Truncated image or PDF |
| `encrypted_pdf` | 422 | Password required |
| `too_many_pages` | 422 | More than 10 pages |
| `file_too_large` | 413 | Larger than 15 MB |
| `no_text` | 422 | Nothing readable |
| `ocr_unavailable` | 503 | Tesseract or Arabic data missing |
| `llm_not_configured` | 503 | Provider needs `LLM_API_KEY` |
| `llm_unavailable` | 502 | Model host did not respond |
| `llm_invalid_json` | 502 | Model reply was not the invoice JSON |
| `empty_export` | 422 | Export with no invoices |
| `invalid_request` | 422 | Export body failed validation |
| `internal_error` | 500 | Unexpected failure, no stack trace |

## Review UI

The page is English or Arabic. The invoice image is on the left. Fields and line items are editable. Totals are rechecked on every edit. Download JSON for one invoice, Excel for one invoice, or add several to a batch and download one workbook. Warnings name the line that does not add up.

## Configuration

Copy `.env.example`. Never commit `.env`.

| `LLM_PROVIDER` | Key | Default model | Use it when |
| --- | --- | --- | --- |
| `heuristic` | none | — | Offline fallback. No model call. This is what the sample score measures. |
| `ollama` | none | `llama3.2` at `http://127.0.0.1:11434/v1` | A model running on this machine |
| `groq` | `LLM_API_KEY` or `GROQ_API_KEY` | `openai/gpt-oss-20b` | Free tier, real photos |

`LLM_MODEL` and `LLM_BASE_URL` override the defaults. Free-tier model ids change. If Groq returns 404, set `LLM_MODEL` to a current id from Groq's docs. As of December 2026 the free chat model used here is `openai/gpt-oss-20b`.

Ollama:

```bash
ollama pull llama3.2
LLM_PROVIDER=ollama uvicorn invoice_extractor.api:app --port 8000
```

Groq:

```bash
LLM_PROVIDER=groq LLM_API_KEY=... uvicorn invoice_extractor.api:app --port 8000
```

`EXTRACT_MODE=vision` sends the page image to Groq's vision model (`qwen/qwen3.8-27b`, at most 3 images, request under 20MB) and does not run Tesseract. `EXTRACT_MODE=ocr` remains the default. Compare them on the real receipts with:

```bash
EXTRACT_MODE=vision LLM_PROVIDER=groq python -m invoice_extractor.eval data/real_coru
```

The key must already be in `LLM_API_KEY` or `GROQ_API_KEY`. Acceptance is the `strict` line. Vision lives in `invoice_extractor/vision.py` so the OCR path can be removed later if vision wins.

## Evaluation

The number printed for `data/samples` is the **heuristic baseline on synthetic drawings**. It is not an OCR+LLM result, and it is not a result on real invoices. The script says so in the header and again under the total, and it prints `Provider:` so a Groq run cannot be mistaken for the offline parser.

Offline baseline, no key:

```bash
python -m invoice_extractor.eval data/samples
```

On the machine that drew the files (Tesseract 5.3, `LLM_PROVIDER` unset) that command reports **91/158** for `all_fields`, `labeled`, and `strict`. `all_fields` scores every field. `labeled` drops keys listed in `_unlabeled_fields`. `strict` is the same fields as `labeled`, except a file that errors counts each of those fields as wrong. The synthetic set has no unlabeled fields and no errors, so the three totals match. Arabic-Indic pages, the rotated photo, and the QR layout are most of the misses. `Errors:` is unchanged: those files stay out of `all_fields` and `labeled`. QA uses `strict` for acceptance.

Once `LLM_API_KEY` or `GROQ_API_KEY` is already in the environment, the same script calls Groq. Point it at a folder of real invoices when you have one:

```bash
LLM_PROVIDER=groq python -m invoice_extractor.eval data/real
```

Each invoice is paired with a JSON file of the same stem (`en_clinic.png` and `en_clinic.json`). Text matches after case-folding and Arabic alef normalization. Tax numbers match on digits only. Amounts match within 0.05. Line items are compared in order. Ground truth stores Western digits and ISO dates, which is what the API returns after normalization.

`data/samples` is nine files drawn by `scripts/generate_samples.py`. Five are Arabic, four are English. `ar_horizon.png` is a clean Naskh page with Western digits. `ar_kufi.png` is a two-column Kufi form with Arabic-Indic digits. `ar_table.png` is a ruled table in Noto Sans Arabic, also Arabic-Indic. `ar_phone.jpg` is rotated, speckled, and saved as a low-quality JPEG, with Arabic-Indic digits. `ar_zatca.png` adds a phase-1 ZATCA-style QR (TLV tags for seller, VAT number, time, total, and tax) and is labeled synthetic, not a real ZATCA invoice. `en_mismatch.png` prints `2 × 100` as `250` so the checker must flag it. `en_digital.pdf` uses the PDF text layer. Every picture carries the line "Synthetic sample. Not a real invoice."

Regenerate with `python scripts/generate_samples.py` (Pillow with libraqm, plus `qrcode` from `requirements-dev.txt`).

### A real 20-invoice set

Add client files beside the samples, or in a new folder. Do not rename the truth files.

```text
data/real/01.jpg
data/real/01.json
data/real/02.pdf
data/real/02.json
```

```json
{
  "invoice_number": "INV-1058",
  "invoice_date": "2025-11-28",
  "vendor_name": "Nile Medical Supplies",
  "vendor_tax_number": "312-558-901",
  "buyer_name": "Hana Farouk Clinic",
  "currency": "EGP",
  "line_items": [
    {"description": "Examination gloves", "quantity": 20, "unit_price": 45.0, "line_total": 900.0}
  ],
  "subtotal": 1087.5,
  "tax": 152.25,
  "grand_total": 1239.75,
  "needs_review": false
}
```

Use null for a field that is truly absent. `invoice_date` is ISO. Amounts are numbers, not strings. With the key already exported:

```bash
LLM_PROVIDER=groq python -m invoice_extractor.eval data/real
```

Keep the real scans out of git if they contain client data. The script only reads the folder you pass. Do not quote the synthetic heuristic total as this command's result.

### Fixed 17-receipt set

`data/real_coru/` holds hand labels for 17 Egyptian receipts from the public CORU / ReceiptSense QA split. The photos are not in git. `checksums.txt` is the SHA-256 of each photo at dataset commit `b032b74f26346da8c4c090d37079b51adbadcb6d`.

```bash
python scripts/fetch_coru.py
python -m invoice_extractor.eval data/real_coru
```

`fetch_coru.py` downloads `QA/test.zip` at that revision and refuses to continue if a hash does not match. Fields listed in `_unlabeled_fields` stay in the `all_fields` score and drop out of the `labeled` score.

## Tests

```bash
pip install -r requirements-dev.txt
ruff check . && ruff format --check .
pytest
```

The model call is mocked. File errors are tested with corrupt bytes, not with a live provider. GitHub Actions installs Tesseract and runs the same lint and tests on Python 3.11.

## Layout

```text
invoice_extractor/api.py        HTTP API
invoice_extractor/pipeline.py   OCR or PDF text, then the reader, then arithmetic
invoice_extractor/heuristic.py  offline parser
invoice_extractor/llm.py        Ollama and Groq
invoice_extractor/excel.py      workbook export
invoice_extractor/eval.py       field accuracy
streamlit_app.py                review UI
data/samples/                   synthetic invoices and ground truth
```

## v1 limits

The heuristic reader wants a label on its own line. It is not a layout model, and its score on `data/samples` is not a promise about client photos. Measure Groq or Ollama on the 20-invoice folder above before quoting a number. There is no login, no queue, and no hosted URL yet. The demo GIF and the live link at the top are placeholders until those exist.
