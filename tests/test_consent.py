import pytest

from src.tools.consent import REFUSAL, explicitly_confirms


@pytest.mark.parametrize("text", [
    "Evet, onaylıyorum.",
    "Taslağı onaylıyorum, kaydı açın.",
    "Benzer kayıtları gördüm, yine de bu taslağı onaylıyorum.",
    "Yes, I confirm the draft. Please submit it.",
    "Tamam gönder",
    "Yes, please submit it.",
    "Tamam, gönderin.",
    "ok",
    "Onaylıyorum, teşekkürler",
    "yes go ahead",
    "No problem, go ahead",
    "Gönderin",
    "Onaylayın",
    "Olur",
    "Please submit",
    "ONAYLIYORUM",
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
    "Onaylıyorum. Adresi Çam Sokak olarak güncelleyin.",
    "Yes, confirm; changing street",
    "No changes needed, confirm. Edit the address.",
    "I never said yes.",
    "Evet, henüz gönderilmesin.",
    "İPTAL, onaylıyorum.",
    "HAYIR. Onaylıyorum.",
    "",
    "Merhaba",
    "Do not create it, ok.",
    "Yes, I do not want a ticket.",
    "Wait, let me think, okay.",
    "Okay, thanks.",
    "Tamam, park saatleri nedir",
    "Tamam teşekkürler",
    "Evet, biraz bekleyin.",
    "Yes, I might approve tomorrow.",
    "No changes needed, confirm",
    "No  changes needed, confirm",
    "Don't worry, yes confirm",
    "Yes, that is correct",
    "Evet, eksik yok, onaylıyorum",
    "Yes, the address is right.",
])
def test_missing_or_qualified_approval(text):
    assert explicitly_confirms(text) is False


@pytest.mark.parametrize("marker", [
    "ama", "ancak", "fakat", "değiştirin", "düzeltin", "yanlış", "silin", "güncelleyin",
    "olursa", "eğer", "but", "change", "fix the address", "correct the street", "wrong",
    "if", "unless", "instead",
])
def test_change_words_are_case_insensitive(marker):
    assert explicitly_confirms(f"Onaylıyorum, {marker.upper()}.") is False


@pytest.mark.parametrize("message,expected", [
    ("Vazgeçtim, göndermeyin.", True), ("Hayır.", True), ("No, thanks", True),
    ("iptal edin", True), ("don't submit it", True), ("never mind", True),
    ("İPTAL", True), ("HAYIR", True), ("I reviewed it. No thank you", True),
    ("No problem, go ahead", False), ("No changes needed, confirm", False),
    ("Don't worry, yes confirm", False), ("Evet, onaylıyorum.", False),
    ("Please stop the noise report from being delayed, yes confirm", False),
])
def test_refusal_used_by_agent_loop(message, expected):
    assert bool(REFUSAL.search(message)) is expected
