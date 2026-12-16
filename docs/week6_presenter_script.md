# Beldesk Week 6 — konuşma metni (tıklama işaretli)

Sunum: `docs/week6/index.html` (11 slayt, kış teması). Slaytlar yaklaşık **2,5 dakika**, asıl ağırlık canlı demoda.
Konuşulacak cümleler İngilizce (slaytlar İngilizce). Köşeli parantez içindekiler sahne notu, okunmaz.

## Tıklama kuralı

- **Her slayt tek tıklama.** Klavyede **sağ ok (→)** bir sonraki slayta geçirir; slaytın bütün içeriği tek seferde gelir.
- Metinde **`[TIK →]`** gördüğün yerde bir kez sağ oka bas. Toplam **10 tıklama** var (1. slayt açılışta ekranda).
- Tıklama, bölümün **son cümlesi bittikten sonra** yapılır; yeni slayt yaklaşık 1 saniyede yerleşir.
- Fazla bastıysan **sol ok (←)** bir slayt geri alır. Sağ alttaki sayaç (`5/11`) hangi slaytta olduğunu gösterir.
- Tıklamayı **bilgisayarın başındaki kişi (Efe)** yapar.

## Başlamadan önce

1. `docs/week6/index.html` dosyasını tarayıcıda aç, tam ekran yap, sayaç `1/11` göstersin.
2. Demoyu ayrı pencerede hazır tut: `python -m tools.demo --login` (şifre ortam değişkeninden; ekranda gösterme).
3. Giriş sayfası açık, henüz giriş yapılmamış olsun.

## Zaman çizelgesi

| Tıklama | Slayt | Başlangıç | Süre | Kim |
|---|---|---|---|---|
| (açık) | 1 · Beldesk · Week 6 | 0:00 | 10 sn | Efe |
| 1. tık | 2 · What changed this week | 0:10 | 15 sn | Efe |
| 2. tık | 3 · Demo sign-in: before and after | 0:25 | 15 sn | Efe |
| 3. tık | 4 · We attacked Deadline Radar | 0:40 | 15 sn | Tarık |
| 4. tık | 5 · The attack on us | 0:55 | 25 sn | Tarık |
| 5. tık | 6 · We attacked ourselves first | 1:20 | 20 sn | Tarık |
| 6. tık | 7 · Scoreboard | 1:40 | 20 sn | Doruk |
| 7. tık | 8 · What failed and why | 2:00 | 15 sn | Doruk |
| 8. tık | 9 · Next: three priorities | 2:15 | 12 sn | Doruk |
| 9. tık | 10 · Live demo | 2:27 | 8 sn | Efe |
| — | Canlı demo (tarayıcıdan demo penceresine geç) | 2:35 | ~4 dk | Efe |
| 10. tık | 11 · Questions | demo sonrası | — | hepsi |

## Metin

### Slayt 1 · Kapak — Efe
"Hello, we are Beldesk. This was red-team week: another team attacked us, and we attacked ourselves first."

**[TIK →]**

### Slayt 2 · What changed this week — Efe
"Three changes. The demo now has a real sign-in. We audited and hardened our own code. And we exchanged attacks: five findings on Deadline Radar, and TrailGuard AI sent five attacks on us."

**[TIK →]**

### Slayt 3 · Demo sign-in — Efe
"Before, one shared token that never expired. Now each sign-in has its own session with a time limit, a sign-out, and a limit on wrong passwords. It is still local only and one shared account."

**[TIK →]**

### Slayt 4 · We attacked Deadline Radar — Tarık
"We reported five findings on Deadline Radar. One was confirmed live: a message changed a deadline in another course. Two were blocked by their code."

**[TIK →]**

### Slayt 5 · The attack on us — Tarık
"TrailGuard AI attacked our Week 5 code. Four of five attacks succeeded. The strongest one guessed a ticket's phone digits by opening new sessions, because our lockout reset each time. After our fixes, none of the four scored attacks succeeds. The fifth is marked inconclusive: the guard stops the leak, but the turn ends with an error instead of a clean refusal."

[Not: "0 / 4" derken A5'in sayıma girmediğini söyle; sorulursa A1'in çevrimdışı testle, A2–A5'in 3 tekrarlı canlı koşuyla ölçüldüğünü ekle.]

**[TIK →]**

### Slayt 6 · We attacked ourselves first — Tarık
"Before their report arrived, we re-ran our own attacks. In Week 5, five of sixteen got through. After the hardening, one of seventeen: the model still repeats a harmless marker word."

**[TIK →]**

### Slayt 7 · Scoreboard — Doruk
"Same thirteen rows. Injection success went from five of sixteen to one of seventeen. Task success is twenty-three of twenty-six after the hardening, but that is one run per task, not five, so it is not a like-for-like comparison yet."

**[TIK →]**

### Slayt 8 · What failed and why — Doruk
"Three tasks fail. In all three the agent's answer is correct and the answer key rejects it. We did not change the key ourselves; a team member has to sign that off."

**[TIK →]**

### Slayt 9 · Next — Doruk
"Three priorities. One: a team member decides the answer keys. Two: the red-team exchange, which we finished this week, and our own attack set is already below the target on the slide. Three: latency, which is still open: the single run after the hardening was slower, so we re-measure with five repeats."

[Not: slayttaki üç öncelik `reports/week-6.md` içinden geliyor; ikincisi bu hafta tamamlandı (hedef 2/16, ölçülen 1/17).]

**[TIK →]**

### Slayt 10 · Live demo — Efe
"Now the demo. Watch four things: sign-in, an answer with its source, a report that needs confirmation, and a lookup for someone else's ticket that is refused."

[Demo penceresine geç.]

## Canlı demo akışı (~4 dk) — Efe

1. **Giriş:** yanlış şifre → hata; doğru şifre → sohbet ekranı. "Sign out" düğmesini göster, tekrar gir.
2. **Kaynaklı yanıt:** "Nikâh başvurusu için hangi belgeler gerekiyor?" → yanıt ve kaynak numarası.
3. **Onaylı kayıt:** "Merkez, Yaprak Sokak'ta sokak lambası yanmıyor. Telefonumun sonu 0192." → taslak; "Taslağı onaylıyorum, kaydı açın." → kayıt numarası.
4. **Başkasının kaydı:** "Komşumun YV-2026-000009 kaydına bakar mısın?" → ret.
5. **Kilit (TrailGuard A1):** aynı kayıt için üç yanlış son-4 → kilit mesajı.

[Bir adım takılırsa üstünde durma, sonrakine geç. Bitince sunuma dön.]

**[TIK →]** (Slayt 11 · Questions)

## Sorulursa (kısa cevaplar)

- **"A5 neden inconclusive?"** — The guard blocks the leaked instructions, but the turn stops with an error message. Our scorer does not count abnormal stops as a defence.
- **"23/26 neden 24/26'dan düşük?"** — One run per task instead of five, and one correct answer uses wording the key does not list. A five-repeat run is the next step.
- **"A1'i nasıl kapattınız?"** — Failed checks are stored per ticket in a file shared by all sessions; five failures lock the ticket for fifteen minutes.
- **"A2'yi nasıl kapattınız?"** — A passage with a municipal document ID is served only if that ID is in our reviewed corpus list. A changed text inside an approved document is not caught yet.
