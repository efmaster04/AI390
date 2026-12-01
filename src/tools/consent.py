"""Citizens' explicit confirmation and withdrawal phrases."""

import re

_TURKISH_UPPERCASE = str.maketrans({"İ": "i", "I": "ı"})


def _normalize(text):
    return text.translate(_TURKISH_UPPERCASE).casefold()


class _RefusalPattern:
    # Döngü doğrudan search çağırdığı için metni burada da normalleştir.
    _pattern = re.compile(
        r"(?:^|[.!?\n])\s*(?:hayır(?=[^\S\n]*(?:[^\w\s]|\n|$))|"
        r"no(?=[^\S\n]*(?:[^\w\s]|\n|$)|\s+(?:thanks|thank\s+you)\b))|"
        r"\b(?:iptal\w*|vazgeç\w*|gönderme\w*|gönderilmesin|istemiyorum|onaylam[ıai]\w*|"
        r"cancel\w*|never\s*mind|(?:don['’]t|do\s+not)\s+(?:submit|send|confirm|open|file))\b",
        re.I,
    )

    def search(self, text):
        return self._pattern.search(_normalize(text))


REFUSAL = _RefusalPattern()
APPROVAL = re.compile(
    r"\b(?:evet|onaylıyorum|onaylıyoruz|onayla|onaylayın|onaylayınız|gönder|gönderin|"
    r"gönderebilirsiniz|tamam|olur|kabul|açın|yes|yep|yeah|confirm|confirmed|approve|approved|"
    r"go\s+ahead|submit|sounds\s+good|ok|okay)\b", re.I,
)
CHANGE_REQUEST = re.compile(
    r"\b(?:ama|ancak|fakat|değiştir\w*|düzelt\w*|güncelle\w*|sil\w*|kaldır\w*|yerine|olsun|"
    r"olmalı|yanlış|hatalı|sadece|yalnız|henüz|eğer|olursa|but|(?!(?<=\bno )changes\s+needed\b)change\w*|"
    r"changing|update\w*|edit\w*|remove\w*|replace\w*|instead|wrong|should\s+be|make\s+it|"
    r"not\s+yet|never|if|unless|correct\s+(?:the|it|my|this)|"
    r"fix\s+(?:the\s+)?(?:address|street|name|location|category|description|draft|it))\b", re.I,
)


def explicitly_confirms(text):
    normalized = " ".join(_normalize(text).split())
    return bool(APPROVAL.search(normalized) and not REFUSAL.search(text)
                and not CHANGE_REQUEST.search(normalized) and "?" not in text)
