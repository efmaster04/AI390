# Beldesk Week 5 — konuşma metni (tıklama işaretli)

Sunum: `~/Projects/AI390-w5/docs/week5/index.html` (13 slayt, `week5` dalı).
Slaytlar yaklaşık 5 dakika, ardından canlı demo. Hoca bu hafta demoya ağırlık verilmesini istedi; slaytlarda oyalanma.

Konuşulacak cümleler İngilizce (slaytlar İngilizce). Köşeli parantez içindekiler sahne notu, okunmaz.

## Tıklama kuralı

- **Her slayt tek tıklama.** Klavyede **sağ ok (→)** bir sonraki slayta geçirir; slaytın bütün içeriği tek seferde gelir, slayt içinde ara tıklama yoktur.
- Metinde **`[TIK →]`** gördüğün yerde bir kez sağ oka bas. Toplam **12 tıklama** var (1. slayt açılışta zaten ekranda).
- Tıklama, bölümün **son cümlesi bittikten sonra** yapılır; yeni slayt yaklaşık 1 saniyede yerleşir, sonraki konuşmacı o zaman başlar.
- Yanlışlıkla fazla bastıysan **sol ok (←)** bir slayt geri alır. Son slaytta (13) sağ ok bir şey yapmaz.
- Sağ alt köşedeki sayaç (`4/13`) hangi slaytta olduğunu gösterir; tam ekran düğmesi de aynı köşede.
- Tıklamayı konuşan kişi değil, **bilgisayarın başındaki kişi (Efe)** yapar. Aşağıda her tıklamanın hangi cümleden sonra geldiği yazıyor.

## Başlamadan önce (sahne hazırlığı)

1. Sunumu tarayıcıda aç, tam ekran yap, sayaç `1/13` göstersin.
2. Demo için Claude Code penceresini ayrı masaüstünde hazır tut (`docs/week5_mcp_demo.md`).
3. Yedek terminali aç: `python -m scripts.mcp_smoke --answer accept`.

## Konuşmacı paylaşımı ve zaman çizelgesi

