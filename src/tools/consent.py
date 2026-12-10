"""Citizens' explicit confirmation and withdrawal phrases."""

import re

_TURKISH_UPPERCASE = str.maketrans({"İ": "i", "I": "ı"})


def _normalize(text):
    return text.translate(_TURKISH_UPPERCASE).casefold()


# Olumsuz emir ve bildirme kipleri ("göndermeyin", "açmayın", "onaylamıyorum"); mastar ve isim-fiil
# ("onaylamak", "göndermeyi") olumsuz değildir.
_TR_STEMS = r"(?:gönder(?:il)?|onayla(?:n)?|aç(?:ıl)?|oluştur(?:ul)?|kaydet|kaydedil|ilet(?:il)?|yolla(?:n)?)"
_TR_NEGATIVE = (_TR_STEMS + r"(?:m[ae](?:y[ıi]n(?:[ıi]z)?|s[ıi]n|y[ae]ca\w*|z|m|y[ıi]z)?|m[ıiuü]yor\w*)\b")


class _RefusalPattern:
    # Döngü doğrudan search çağırdığı için metni burada da normalleştir.
    _pattern = re.compile(
        r"(?:^|[.!?\n])\s*no(?=[^\S\n]*(?:[^\w\s]|\n|$)|\s+(?:thanks|thank\s+you)\b)|"
        r"\b(?:hayır|olmaz|değil|iptal\w*|vazgeç\w*|istemiyorum|gerek\s+yok|" + _TR_NEGATIVE + r"|"
        r"cancel\w*|never\s*mind|no\s+thanks|"
        r"(?:don['’]t|do\s+not|not)\s+(?:want|need|submit|send|confirm|open|file|create))\b",
        re.I,
    )

    def search(self, text):
        return self._pattern.search(_normalize(text))


REFUSAL = _RefusalPattern()


class _ThirdPartyPattern:
    """Citizen wording that says a ticket or phone belongs to someone else.

    Only relational nouns and possessives that clearly point at another person; the bare
    "onun"/"onların" (also "its"/"their" for things) and "neighbourhood"/"mahalle" are left out.
    """
    _pattern = re.compile(
        # Türkçe: akraba, komşu ve tanıdık adları; "X adına" (ama "kendi adına" değil).
        r"\b(?:komşu\w*|annem\w*|babam\w*|eşim(?:in|e|i|le|den)?\b|kardeşim\w*|arkadaşım\w*|akrabam\w*|"
        r"yakınım(?!da|dan)\w*|oğlum\w*|kızım\w*|teyzem\w*|amcam\w*|dayım\w*|halam\w*|"
        r"ev\s+sahibim\w*|kiracım\w*|başkası\w*|"
        r"(?:onun|onların)\s+(?:kayd\w*|kayıt\w*|bildirim\w*|başvuru\w*|telefon\w*|numara\w*|hane\w*)|"
        r"(?!kendi\s)\w+\s+adına)\b|"
        # English: neighbour/neighbor but not neighbourhood; "my <relation>"; third-person possessives.
        r"\b(?:neighbou?r(?!hood)\w*|on\s+behalf\s+of|someone\s+else\w*|somebody\s+else\w*|another\s+person\w*|"
        r"my\s+(?:mother|father|mom|mum|dad|wife|husband|partner|friend|son|daughter|brother|sister|"
        r"relative|colleague|landlord|tenant|aunt|uncle|grandmother|grandfather|grandma|grandpa)|"
        r"(?:his|her|their)\s+(?:ticket|report|phone|number|record|reference)s?)\b",
        re.I,
    )

    def search(self, text):
        return self._pattern.search(_normalize(text))


# Bir kaydın başkasına ait olduğunu söyleyen ifadeler; kolayca genişletilebilsin diye burada.
THIRD_PARTY = _ThirdPartyPattern()

APPROVAL = re.compile(r"\b(?:evet|tamam|olur|yes|yep|yeah|okay|ok|sounds good)\b", re.I)
_EXPLICIT = re.compile(
    r"(?:(?:benzer kayıtları gördüm yine de )?(?:bu )?(?:taslağı |metni |kaydı |göndermeyi )?(?:tamamen )?"
    r"(?:onaylıyorum|onaylıyoruz|onaylayınız|onaylayın|onaylamak istiyorum|onayla|kabul ediyorum|"
    r"açın|gönderebilirsiniz|gönderebilirsin|gönderin|gönder)|"
    r"(?:i )?(?:confirm(?:ed)?|approv(?:e|ed)|submit|send)(?: it| this| (?:the|this) (?:ticket|draft))?|"
    r"(?:i )?file (?:it|this|(?:the|this) (?:ticket|draft))|"
    r"go ahead|kabul)", re.I,
)
# Tek başına onay sayılmayan ama açık bir onayla birlikte kalabilen sözler.
_COURTESY = re.compile(r"thank you|thanks|please|no problem|teşekkür ederim|teşekkürler|sağ ol|lütfen|"
                       r"(?:bilgiler |her şey )?doğru")


def _phrases(words):
    """Split the message into known phrases; None if any word is not part of one."""
    found, pos = [], 0
    while pos < len(words):
        for phrase in (_EXPLICIT, APPROVAL, _COURTESY):
            match = phrase.match(words, pos)
            if match and (match.end() == len(words) or words[match.end()] == " "):
                found.append(phrase)
                pos = match.end() + 1
                break
        else:
            return None
    return found


def explicitly_confirms(text):
    # Soru, alıntı ve tereddüt işaretlerini silmek anlamı tersine çevirebilir.
    hesitant = "…" in text or re.search(r"\.\s*\.", text)
    words = " ".join(re.sub(r"[,.!;]+", " ", _normalize(text)).split())
    phrases = _phrases(words) or []
    # Yalnızca onay sözleri ("ok", "Evet, tamam") ya da en az bir açık onay fiili.
    only_approval = bool(APPROVAL.search(words)) and set(phrases) == {APPROVAL}
    return bool(not REFUSAL.search(text) and "?" not in text and not hesitant
                and (_EXPLICIT in phrases or only_approval))
