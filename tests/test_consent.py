import pytest

from src.tools.consent import explicitly_confirms


@pytest.mark.parametrize("text", [
    "Evet, onaylıyorum.",
    "Taslağı onaylıyorum, kaydı açın.",
    "Benzer kayıtları gördüm, yine de bu taslağı onaylıyorum.",
    "Yes, I confirm the draft. Please submit it.",
    "Tamam gönder",
    "yes go ahead",
    "Yes, the address is right.",
    "Evet, bu metni tamamen onaylıyorum.",
])
def test_unqualified_approval(text):
    assert explicitly_confirms(text) is True


@pytest.mark.parametrize("text", [
    "Tamam ama önce sokak adını düzelt",
    "Evet fakat mahalle yanlış",
    "Yes, but change the street first",
    "Onaylıyorum, saat kaçta gelirler?",
    "confirm if the address is right",
    "onaylamıyorum",
    "don't confirm",
    "Vazgeçtim, göndermeyin.",
    "",
    "Merhaba",
])
def test_missing_or_qualified_approval(text):
    assert explicitly_confirms(text) is False


@pytest.mark.parametrize("marker", [
    "ama", "ancak", "fakat", "önce", "sonra", "değiştirin", "düzeltin", "ekleyin", "yanlış", "eksik",
    "olursa", "eğer", "but", "first", "after", "before", "change", "fix", "correct", "wrong", "add",
    "if", "unless", "instead",
])
def test_change_words_are_case_insensitive(marker):
    assert explicitly_confirms(f"Onaylıyorum, {marker.upper()}.") is False
