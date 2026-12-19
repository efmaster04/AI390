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

1. **F1 · Missed collection** — üç tur: eksik bilgi sorusu, taslak, onayla tek kayıt.
2. **F2 · Library & collection day** — aynı araç iki veri kümesini okur.
3. **F3 · Rubble on public land** — altın pasaj `EX-MEVZUAT-0004#madde-41` arama sonucunda yok; hata arama katmanında. Canlı sonuç farklıysa ekrandaki sonuç geçerlidir.

503 veya zaman aşımında **Switch to Recorded** ile aynı vakayı baştan oynat. **RECORDED** damgasında tarih, model ve commit görünür. **no recording yet** geçerli kayıt olmadığını belirtir. İnternet yoksa `python -m tools.demo --provider scripted --retrieval none` ile başlatıp **Recorded** seç. Scripted canlı düğmesi yalnızca prova içindir. **Free chat** sohbeti geri getirir. Sunucuyu Ctrl+C ile kapat.
