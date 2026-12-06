"""Map printed currency words and symbols to ISO 4217 codes."""

from invoice_extractor.digits import normalize_digits

# Longer phrases first so "جنيه مصري" wins over "جنيه".
_ALIASES: tuple[tuple[str, str, float], ...] = (
    ("جنيه مصري", "EGP", 0.95),
    ("egyptian pound", "EGP", 0.95),
    ("دولار امريكي", "USD", 0.95),
    ("دولار أمريكي", "USD", 0.95),
    ("ريال سعودي", "SAR", 0.95),
    ("درهم اماراتي", "AED", 0.95),
    ("درهم إماراتي", "AED", 0.95),
    ("ج.م.", "EGP", 0.9),
    ("ج.م", "EGP", 0.9),
    ("جنيه", "EGP", 0.9),
    ("egp", "EGP", 0.95),
    ("usd", "USD", 0.95),
    ("دولار", "USD", 0.85),
    ("sar", "SAR", 0.95),
    ("ر.س", "SAR", 0.9),
    ("ريال", "SAR", 0.6),
    ("aed", "AED", 0.95),
    ("د.إ", "AED", 0.9),
    ("درهم", "AED", 0.6),
    ("eur", "EUR", 0.95),
    ("يورو", "EUR", 0.9),
    ("gbp", "GBP", 0.95),
    ("$", "USD", 0.55),
    ("€", "EUR", 0.9),
    ("£", "GBP", 0.9),
)


def normalize_currency(value: object) -> tuple[str | None, float]:
    """Return (ISO code, confidence). Unknown text returns (None, 0).

    A bare "ريال" or "درهم" is ambiguous across countries, so confidence is low
    and the caller flags the field for review.
    """
    if value is None:
        return None, 0.0
    text = normalize_digits(str(value)).strip()
    if not text:
        return None, 0.0
    folded = text.lower()
    for alias, code, confidence in _ALIASES:
        if folded == alias.lower():
            return code, confidence
    for alias, code, confidence in _ALIASES:
        if alias.lower() in folded:
            return code, min(confidence, 0.85)
    if len(text) == 3 and text.isalpha():
        return text.upper(), 0.55
    return None, 0.0
