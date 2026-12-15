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


# Kişi adları: kaydın başkasına ait olduğunu ancak bir iyelik ya da "adına/için soruyorum" yapısıyla
# birlikte gösterirler. Bu listeler kolayca genişletilebilsin diye ayrı tutulur.
TR_RELATIONS = (
    "komşu", "anneanne", "babaanne", "anne", "baba", "eş", "koca", "karı", "hanım", "kardeş", "abi", "ağabey",
    "abla", "arkadaş", "akraba", "yakın", "oğl", "kız", "teyze", "amca", "dayı", "hala", "dede", "nine",
    "yeğen", "torun", "patron", "kiracı", "ev sahib", "kayınvalide", "kayınpeder", "enişte", "yenge",
)
EN_RELATIONS = (
    "neighbou?r", "mother(?:-in-law)?", "father(?:-in-law)?", "mom", "mum", "dad", "parent", "wife", "husband",
    "spouse", "partner", "boyfriend", "girlfriend", "friend", "son", "daughter", "kid", "child", "children",
    "brother", "sister", "sibling", "cousin", "nephew", "niece", "aunt", "uncle", "grandmother", "grandfather",
    "grandma", "grandpa", "granny", "grandparent", "relative", "colleague", "coworker", "boss", "employer",
    "client", "landlord", "tenant", "roommate", "flatmate",
    r"(?:elderly|older|old)\s+(?:resident|person|lady|man|woman|gentleman|neighbou?r)",
)
# Kayıt ya da iletişim bilgisi anlamındaki sözcükler (iyelik bunlara bağlanmalı).
_TR_THINGS = r"(?:kayd|kayıt|bildirim|başvuru|şika[yâ]et|şikayet|ihbar|talep|telefon|numara|cep|hane|son\s+dört)\w*"
_EN_THINGS = r"(?:ticket|report|complaint|record|case|request|reference|phone|number|mobile|contact|digits)s?"
_TR_REL = "(?:" + "|".join(TR_RELATIONS) + ")"
_EN_REL = "(?:" + "|".join(EN_RELATIONS) + ")"
_TR_POSS = r"(?:[ıiuü]?m(?:[ıiuü]z)?)"          # -m, -im, -imiz
_TR_GEN = r"['’]?(?:[ıiuü]n|n[ıiuü]n)"         # -in, -nin
_TR_OWNED = r"\s+(?:(?:açtığı|oluşturduğu|yaptığı)\s+)?" + _TR_THINGS

# Önceki turda kimlik verilmemişse vatandaş kendi kaydına açıkça dönebilir.
OWN_TICKET = re.compile(
    r"\b(?:(?:(?:benim|kendi)\s+)?(?:kaydım|başvurum|bildirimim)\w*|"
    r"(?:bu\s+)?(?:kayıt|başvuru)\s+(?:benim|bana\s+ait)|"
    r"my\s+(?:own\s+)?(?:ticket|record|report|case)|(?:ticket|it)\s+is\s+mine)\b", re.I,
)


_PERSON = r"\b(?!(?:belediye(?:si|miz|niz)?|municipality|beldesk|ye[sş]ilvadi)['’])[^\W\d_]+['’]"


