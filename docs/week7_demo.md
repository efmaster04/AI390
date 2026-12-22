# Week 7 · Final cases

## Dersten önce

Proje kökünde, demo ortamının Python yorumlayıcısıyla çalıştır. Gemini için sağlayıcı ayarı süreç ortamında hazır olmalı.

```sh
python scripts/week7_record_demo.py --provider gemini --model gemini-3.1-flash-lite --retrieval bm25 --out tools/demo/recorded/
python -m tools.demo --provider gemini --model gemini-3.1-flash-lite --retrieval bm25
```

SQLite dizini hazırsa kayıt için `--retrieval db`, sunucu için `--retrieval auto` kullanabilirsin. Kayıt komutu üç vakayı yeniler. Sağlayıcı hatasında eski kayıtlar korunur. Vaka tanımı değişince yeniden kaydet. Terminaldeki gerçek sonuçları ve **Recorded** modunda üç damgayı dersten önce kontrol et.

## Sınıfta

[localhost:8394](http://localhost:8394/) → **Final cases** → **Live**. Her karta bir kez tıkla. Üstte beklenen ve gözlenen sonucu karşılaştır. Aşağıdaki kartlarda karar, süre, argümanlar ve araç çıktısını göster.

1. **UC1 · Report a hazard with missing details** — İlk turdaki rehber sonucunu ve ikinci turdaki taslağı incele. Üçüncü mesaj istemcide onay sayılmadığı için beklenen sonuç `fail`. MCP formuyla beklenti `pass`.
2. **UC2 · Ticket follow-up with a wrong digit, then services for that address** — Hatalı doğrulamayı, düzeltilen sorguyu, Kavaklı takvimini, abonelik ücretini ve belge pasajlarını kontrol et.
3. **UC3 · Join a hazard report that already exists** — Yeni kayıt sayısını, mevcut kayda vatandaş bağlantısını ve durumun araç çıktısında bulunup bulunmadığını kontrol et.

Terminalde tek vaka için `python -m scripts.run_usecase UC1`, çevrimdışı prova için `python -m scripts.run_usecase all --provider scripted --retrieval bm25` çalıştır. Elle incelenecek ölçütler kartın açıklamasında ve JSONL içindeki `why` alanında yer alır.

503 veya zaman aşımında **Switch to Recorded** ile aynı vakayı baştan oynat. **RECORDED** damgasında tarih, model ve commit görünür. **no recording yet** geçerli kayıt olmadığını belirtir. İnternet yoksa `python -m tools.demo --provider scripted --retrieval none` ile başlatıp **Recorded** seç. Scripted canlı düğmesi yalnızca prova içindir. **Free chat** sohbeti geri getirir. Sunucuyu Ctrl+C ile kapat.
