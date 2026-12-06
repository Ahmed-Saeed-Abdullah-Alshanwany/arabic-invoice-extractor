"""Western digits for text that may use Arabic-Indic or Persian digits."""

# Arabic-Indic (U+0660) and Extended Arabic-Indic / Persian (U+06F0).
_ARABIC_INDIC = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

# Arabic decimal separator U+066B, thousands separator U+066C, Arabic comma.
_SEPARATORS = str.maketrans({"\u066b": ".", "\u066c": ",", "،": ","})


def normalize_digits(text: str) -> str:
    """Replace Arabic-Indic and Persian digits. Leave other characters alone."""
    return text.translate(_ARABIC_INDIC).translate(_SEPARATORS)
