# Beldesk gecikme ölçümü

## Week 6 referansı

Her sürümde 26 görev beşer kez çalıştırıldı ve toplam 205 vatandaş turu kaydedildi. Tablodaki süreler saniye cinsinden p50 / p90 çiftleridir. Görev süresi eval'in çağrı aralığı için eklediği beklemeyi çıkarır. Model adımı bu beklemeyi ve aynı adım içindeki tekrar denemelerini içerir. [Gecikme analizi](/private/tmp/claude-501/s/157333956403/scratchpad/latency_analysis.md) · [V4 kayıtları](../eval/results/week6/baseline_v4/) · [V5 kayıtları](../eval/results/week6/after_v5/)

| Ölçü | V4 | V5 |
|---|---:|---:|
| Görev süresi | 9,36 / 38,03 | 15,39 / 73,40 |
| Görev duvar saati | 23,22 / 61,26 | 31,95 / 90,01 |
| Model adımı | 6,85 / 13,98 (385 adım) | 6,86 / 21,16 (469 adım) |
| Sağlayıcı hatasız görev süresi | 8,57 / 20,61 (112 görev) | 10,93 / 44,14 (100 görev) |
| Sağlayıcı hatalı görev süresi | 72,14 / 91,02 (18 görev) | 40,58 / 130,26 (30 görev) |
| SQLite belge araması | 1,35 / 3,88 (24 arama) | 1,34 / 5,28 (42 arama) |
| Arama ve adayları getirme | 0,49 / 1,70 | 0,53 / 1,92 |
| Reranker ve sonuç hazırlama | 0,71 / 2,54 | 0,77 / 4,23 |

V5'te 42 aramanın 32'si önceki bir sorguyu aynı kaynak sayısıyla tekrarladı. Bir arama 181,66 saniye sürdü. Bu uç değerin nedeni belirsiz. Dayanak kontrolü 64 turda yanıtı geri çevirdi. V5 referans başarısı 103/130 görev ve beş tekrarda birden başarı oranı 0,577. Yeni kodun canlı gecikmesi ve görev başarısı henüz ölçülmedi. [V5 özeti](../eval/results/week6/after_v5/suite_summary.json)

## Çalışma ayarları

- Gemini her sağlayıcı örneğinde ve iş parçacığında bir HTTP oturumunu yeniden kullanır. Model `gemini-3.1-flash-lite` olarak kalır. Agent için `provider_options.thinking_budget` varsayılanı `null` olduğunda istek gövdesi öncekiyle aynıdır. `0`, Gemini'ye açıkça sıfır bütçe gönderir. Adım izinde `thinking_tokens` ve `cached_tokens` sağlayıcının raporladığı sayılardır. Eksik sayaçlar `null` olur. [Agent ayarı](../config/agent.json)
- SQLite araması retriever örneği başına son 256 sonucu saklar. `cache_size: 0` önbelleği kapatır. Anahtar sorgu, rol, k, arama modu, rerank ve indeks kimliğini içerir. İsabet günlüğü güncel çağrının süresini ve `cache_hit` değerini taşır. SQLite günlüğünde ayrıca indeks kilidi, bağlantı hazırlığı, BM25, matris, embedding, yoğun sıralama ve reranker süreleri ilgili yol çalıştığında bulunur. Bağlantı süresi kilit beklemesini içerir. Günlük yazımı ve commit süresi, işlem tamamlandıktan sonra aramayı çağırana dönen `timings_s.audit` alanındadır. [Arama ayarı](../config/retrieval.json)
- Sunucu, istek kabul etmeden önce ortak retriever üzerinde `retriever.warmup(rerank=False)` çağırabilir. Reranker kullanan dağıtım `rerank=True` geçirir. Isınma sorgusu denetim günlüğü veya sonuç önbelleği oluşturmaz.

## Demo olayları

Sunucu `AgentSession(provider, registry, on_event=publish)` ile senkron bir dinleyici bağlar. Tur ve adım numaraları 1'den başlar. Dinleyici yalnızca ilerleme sözlüklerini arayüze iletir. Model metni, araç sonucu ve geri çevrilen cevap iç izde kalır. Dinleyici istisnaları yutulur. Arayüz doğrulanmış cevabı `run_turn` dönüşünden alır.

Başarılı bir araçlı turda sıra `turn_start → model_start → tool_start → tool_end → model_start → turn_end` olur. Dayanak nedeniyle geri çevirmede ve üçüncü kişi sorgusu engellendiğinde `check` gelir. Çalıştırılmayan araç için başlangıç ve bitiş olayı üretilmez. Sağlayıcı sarmalayıcısı tekrar deneyeceği zaman aynı iş parçacığında `src.agent.loop.report_retry(attempt, reason)` çağırır. İlk tekrar için `attempt=2` kullanılır. Kabul edilen nedenler `http_503`, `timeout`, `network`, `other` değerleridir.

## Rapor ve canlı deney

```sh
python scripts/latency_report.py eval/results/week6/after_v5
python scripts/latency_report.py /path/to/hidden-traces
python scripts/latency_probe.py -n 8 --output /tmp/beldesk-gemini-latency.json
```

Rapor saniye cinsinden doğrusal yüzdelikleri ve her satırın örnek sayısını basar. `error` grubuna görevin herhangi bir sağlayıcı hatası yaşadığı kayıtlar girer. `clean` için hata sayısının sıfır olduğu bilinmelidir. Hata bilgisi eksik kayıtlar `unknown` grubuna girer.

Yeni izlerde `timing.model_s` sağlayıcı çağrısını, `timing.tool_s` araç çalışmasını ölçer. Adım satırı bunların toplamıdır. Eski izlerde `steps[].elapsed_s` model süresidir. Araç iç süresi varsa eski izde `observation.result.timings_s.total` kullanılır. Tur duvar saati dinleyicili izde turdan, tek turlu eski izde `totals.elapsed_s` alanından alınır. Çok turlu eski kaydın toplamı turlara paylaştırılmaz. Eksikler yüzdelik hesabından çıkarılır ve örnek kalmadığında `null` basılır.

Son komut canlıdır ve ortamda `GEMINI_API_KEY` gerektirir. Dört ayarın her biri sekiz kez denenir (toplam 32 istek). Bağlantı yeniden kullanımı açık/kapalı ve düşünme bütçesi null/0 kombinasyonları aynı kısa isteği kullanır. JSON her denemenin süresini, HTTP kodunu, hata sınıfını ve token sayaçlarını saklar. Ağ hatasında HTTP kodu, sağlanmayan sayaçlarda token sayısı `null` olur. İlk bağlantıyı sıcak bağlantılardan ayrı değerlendirmek için deneme numarasını kullanın.

Tarayıcıdan uçtan uca ölçüm için gönderim, ilk ilerleme olayı ve son cevabın ekrana basıldığı an aynı tarayıcı saatiyle kaydedilmelidir. Model adımı içindeki kuyruk, pacing ve backoff için ilgili sarmalayıcıda ayrı sayaç gerekir. Canlı karşılaştırmada aynı indeks, reranker, görevler ve dağıtım sürümü kullanılmalıdır.
