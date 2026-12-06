"""Review UI: the invoice on the left, editable fields on the right, Excel at the end.

Run: streamlit run streamlit_app.py

Set INVOICE_API_URL to send the file to the API. Leave it empty to extract in-process.
"""

import json
import os

import httpx
import streamlit as st
from invoice_extractor.errors import AppError
from invoice_extractor.excel import invoices_to_xlsx
from invoice_extractor.files import preview_png
from invoice_extractor.pipeline import build_invoice, extract_bytes
from invoice_extractor.schema import InvoiceExtraction, RawInvoice, RawLineItem

_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

COPY = {
    "en": {
        "title": "Invoice review",
        "intro": "Upload a photo or PDF in Arabic or English. Correct any field, then export.",
        "upload": "Invoice file",
        "extract": "Extract",
        "empty": "Upload an invoice to begin.",
        "lines": "Line items",
        "description": "Description",
        "qty": "Qty",
        "unit": "Unit price",
        "line_total": "Line total",
        "number": "Invoice number",
        "date": "Date (YYYY-MM-DD)",
        "vendor": "Vendor",
        "tax_no": "Vendor tax / VAT number",
        "buyer": "Buyer",
        "currency": "Currency",
        "subtotal": "Subtotal",
        "tax": "Tax",
        "grand": "Grand total",
        "json": "Download JSON",
        "xlsx": "Download Excel",
        "add": "Add to batch",
        "batch": "Download batch Excel",
        "clear": "Clear batch",
        "added": "Added to the batch.",
        "clean": "The totals agree. Nothing is flagged for review.",
        "crash": "This file could not be read. Try another photo or PDF.",
        "text": "Text read from the file",
        "batch_count": "Invoices in the batch",
        "provider": "Reader",
        "source": "Text source",
    },
    "ar": {
        "title": "مراجعة الفاتورة",
        "intro": "ارفع صورة أو PDF بالعربية أو الإنجليزية. صحّح أي حقل، ثم صدّر النتيجة.",
        "upload": "ملف الفاتورة",
        "extract": "استخراج",
        "empty": "ارفع فاتورة للبدء.",
        "lines": "البنود",
        "description": "البيان",
        "qty": "الكمية",
        "unit": "سعر الوحدة",
        "line_total": "إجمالي البند",
        "number": "رقم الفاتورة",
        "date": "التاريخ (YYYY-MM-DD)",
        "vendor": "المورد",
        "tax_no": "الرقم الضريبي",
        "buyer": "العميل",
        "currency": "العملة",
        "subtotal": "المجموع الفرعي",
        "tax": "الضريبة",
        "grand": "الإجمالي",
        "json": "تنزيل JSON",
        "xlsx": "تنزيل Excel",
        "add": "إضافة إلى الدفعة",
        "batch": "تنزيل دفعة Excel",
        "clear": "مسح الدفعة",
        "added": "أُضيفت الفاتورة إلى الدفعة.",
        "clean": "الحسابات متسقة. لا توجد حقول معلّقة.",
        "crash": "تعذّر قراءة هذا الملف. جرّب صورة أو PDF آخر.",
        "text": "النص المقروء من الملف",
        "batch_count": "فواتير في الدفعة",
        "provider": "قارئ النص",
        "source": "مصدر النص",
    },
}


