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

# Kısa bir yanıt tek başına onay olabilir. Nezaketle birleşirse açık bir işlem fiili gerekir.
APPROVAL = re.compile(r"\b(?:evet|tamam|olur|yes|yep|yeah|okay|ok|sounds good)\b", re.I)
_EXPLICIT = re.compile(
    r"(?:(?:benzer kayıtları gördüm yine de )?(?:bu )?(?:taslağı |metni )?(?:tamamen )?"
    r"(?:onaylıyorum|onaylıyoruz|onaylayınız|onaylayın|onayla|kabul ediyorum)|"
    r"(?:kaydı )?(?:açın|gönderebilirsiniz|gönderin|gönder)|"
    r"(?:i )?(?:confirm(?:ed)?|approv(?:e|ed)|submit|send|file)(?: it| (?:the|this) (?:ticket|draft))?|"
    r"go ahead|kabul)", re.I,
)
_COURTESY = re.compile(r"thank you|thanks|please|no problem|teşekkür ederim|teşekkürler|sağ ol|lütfen")


def _explicit_message(words):
    explicit = False
    pos = 0
    while pos < len(words):
        for phrase in (_EXPLICIT, APPROVAL, _COURTESY):
            match = phrase.match(words, pos)
            if match and (match.end() == len(words) or words[match.end()] == " "):
                explicit |= phrase is _EXPLICIT
                pos = match.end() + 1
                break
        else:
            return False
    return explicit


def explicitly_confirms(text):
    # Soru, alıntı ve tereddüt işaretlerini silmek anlamı tersine çevirebilir.
    words = " ".join(re.sub(r"[,.!;]+", " ", _normalize(text)).split())
    short = APPROVAL.search(words)
    return (not REFUSAL.search(text) and "?" not in text and "..." not in text
            and (bool(short and short.group() == words) or _explicit_message(words)))
