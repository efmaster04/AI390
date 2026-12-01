# Dış belediye belgeleri

Her belgeyi `<yayıncı-slug>/<doc_id>.md` yoluna koyun. Yayıncı klasöründe küçük ASCII harf, rakam ve kelimeler arasında tire kullanın. Alt çizgiyle başlayan klasörler tarama dışında kalır. `_sample/sample/` iki özgün test örneği içerir.

Dosya, iki ayrı `---` satırı arasında bir JSON nesnesiyle başlar. Ardından isteğe bağlı bir belge başlığı ve en az bir `## Başlık {#benzersiz-slug}` bölümü gelir. Her bölüm metin içermelidir.

| Alan | İçerik |
| --- | --- |
| `doc_id` | Dosya adıyla aynı kimlik. Örneğin `EX-SA-0001`. Kurum kodu 2–12 büyük ASCII harfi veya rakamdan, son kısım dört rakamdan oluşur. |
| `title`, `title_en`, `language` | Özgün başlık, İngilizce başlık (boş olabilir), belge dili (`tr` veya `en`). |
| `version`, `updated_at` | Kaynak sürümü ve belgenin son güncelleme tarihi. |
| `source`, `retrieved_at` | Özgün belgenin HTTPS adresi ve kaynağın alındığı tarih. İki tarih alanı da YYYY-MM-DD biçimindedir. |
| `publisher`, `jurisdiction` | Belgeyi yayımlayan kurumun adı ve belgenin geçerli olduğu belediye veya idari alan. |
| `license_note` | Kaynakta belirtilen yeniden kullanım koşulları veya izin dayanağı. |
| `access`, `synthetic` | Dış belge için tam olarak `["public"]` ve `false`. |
| `review_status`, `keywords` | `draft` veya `approved`. Anahtar kelimeler JSON metin listesidir. |

**Kişisel veri içeren belge alınmaz.** Yükleyici üstveri ve gövdede 11 haneli kimlik numarası, e-posta ve cep telefonu desenlerini arar. Hata, desenin türünü bildirir. Başka kişisel veriler bulunabileceği için kaynak ayrıca gözden geçirilmelidir.

Yerel dönüştürücü düz `.txt` ve `.md` girdilerini kabul eder. Tek belge seçenekleri için `python3 -m scripts.import_external --help` çalıştırın. Toplu aktarım için aşağıdaki komutu kullanın.

```sh
python3 -m scripts.import_external --manifest yerel/belgeler.jsonl
```

Her JSONL satırında `input` (manifest dosyasına göre girdi yolu), `meta` (tablodaki alanların tümü) ve isteğe bağlı `publisher_slug` bulunur. Çıktı dizini `--output-dir` ile değiştirilebilir. Dönüştürücü mevcut hedef dosyayı korur ve ilk hatalı satırda durur. Başarılı satırlar diskte kalır.
