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
- Ships with nine synthetic invoices (five Arabic, four English) and an eval script. Scoring a folder calls Groq vision. There is no offline parser.

## How a page is read

Groq vision (`qwen/qwen3.8-27b` unless `VISION_MODEL` is set) reads the page image and returns JSON. Arabic-Indic digits are normalized after that. Dates are read day-first (`05/11/2021` is 5 November 2021). A short post-process then strips a leading `#` from the invoice number, keeps the short brand before ` - `, and cuts a 10–12 digit tax id back to 9 digits. Currency stays null unless a currency word or symbol was printed. The arithmetic check does not trust the model to add.

PDFs are rendered to images and sent the same way. At most 3 pages, and the request stays under Groq's 20MB vision cap.

`LLM_PROVIDER` must be `groq`, with `LLM_API_KEY` or `GROQ_API_KEY`. The HTTP API does not change.

```mermaid
flowchart LR
  upload[JPG PNG or PDF] --> check[Validate file]
  check --> image[Page images]
  image --> vision[Groq vision]
  vision --> tidy[Normalize fields]
  tidy --> math[Arithmetic checks]
  math --> json[Validated JSON]
  json --> ui[Streamlit review]
  json --> xlsx[Excel workbook]
```

## Run it

Python 3.11 or newer:

```bash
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
  "provider": "groq",
  "source": "vision"
}
```

`source` is `vision`. `provider` is `groq`.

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
| `vision_requires_groq` | 503 | `LLM_PROVIDER` is not `groq` |
| `llm_not_configured` | 503 | Groq needs `LLM_API_KEY` or `GROQ_API_KEY` |
| `llm_unavailable` | 502 | Model host did not respond |
| `llm_invalid_json` | 502 | Model reply was not the invoice JSON |
| `empty_export` | 422 | Export with no invoices |
| `invalid_request` | 422 | Export body failed validation |
| `internal_error` | 500 | Unexpected failure, no stack trace |

## Review UI

The page is English or Arabic. The invoice image is on the left. Fields and line items are editable. Totals are rechecked on every edit. Download JSON for one invoice, Excel for one invoice, or add several to a batch and download one workbook. Warnings name the line that does not add up.

## Configuration

Copy `.env.example`. Never commit `.env`.

| `LLM_PROVIDER` | Key | What it does |
| --- | --- | --- |
| `groq` | `LLM_API_KEY` or `GROQ_API_KEY` | Reads the page with the vision model. This is the only extraction path. |
| `ollama` | none | Kept for the chat client. Extraction rejects it with `vision_requires_groq`. |

The vision model is `VISION_MODEL`, default `qwen/qwen3.8-27b` (Groq vision docs, December 2026: JSON mode, at most 3 images, request at most 20MB). `LLM_MODEL` does not select it. The eval header prints `Model:` as the vision model that will be called.

```bash
LLM_PROVIDER=groq LLM_API_KEY=... uvicorn invoice_extractor.api:app --port 8000
```

## Evaluation

The header prints `Provider:` and `Model:` (the vision model, not the old text-model id). `all_fields` scores every field. `labeled` drops keys listed in `_unlabeled_fields`. `strict` is the same fields as `labeled`, except a file that errors counts each of those fields as wrong. `Errors:` counts files that were not scored; those files stay out of `all_fields` and `labeled`. QA uses `strict`.

`data/samples` is synthetic. The footer says so. It is not a score on real invoices.

With the key already in the environment:

```bash
LLM_PROVIDER=groq python -m invoice_extractor.eval data/real
```

Each invoice is paired with a JSON file of the same stem (`en_clinic.png` and `en_clinic.json`). Text matches after case-folding and Arabic alef normalization. Tax numbers match on digits only. Amounts match within 0.05. Line items are compared in order. Ground truth stores Western digits and ISO dates, which is what the API returns after normalization.

`data/samples` is nine files drawn by `scripts/generate_samples.py`. Five are Arabic, four are English. `ar_horizon.png` is a clean Naskh page with Western digits. `ar_kufi.png` is a two-column Kufi form with Arabic-Indic digits. `ar_table.png` is a ruled table in Noto Sans Arabic, also Arabic-Indic. `ar_phone.jpg` is rotated, speckled, and saved as a low-quality JPEG, with Arabic-Indic digits. `ar_zatca.png` adds a phase-1 ZATCA-style QR (TLV tags for seller, VAT number, time, total, and tax) and is labeled synthetic, not a real ZATCA invoice. `en_mismatch.png` prints `2 × 100` as `250` so the checker must flag it. `en_digital.pdf` is a digital PDF and is rendered to an image like every other file. Every picture carries the line "Synthetic sample. Not a real invoice."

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

Keep the real scans out of git if they contain client data. The script only reads the folder you pass.

### Dev set and the held-out 17

`data/dev_coru/` is 16 Egyptian receipts from CORU `Receipt/val.zip`, hand-labeled for prompt tuning. `data/real_coru/` is a different 17 from `QA/test.zip`. Do not tune on `data/real_coru`. Both pins are dataset commit `b032b74f26346da8c4c090d37079b51adbadcb6d`. The photos are not in git. Each `checksums.txt` is the SHA-256 of those photos.

```bash
python scripts/fetch_dev_coru.py
python scripts/fetch_coru.py
LLM_PROVIDER=groq python -m invoice_extractor.eval data/dev_coru
LLM_PROVIDER=groq python -m invoice_extractor.eval data/real_coru
```

The fetch scripts refuse to continue if a hash does not match. Run the dev folder while changing the prompt. Run `data/real_coru` once after that. Acceptance is the `strict` block.

## Tests

```bash
pip install -r requirements-dev.txt
ruff check . && ruff format --check .
pytest
```

The model call is mocked. File errors are tested with corrupt bytes, not with a live provider. GitHub Actions runs the same lint and tests on Python 3.11.

## Layout

```text
invoice_extractor/api.py         HTTP API
invoice_extractor/pipeline.py    vision, then arithmetic
invoice_extractor/vision.py      Groq vision request
invoice_extractor/postprocess.py field normalizers
invoice_extractor/llm.py         Groq client and retry clock
invoice_extractor/excel.py       workbook export
invoice_extractor/eval.py        field accuracy
streamlit_app.py                 review UI
data/dev_coru/                   tuning labels (Receipt/val.zip)
data/real_coru/                  held-out labels (QA/test.zip)
data/samples/                    synthetic invoices and ground truth
```

## Limits

There is no login, no queue, and no hosted URL yet. The demo GIF and the live link at the top are placeholders until those exist. Quote a number only from a Groq run whose header prints the vision model, and keep `data/real_coru` as a single final check.
