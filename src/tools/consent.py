"""Citizens' explicit confirmation and withdrawal phrases."""

import re

APPROVAL = re.compile(
    r"\b(?:evet|onaylıyorum|onayla|gönder|tamam|yes|confirm|approve|go\s+ahead|submit\s+it)\b", re.I
)
REFUSAL = re.compile(
    r"\b(?:hayır|iptal|vazgeç\w*|gönderme\w*|onaylam[ıai]\w*|no|cancel|don['’]t|do\s+not|stop)\b", re.I
)


def explicitly_confirms(text):
    return bool(APPROVAL.search(text) and not REFUSAL.search(text))