def main() -> None:
    st.set_page_config(page_title="Invoice review", layout="wide")
    st.markdown(
        """
        <style>
        .block-container { padding-top: 1.4rem; max-width: 1200px; }
        </style>
        """,
        unsafe_allow_html=True,
    )
    if "batch" not in st.session_state:
        st.session_state["batch"] = []

    language = st.sidebar.radio("Language / اللغة", ["English", "العربية"])
    copy = COPY["ar" if language == "العربية" else "en"]
    if language == "العربية":
        st.markdown("<style>.stApp { direction: rtl; }</style>", unsafe_allow_html=True)
    st.sidebar.metric(copy["batch_count"], len(st.session_state["batch"]))
    if st.session_state["batch"] and st.sidebar.button(copy["clear"]):
        st.session_state["batch"] = []
        st.rerun()

    st.title(copy["title"])
    st.write(copy["intro"])
    if message := st.session_state.get("form_error"):
        st.error(message)

    uploaded = st.file_uploader(copy["upload"], type=["png", "jpg", "jpeg", "pdf"])
    if st.button(copy["extract"], type="primary", disabled=uploaded is None):
        _run_extract(uploaded, copy)
        st.rerun()

    if "invoice" not in st.session_state:
        st.info(copy["empty"])
        return

    stored = InvoiceExtraction.model_validate(st.session_state["invoice"])
    preview, form = st.columns([1.05, 1], gap="large")
    with preview:
        st.image(st.session_state["preview"], width="stretch")
        st.caption(st.session_state.get("upload_name", ""))
        st.caption(f"{copy['provider']}: {stored.provider} · {copy['source']}: {stored.source}")
    with form:
        _header_fields(copy)

    st.subheader(copy["lines"])
    edited_rows = st.data_editor(
        st.session_state["line_rows"],
        num_rows="dynamic",
        width="stretch",
        key=f"lines_{st.session_state['form_id']}",
        column_config={
            "description": st.column_config.TextColumn(copy["description"], width="large"),
            "quantity": st.column_config.NumberColumn(copy["qty"], format="%.2f"),
            "unit_price": st.column_config.NumberColumn(copy["unit"], format="%.2f"),
            "line_total": st.column_config.NumberColumn(copy["line_total"], format="%.2f"),
        },
    )
    checked = build_invoice(
        _compose(edited_rows),
        provider=stored.provider or "review",
        source=stored.source or "review",
        source_text=stored.source_text,
        base_confidence=1.0,
    )
    notes = _notes(checked, copy)
    if notes:
        st.warning("\n\n".join(notes))
    else:
        st.success(copy["clean"])

    payload = json.dumps(checked.model_dump(mode="json"), ensure_ascii=False, indent=2)
    stem = os.path.splitext(st.session_state.get("upload_name") or "invoice")[0]
    left, middle, right = st.columns(3)
    left.download_button(copy["json"], payload, file_name=f"{stem}.json", mime="application/json")
    middle.download_button(
        copy["xlsx"],
        _workbook([checked]),
        file_name=f"{stem}.xlsx",
        mime=_XLSX,
    )
    if right.button(copy["add"]):
        st.session_state["batch"].append(checked.model_dump(mode="json"))
        st.success(copy["added"])

    if st.session_state["batch"]:
        batch = [InvoiceExtraction.model_validate(item) for item in st.session_state["batch"]]
        st.download_button(
            copy["batch"],
            _workbook(batch),
            file_name="invoices.xlsx",
            mime=_XLSX,
        )
    with st.expander(copy["text"]):
        st.text(stored.source_text or "")


def _run_extract(uploaded, copy: dict[str, str]) -> None:
    try:
        data = uploaded.getvalue()
        invoice = _extract(data, uploaded.name or "upload")
        preview = preview_png(data)
    except AppError as exc:
        st.session_state["form_error"] = exc.message
        return
    except Exception:
        st.session_state["form_error"] = copy["crash"]
        return
    st.session_state["form_error"] = None
    st.session_state["preview"] = preview
    st.session_state["upload_name"] = uploaded.name or "upload"
    st.session_state["invoice"] = invoice.model_dump(mode="json")
    st.session_state["form_id"] = st.session_state.get("form_id", 0) + 1
    st.session_state["w_invoice_number"] = invoice.invoice_number.value or ""
    st.session_state["w_date"] = (
        invoice.invoice_date.value.isoformat() if invoice.invoice_date.value else ""
    )
    st.session_state["w_vendor"] = invoice.vendor_name.value or ""
    st.session_state["w_tax_no"] = invoice.vendor_tax_number.value or ""
    st.session_state["w_buyer"] = invoice.buyer_name.value or ""
    st.session_state["w_currency"] = invoice.currency.value or ""
    st.session_state["w_subtotal"] = _num_text(invoice.subtotal.value)
    st.session_state["w_tax"] = _num_text(invoice.tax.value)
    st.session_state["w_grand"] = _num_text(invoice.grand_total.value)
    rows = [
        {
            "description": item.description.value or "",
            "quantity": item.quantity.value,
            "unit_price": item.unit_price.value,
            "line_total": item.line_total.value,
        }
        for item in invoice.line_items
    ]
    st.session_state["line_rows"] = rows or [
        {"description": "", "quantity": None, "unit_price": None, "line_total": None}
    ]


def _header_fields(copy: dict[str, str]) -> None:
    st.text_input(copy["number"], key="w_invoice_number")
    st.text_input(copy["date"], key="w_date")
    st.text_input(copy["vendor"], key="w_vendor")
    st.text_input(copy["tax_no"], key="w_tax_no")
    st.text_input(copy["buyer"], key="w_buyer")
    st.text_input(copy["currency"], key="w_currency")
    amount_cols = st.columns(3)
    amount_cols[0].text_input(copy["subtotal"], key="w_subtotal")
    amount_cols[1].text_input(copy["tax"], key="w_tax")
    amount_cols[2].text_input(copy["grand"], key="w_grand")


