# Beldesk tarayıcı demosu

Repo klasöründe macOS için **Beldesk.command**, Windows için **Beldesk.bat** dosyasına çift tıklayın. Terminalden tek komut da yeterlidir:

```sh
python -m tools.demo
```

Tarayıcı [http://localhost:8394](http://localhost:8394) adresini açar. Pencereyi açık tutun. Bitirince Ctrl+C tuşlarına basın.

**İlk kurulum.** Python 3.11 veya üstü gerekir. Bağımlılık uyarısı alırsanız repo klasöründe, demoyu çalıştıracak Python ortamıyla `python -m pip install -r requirements.txt` komutunu çalıştırın. Çift tık başlatıcısı repo içindeki `.venv` ortamını öncelikli kullanır.

**Çevrimdışı deneme.** Anahtar sorulduğunda Enter'a basın. Önce **Sokak lambası**, ardından **Onayla** örneğini kullanın. Taslak onaydan sonra kayda dönüşür. **Kayıt sorgula** örneği hazır bir kaydı okur. Araç çağrılarını çalışırken, sürelerini cevap geldiğinde görebilirsiniz. Her sekmenin kayıtları ayrıdır. Yalnız kurgusal veri girin.

**Canlı model.** Gizli istemde Gemini anahtarını girin. İsterseniz başlatıcı anahtarı repo kökündeki `.env` dosyasına kaydeder. Dosyayı elle hazırlamak için `.env.example` dosyasını `.env` adıyla kopyalayabilirsiniz. Ortamda tanımlı değerler önceliklidir. Canlı modda mesajlar Gemini'ye gönderilir. Etkileşimsiz çalıştırmada anahtar bulunmazsa çevrimdışı senaryo açılır.

## Yerel sunum girişi

`python -m tools.demo --login` yalnızca bu bilgisayarda (loopback) çalışır. Kullanıcı adını `BELDESK_DEMO_USERNAME` ile belirleyin (varsayılan `beldesk`, en fazla 100 karakter). Şifreyi terminalde gizli isteme girin veya `BELDESK_DEMO_PASSWORD` ortam değişkeninde tanımlayın (8–100 karakter). `--lan`, `--code` ve `BELDESK_DEMO_CODE` ile birlikte kullanılamaz.

Demo düz HTTP ve tek bir ortak hesap kullanır. Gerçek bir kimlik sistemi değildir. Son 60 saniyede toplam beş hatalı giriş olursa en eski deneme bu sürenin dışına çıkana kadar herkes bekler. Her girişin görüşmeleri ayrıdır. **Çıkış** düğmesi o girişe bağlı tüm sekmelerin erişimini sonlandırır. Oturum 60 dakika kullanılmazsa veya girişten 8 saat sonra kapanır. En fazla 32 giriş tutulur.

## Seçenekler

| Amaç | Komut |
| --- | --- |
| Aynı ağda paylaşmak | `python -m tools.demo --lan` |
| Başka port kullanmak | `python -m tools.demo --port 8395` |
| Tarayıcıyı elle açmak | `python -m tools.demo --no-open` |
| Çevrimdışı, aramasız açmak | `python -m tools.demo --provider scripted --retrieval none` |
| Tüm seçenekleri görmek | `python -m tools.demo --help` |

`--lan` kullanırken terminaldeki kodlu bağlantının tamamını paylaşın. Kodu kendiniz seçmek için `BELDESK_DEMO_CODE` tanımlayın. macOS/Linux'ta `cloudflared` kuruluysa `sh tools/demo/paylas.sh --provider scripted` geçici bir tünel açar. Paylaşımı kapatmak için Ctrl+C kullanın.

Varsayılan arama modu `auto`. Uyumlu SQLite dizini ve yerel model varsa hibrit arama açılıştan önce hazırlanır. Model yoksa BM25, dizin yoksa bellekteki kurgusal belgeler kullanılır. Başlatıcı seçilen yolu terminalde gösterir.

Önceki giriş noktası `python -m tools.demo.server --open` da çalışır.