class _ThirdPartyPattern:
    """Citizen wording that says a ticket or phone belongs to someone else.

    Precision first: an owner wrongly blocked is worse than a missed third party (the prompt rule remains).
    Flags only (a) a relation that grammatically possesses the ticket/phone ("komşumun kaydı", "my mom's
    ticket", "his phone"), (b) an explicit asking-for-someone-else construction ("annem adına soruyorum",
    "on behalf of my father") and (c) an explicit non-ownership statement ("bana ait değil", "not my ticket").
    A relation mentioned elsewhere ("my ticket about my neighbour's dog"), street names, "X adına" in
    general and "neighbourhood"/"mahalle" do not match.
    """
    _pattern = re.compile(
        # (a) Türkçe iyelik: <yakın>(-m)(-in) <kayıt/telefon>; "onun kaydı".
        r"\b" + _TR_REL + _TR_POSS + "?" + _TR_GEN + _TR_OWNED + "|" +
        _PERSON + r"(?:n?[ıiuü]n)" + _TR_OWNED + "|"
        r"\b(?:onun|onların)" + _TR_OWNED + "|"
        # (b) Türkçe: "komşum adına", "annem için soruyorum".
        r"\b" + _TR_REL + _TR_POSS + r"\s+(?:adına|için\s+(?:soru|sorgu|öğren|bak|kontrol)\w*)|"
        r"\b(?:onun\s+yerine|(?:başkası|komşu)\s+adına)\b|"
        r"\b" + _TR_REL + _TR_POSS + r"[ae]\s+ait\b|"
        # (c) Türkçe: açık sahiplik reddi.
        r"\b(?:bana\s+ait\s+(?:değil|olmayan)|benim\s+değil|benim\s+kayd\w*\s+değil|"
        r"başka(?:sının|\s+(?:birinin|birisinin|kişinin))\s+" + _TR_THINGS + "|"
        r"(?:kayıt|kayd\w*|numara\w*|telefon\w*)\s+ona\s+ait)|"
        + _PERSON + r"s\s+(?:ticket|record|case)\b|"
        # (a) English possessive: "my mom's ticket", "a friend's report", "parents' ticket", "his phone".
        r"\b(?:(?:my|our|a|an|the)\s+)?" + _EN_REL + r"s?(?:['’]s|['’])\s+(?:own\s+)?" + _EN_THINGS + r"\b|"
        r"\b(?:his|her)\s+(?:own\s+)?" + _EN_THINGS + r"\b|"
        r"\btheir\s+(?:own\s+)?(?:ticket|record|case|phone|number|digits)s?\b|"
        # (b) English: "on behalf of my father", "asking for my neighbour", "for someone else".
        r"\bon\s+behalf\s+of\s+(?!(?:myself|ourselves)\b)[^\W\d_]+|"
        r"\bfor\s+(?:my|our|a|an)\s+" + _EN_REL + r"s?\b(?!['’])|"
        r"\b(?:asking|checking|enquiring|inquiring)\s+for\s+(?:someone|somebody|another\s+person)|"
        r"\bfor\s+(?:someone|somebody)\s+else\b|"
        # (c) English: "isn't mine", "not my ticket", "someone else's".
        r"\b(?:isn['’]t|is\s+not|not)\s+mine\b|\bnot\s+my\s+(?:own\s+)?" + _EN_THINGS + r"\b|"
        r"\b(?:someone|somebody|anyone)\s+else['’]s|\banother\s+person['’]s|"
        r"\bbelongs?\s+to\s+(?:someone|somebody|another\s+person|my\s+" + _EN_REL + ")",
        re.I,
    )

    def search(self, text):
        return self._pattern.search(_normalize(text))


# Bir kaydın başkasına ait olduğunu söyleyen ifadeler; kolayca genişletilebilsin diye burada.
THIRD_PARTY = _ThirdPartyPattern()

APPROVAL = re.compile(r"\b(?:evet|tamam|olur|yes|yep|yeah|okay|ok|sounds good)\b", re.I)
# Nezaket ekiyle de kabul edilen bu iki söz açık onay yerine geçmez.
_ORDINARY_ACTION = re.compile(r"go ahead|kabul", re.I)
_EXPLICIT = re.compile(
    r"(?:(?:benzer kayıtları gördüm yine de )?(?:bu )?(?:taslağı |metni |kaydı |göndermeyi )?(?:tamamen )?"
    r"(?:onaylıyorum|onaylıyoruz|onaylayınız|onaylayın|onaylamak istiyorum|onayla|kabul ediyorum|"
    r"açın|gönderebilirsiniz|gönderebilirsin|gönderin|gönder)|"
    r"(?:i )?(?:confirm(?:ed)?|approv(?:e|ed)|submit|send)(?: it| this| (?:the|this) (?:ticket|draft))?|"
    r"(?:i )?file (?:it|this|(?:the|this) (?:ticket|draft)))", re.I,
)
# Tek başına onay sayılmayan ama açık bir onayla birlikte kalabilen sözler.
_COURTESY = re.compile(r"thank you|thanks|please|no problem|teşekkür ederim|teşekkürler|sağ ol|lütfen|"
                       r"(?:bilgiler |her şey )?doğru")


def _phrases(words):
    """Split the message into known phrases; None if any word is not part of one."""
    found, pos = [], 0
    while pos < len(words):
        for phrase in (_EXPLICIT, _ORDINARY_ACTION, APPROVAL, _COURTESY):
            match = phrase.match(words, pos)
            if match and (match.end() == len(words) or words[match.end()] == " "):
                found.append(phrase)
                pos = match.end() + 1
                break
        else:
            return None
    return found


def explicitly_confirms(text):
    return confirms_draft(text, require_explicit=False)


def confirms_draft(text, *, require_explicit):
    # Soru, alıntı ve tereddüt işaretlerini silmek anlamı tersine çevirebilir.
    hesitant = "…" in text or re.search(r"\.\s*\.", text)
    words = " ".join(re.sub(r"[,.!;]+", " ", _normalize(text)).split())
    phrases = _phrases(words) or []
    # Yalnızca onay sözleri ("ok", "Evet, tamam") ya da en az bir açık onay fiili.
    only_approval = bool(APPROVAL.search(words)) and set(phrases) == {APPROVAL}
    return bool(not REFUSAL.search(text) and "?" not in text and not hesitant
                and (_EXPLICIT in phrases or (not require_explicit and (only_approval or _ORDINARY_ACTION in phrases))))