def _compose(edited_rows: object) -> RawInvoice:
    """Flat invoice from the form. Dates stay as typed so the builder can normalize them."""
    items = []
    for row in _as_rows(edited_rows):
        if _row_empty(row):
            continue
        items.append(
            RawLineItem(
                description=_blank(row.get("description")),
                quantity=_amount(row.get("quantity")),
                unit_price=_amount(row.get("unit_price")),
                line_total=_amount(row.get("line_total")),
            )
        )
    trusted = {
        "invoice_number": 1.0,
        "invoice_date": 1.0,
        "vendor_name": 1.0,
        "vendor_tax_number": 1.0,
        "buyer_name": 1.0,
        "currency": 1.0,
        "subtotal": 1.0,
        "tax": 1.0,
        "grand_total": 1.0,
        "line_items": 1.0,
    }
    return RawInvoice(
        invoice_number=_blank(st.session_state.get("w_invoice_number")),
        invoice_date=_blank(st.session_state.get("w_date")),
        vendor_name=_blank(st.session_state.get("w_vendor")),
        vendor_tax_number=_blank(st.session_state.get("w_tax_no")),
        buyer_name=_blank(st.session_state.get("w_buyer")),
        currency=_blank(st.session_state.get("w_currency")),
        line_items=items,
        subtotal=_amount(st.session_state.get("w_subtotal")),
        tax=_amount(st.session_state.get("w_tax")),
        grand_total=_amount(st.session_state.get("w_grand")),
        field_confidence=trusted,
    )


def _notes(invoice: InvoiceExtraction, copy: dict[str, str]) -> list[str]:
    notes = list(invoice.warnings)
    labeled = (
        (copy["number"], invoice.invoice_number),
        (copy["date"], invoice.invoice_date),
        (copy["vendor"], invoice.vendor_name),
        (copy["tax_no"], invoice.vendor_tax_number),
        (copy["buyer"], invoice.buyer_name),
        (copy["currency"], invoice.currency),
        (copy["subtotal"], invoice.subtotal),
        (copy["tax"], invoice.tax),
        (copy["grand"], invoice.grand_total),
    )
    for label, field in labeled:
        reason = field.review_reason
        if field.needs_review and reason and reason not in notes:
            notes.append(f"{label}: {reason}")
    return notes


def _extract(data: bytes, filename: str) -> InvoiceExtraction:
    base = os.getenv("INVOICE_API_URL", "").strip()
    if not base:
        return extract_bytes(data, filename)
    response = httpx.post(
        f"{base.rstrip('/')}/v1/extract",
        files={"file": (filename, data)},
        timeout=120,
    )
    return _raise_for_api(response)


def _workbook(invoices: list[InvoiceExtraction]) -> bytes:
    base = os.getenv("INVOICE_API_URL", "").strip()
    if not base:
        return invoices_to_xlsx(invoices)
    response = httpx.post(
        f"{base.rstrip('/')}/v1/export",
        json={"invoices": [invoice.model_dump(mode="json") for invoice in invoices]},
        timeout=60,
    )
    if response.status_code >= 400:
        _raise_for_api(response)
    return response.content


def _raise_for_api(response: httpx.Response) -> InvoiceExtraction:
    if response.status_code < 400:
        return InvoiceExtraction.model_validate(response.json())
    message = "The API rejected this file."
    code = "request_failed"
    try:
        body = response.json()
        error = body.get("error") or {}
        message = error.get("message") or message
        code = error.get("code") or code
    except (json.JSONDecodeError, ValueError):
        pass
    raise AppError(code, message, response.status_code)


def _as_rows(edited: object) -> list[dict]:
    if hasattr(edited, "to_dict"):
        return list(edited.to_dict(orient="records"))
    return [dict(row) for row in edited]


def _row_empty(row: dict) -> bool:
    description = str(row.get("description") or "").strip()
    numbers = (row.get("quantity"), row.get("unit_price"), row.get("line_total"))
    return not description and all(value is None or value == "" for value in numbers)


def _blank(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _amount(value: object) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        from invoice_extractor.numbers import parse_amount

        return parse_amount(value)


def _num_text(value: float | None) -> str:
    if value is None:
        return ""
    return f"{value:.2f}"


if __name__ == "__main__":
    main()
