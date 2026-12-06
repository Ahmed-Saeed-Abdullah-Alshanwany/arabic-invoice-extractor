"""HTTP API. Bad uploads become JSON errors. They do not take the process down."""

import logging

from fastapi import FastAPI, File, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from invoice_extractor import __version__
from invoice_extractor.errors import AppError
from invoice_extractor.excel import invoices_to_xlsx
from invoice_extractor.files import MAX_BYTES
from invoice_extractor.pipeline import extract_bytes
from invoice_extractor.schema import InvoiceExtraction

logger = logging.getLogger("invoice_extractor")

_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_MAX_BATCH = 20


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody


class ExportRequest(BaseModel):
    invoices: list[InvoiceExtraction] = Field(default_factory=list)


class BatchItem(BaseModel):
    filename: str
    invoice: InvoiceExtraction | None = None
    error: ErrorBody | None = None


class BatchResponse(BaseModel):
    results: list[BatchItem]


app = FastAPI(
    title="Invoice Extractor",
    version=__version__,
    summary="Extract structured fields from Arabic and English invoices.",
    description=(
        "Upload a JPG, PNG, or PDF. The response is a validated invoice with a "
        "confidence and a review flag on every field."
    ),
)


@app.exception_handler(AppError)
async def handle_app_error(_request, exc: AppError) -> JSONResponse:
    headers = {}
    if exc.retry_after is not None:
        headers["Retry-After"] = str(exc.retry_after)
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": exc.code, "message": exc.message}},
        headers=headers,
    )


@app.exception_handler(RequestValidationError)
async def handle_validation(_request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "invalid_request",
                "message": "The request is not a valid invoice payload.",
                "details": jsonable_encoder(exc.errors()),
            }
        },
    )


@app.exception_handler(Exception)
async def handle_unexpected(_request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled error while reading an invoice")
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "internal_error",
                "message": "The invoice could not be read. Try another file.",
            }
        },
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


def _read_upload(upload: UploadFile) -> bytes:
    """Read the spooled upload. The endpoint itself runs in a worker thread."""
    upload.file.seek(0)
    return upload.file.read(MAX_BYTES + 1)


@app.post(
    "/v1/extract",
    response_model=InvoiceExtraction,
    responses={415: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def extract_invoice(file: UploadFile = File(...)) -> InvoiceExtraction:
    """Extract one invoice. The part name is `file`.

    This is a plain function so Starlette runs it in a thread. OCR and the
    model call block for seconds; an async endpoint would freeze every other
    request on the event loop while that work ran.
    """
    return extract_bytes(_read_upload(file), file.filename)


@app.post("/v1/extract/batch", response_model=BatchResponse)
def extract_batch(files: list[UploadFile] = File(...)) -> BatchResponse:
    """Extract several invoices. One bad file does not reject the rest."""
    if not files:
        raise AppError("empty_file", "Upload at least one file.", 422)
    if len(files) > _MAX_BATCH:
        raise AppError("file_too_large", f"Upload at most {_MAX_BATCH} files at a time.", 413)
    results: list[BatchItem] = []
    for upload in files:
        name = upload.filename or "upload"
        try:
            data = _read_upload(upload)
            results.append(BatchItem(filename=name, invoice=extract_bytes(data, name)))
        except AppError as exc:
            results.append(
                BatchItem(
                    filename=name,
                    error=ErrorBody(code=exc.code, message=exc.message),
                )
            )
        except Exception:
            logger.exception("batch item failed: %s", name)
            results.append(
                BatchItem(
                    filename=name,
                    error=ErrorBody(code="internal_error", message="This file could not be read."),
                )
            )
    return BatchResponse(results=results)


@app.post("/v1/export")
def export_invoices(body: ExportRequest) -> Response:
    """Turn one or more extracted invoices into an Excel workbook."""
    if not body.invoices:
        raise AppError("empty_export", "Provide at least one invoice to export.", 422)
    content = invoices_to_xlsx(body.invoices)
    return Response(
        content=content,
        media_type=_XLSX,
        headers={"Content-Disposition": 'attachment; filename="invoices.xlsx"'},
    )