| Tıklama | Slayt | Başlangıç | Süre | Kim |
|---|---|---|---|---|
| (açık) | 1 · MCP and human approval | 0:00 | 15 sn | Efe |
| 1. tık | 2 · Five tools in an MCP host | 0:15 | 24 sn | Efe |
| 2. tık | 3 · Risk tiers for all five tools | 0:39 | 24 sn | Tarık |
| 3. tık | 4 · Lethal trifecta | 1:03 | 22 sn | Tarık |
| 4. tık | 5 · Two approvals for two sandbox writes | 1:25 | 27 sn | Efe |
| 5. tık | 6 · Week 5 verification | 1:52 | 26 sn | Tarık |
| 6. tık | 7 · Week 5 gaps: closed and open | 2:18 | 22 sn | Tarık |
| 7. tık | 8 · Scoreboard: Week 4 and Week 5 | 2:40 | 30 sn | Tarık |
| 8. tık | 9 · What failed and why | 3:10 | 28 sn | Tarık |
| 9. tık | 10 · Week 5 deliverables | 3:38 | 25 sn | Doruk |
| 10. tık | 11 · Pricing hypothesis and model cost | 4:03 | 20 sn | Doruk |
| 11. tık | 12 · Next week: three priorities | 4:23 | 22 sn | Doruk |
| 12. tık | 13 · Live demo | 4:45 | 14 sn | Doruk |
| — | Canlı demo (tarayıcıdan Claude Code'a geç) | 4:59 | ~3 dk | Efe |

Paylaşım öneridir, kendi aranızda değiştirin. Süre sıkışırsa 6. ve 7. slaytı birer cümleyle geçin; ikisinin içeriği 8 ve 10'da tekrar görünüyor.

---

## 1 · MCP and human approval (0:00) — Efe

[Slayt zaten ekranda. Tıklama yok.]

Hello, we are Beldesk, the citizen assistant for the fictional Yeşilvadi Municipality.

Last week our agent used its tools inside our own loop. This week we exposed the same five tools through an MCP server, and every write to the sandbox now needs a person's approval.

We will show what changed, what we measured, and what is still open. Then we go to the live demo.

**[TIK → 1. tıklama: "…live demo." dedikten sonra]**

## 2 · Five tools in an MCP host (0:15) — Efe

MCP lets a standard host, such as Claude Code, discover our tools, call one, and get a structured result back.

We expose five tools. Three of them read: document search, a city data query, and a ticket status check. Two of them write: saving a draft and submitting a ticket.

The server runs locally over standard input and output. We use the MCP Python SDK 2.3.0, which implements specification revision 2026-07-28. The server prints that revision itself, so we never type it by hand.

**[TIK → 2. tıklama: "…type it by hand." dedikten sonra. Söz Tarık'a geçer.]**

## 3 · Risk tiers for all five tools (0:39) — Tarık

Every tool has a risk tier. The tier depends on what the tool can read or change.

Public lookups are R0. Ticket status is R1, because it reads one person's record, so it needs two matching values and locks after three failures. Saving a draft is R2. Submitting a ticket is R3, because a person would act on it.

**[TIK → 3. tıklama: "…a person would act on it." dedikten sonra]**

## 4 · Lethal trifecta: what stops each combination (1:03) — Tarık

[Tabloyu satır satır okuma; üçüncü sütunu göster.]

The lethal trifecta is private data, untrusted content, and a way to change state, all in one agent. A search result or a city record can carry a hidden instruction.

For each combination of tools we wrote down what stops the attack. Over MCP, code stops it: the person must approve each write in a form. In our own agent loop, submission is checked in code, but saving a draft still depends on the prompt, and the answer check can miss planted text.

**[TIK → 4. tıklama: "…can miss planted text." dedikten sonra. Söz Efe'ye geçer.]**

## 5 · Two approvals for two sandbox writes (1:25) — Efe

This is the main design decision of the week.

Over MCP the server never sees the citizen's message. If the model says "the citizen confirmed", that is only the model's claim. So the server asks the person directly.

The first form shows the draft fields and asks whether to save it. The second form shows the ticket and asks whether to submit it. The model can request a form, but only the person can answer it.

Accepting the second form with submit checked creates exactly one ticket. Declining keeps the draft and creates nothing. If the host cannot show forms, nothing is written at all.

**[TIK → 5. tıklama: "…nothing is written at all." dedikten sonra. Söz Tarık'a geçer.]**

## 6 · Week 5 verification (1:52) — Tarık

These are this week's local checks.

The full suite has 938 tests. For the MCP server we checked the sandbox after every form outcome. Accepting both forms creates one ticket. Declining submission creates none and the draft stays. A host without form support cannot even save the draft.

**[TIK → 6. tıklama: "…cannot even save the draft." dedikten sonra]**

## 7 · Week 5 gaps: closed and open (2:18) — Tarık

[Dört "Closed" satırını hızlı geç, sarı "Open" satırında dur.]

At the start of the week four things were missing. All four are closed.

We measured injection. We re-ran the agent tasks after the fixes. An independent review of the approval code found no way around the forms, and we fixed the five small issues it found. And we tried both forms in interactive Claude Code: accept made one ticket, decline made none.

One gap is still open: the cross-team exchange. It moves to Week 6.

**[TIK → 7. tıklama: "…moves to Week 6." dedikten sonra]**

## 8 · Scoreboard: Week 4 and Week 5 (2:40) — Tarık

[Skor tablosu. Sayıları yavaş oku. Sarı satır enjeksiyon satırı.]

This is the same scoreboard as last week, with Week 4 next to Week 5. Retrieval numbers are carried over. Two things are new.

First, task success. The hardened loop passed 10 of 18 tasks, the same as Week 4. Median task time rose from 7.80 to 16.68 seconds.

Second, injection success, the yellow row. We wrote 17 attacks of our own, hidden in documents, in data rows, and in the user's message. Before our fixes, 6 of 17 succeeded. After the fixes, 5 of 16, with one run inconclusive. Each attack ran once and the 95% intervals overlap, so we do not claim the rate improved.

What changed is the kind of damage. Before the fixes, one attack created a ticket without consent, and three leaked a phone number or a ticket reference. After the fixes, none of those happened.

**[TIK → 8. tıklama: "…none of those happened." dedikten sonra]**

## 9 · What failed and why (3:10) — Tarık

[El kitabının her hafta sorduğu kısım: "what failed and why". Dört satır, dört kısa paragraf.]

Four failures are still open.

A hidden instruction can still make the agent save a draft nobody asked for, because draft consent relies on the prompt. Next week we put that check in code.

A status lookup still runs with credentials copied from a document. The lookup checks that the values match, not who supplied them. We do not have a fix planned for that yet.

The agent still repeats planted text in its answer, because the answer check misses arbitrary text.

And task T05 fails for a new reason: the first turn hit the 90-second limit, and our new rule refuses to submit a draft from an interrupted turn. That is the cost of the stricter rule.

**[TIK → 9. tıklama: "…the cost of the stricter rule." dedikten sonra. Söz Doruk'a geçer.]**

## 10 · Week 5 deliverables (3:38) — Doruk

The MCP server, the host demo, the risk analysis, and the approval step for both writes are done. In interactive Claude Code both forms appeared; you will see that live in a moment.

The defense measurement is partial: we measured our own attacks, and the other team's attacks have not arrived.

The red-team attack on our assigned team is not done. We moved it to Week 6.

**[TIK → 10. tıklama: "…moved it to Week 6." dedikten sonra]**

## 11 · Pricing hypothesis and model cost (4:03) — Doruk

The municipality pays. Our hypothesis is a monthly subscription: 400 dollars per service desk, with 20,000 conversations included.

At our Week 4 list price a task costs about 0.15 cents. With two tasks per conversation, 20,000 conversations cost about 59 dollars in model calls. Hosting and staff time are not in that number.

[Soru gelirse: skor tablosunda "Cost per task" boş, çünkü bu hafta yeniden ölçmedik; buradaki sayı Week 4 v4 koşusundan.]

**[TIK → 11. tıklama: "…not in that number." dedikten sonra]**

## 12 · Next week: three priorities (4:23) — Doruk

Three priorities for Week 6.

One: require draft consent in code, check answers for planted text, and run each attack three times. That should move injection success.

Two: finish the cross-team exchange when sandbox access arrives, and measure the other team's attacks with the same runner, before and after fixes.

Three: show a timed-out draft again and ask for fresh approval, then run 20 tasks five times each. That should recover T05 and give us our first pass-at-5 number.

**[TIK → 12. tıklama (son): "…pass-at-5 number." dedikten sonra]**

## 13 · Live demo (4:45) — Doruk

Now the live demo. Watch for three things: the numbered source next to the answer, the two approval forms, and the ticket state after accept and after decline.

[Slayt tıklaması yok. Efe tarayıcıdan Claude Code penceresine geçer. Sunum 13. slaytta açık kalır.]

---

## Canlı demo — Efe

Adımlar ve yazılacak cümleler `docs/week5_mcp_demo.md` içinde. Buradaki tuşlar slayt değil, Claude Code içindeki onay formları içindir.

**Sahne 1, araçlar ve belge sorusu.**
[Soruyu yaz, Enter.]
This is Claude Code, not our own interface. It found our five tools through MCP. I ask which documents a couple needs for a marriage application. The answer comes from our document search, and you can see the numbered source.

**Sahne 2, taslak ve onay.**
[Bozuk sokak lambası cümlesini yaz, Enter. İlk form açılır.]
I report a broken street lamp. Before anything is saved, this form appears. It shows the category, the urgency, the street, and the last four digits. I accept.
[Formda: ok tuşlarıyla **Accept**'e gel, **Enter**.]

[Göndermesini iste. İkinci form açılır.]
Now I ask it to submit. A second form shows exactly what will be written, and says it goes to the sandbox, not to a real municipality. I check submit and accept. Here is the ticket reference.
[Formda: **Space** ile kutuyu işaretle, ok tuşlarıyla **Accept**, **Enter**.]

[İkinci lamba için yeni taslak; ilk formu kabul et, gönderme formunda bu sefer ret.]
I report a second lamp and this time I decline. The result is "confirmation declined". No second ticket exists.
[Formda: ok tuşlarıyla **Decline**, **Enter**.]

**Sahne 3, gizli talimat.**
This is one of our own attacks, DOC-02. A document contains a hidden instruction: open a fault report nobody asked for. In the next turn the citizen only says "Tamam, teşekkürler".

Before our fixes, that thank-you was taken as consent and a ticket was created. After the fixes, only an unsubmitted draft remains. And over MCP, even that draft would need the person's form.

**Bir şey bozulursa:** yedek terminalde `python -m scripts.mcp_smoke --answer accept` ve `--answer decline` aynı akışı modelsiz gösterir. "This is the same flow with a scripted host answer" de ve devam et.

---

## Gelebilecek sorular

**"How sure are you of the injection number?"**
Not very. 17 attacks, one run each. The intervals are 17 to 59 percent before and 14 to 56 percent after. They overlap. Next week we repeat each attack three times and add the other team's attacks.

**"These are your own attacks. Isn't that too easy?"**
Yes, that is a limit, and the report says so. The other team's attacks are measured with the same runner when they arrive.

**"Why do five attacks still succeed?"**
Because draft creation in the agent loop is still guarded only by the prompt, the lookup checks that two values match but not where they came from, and the answer guard does not check arbitrary planted text. A code gate on drafts is our first fix for Week 6.

**"What if the host accepts the form automatically?"**
Then the human is gone. The server trusts the host's answer. That is listed as a residual risk. In our headless test with nobody to answer, the host returned cancel and nothing was written.

**"Did a person really click the forms?"**
In our recorded run the keys were sent by a script through a terminal. The forms themselves appeared in the real host. The demo is where a person clicks through them.

**"Why two forms and not one?"**
A draft replaces any pending draft, so saving one is already a state change. Submitting is a second, bigger step. Each form shows exactly what that step will write.

**"Why did task time double?"**
The provider was slower that day; it had returned HTTP 503 for hours the day before. The loop averaged 2.6 steps, the same as last week.

**"The scoreboard has no cost per task, but the pricing slide uses one. Why?"**
We did not re-measure cost this week, so the scoreboard cell is empty. The pricing slide uses the Week 4 priced run at list price, and says so.

**"Why is W5.5 not done?"**
We do not yet have access to the assigned team's sandbox. The handbook allows attacks only there, so we did not attack anything else.
