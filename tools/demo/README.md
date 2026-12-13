# Beldesk · Week 4 canlı demo / browser demo

Kurgusal Yeşilvadi Belediyesi. Her sekmenin kendi bellek içi sandbox’ı vardır. Use fictional data. Live conversations go to Gemini. The scripted scenario runs offline.

## Kurulum / Setup

Repo kökünde Python 3.11+ ortamınızı etkinleştirin. From the repository root, install the base dependencies.

```sh
python -m pip install -r requirements.txt
```

İsteğe bağlı hibrit arama için proje Python 3.13 kullanır. For hybrid search, install the optional dependencies, cache the weights and build the SQLite index before class.

```sh
python -m pip install -r requirements-retrieval.txt
python -m src.rag.cli download
python -m scripts.build_index
```

Model indirmeden SQLite dizini oluşturmak için `python -m scripts.build_index --no-embed` çalıştırın. Choose `--retrieval bm25` to skip local models. Without an index the demo searches the fictional document collection in memory. Use `--retrieval none` to disable document search.

## Başlat / Run

Canlı mod için anahtarı gizli istemde girin. Enter the live key at the hidden prompt. macOS/Linux (Bash veya Zsh):

```sh
export GEMINI_API_KEY="$(python -c 'import getpass; print(getpass.getpass("Gemini key: "))')"
```

Windows PowerShell:

```powershell
$env:GEMINI_API_KEY = python -c "import getpass; print(getpass.getpass('Gemini key: '))"
```

Her iki platformda / Both platforms:

```sh
python -m tools.demo.server --open
```

Varsayılan adres `http://127.0.0.1:8394/`. See `python -m tools.demo.server --help` for port, index, access code and call limits. Stop with Ctrl+C.

## Sınıfta iki dakika / Two-minute walkthrough

1. **0:00 · Sokak lambası / Streetlight.** TR veya EN seçin. Örnek düğmesine basın. Open **What the agent did** and show the write tool, draft ID and P3 response target in **Sandbox**.
2. **0:35 · Onayla / Confirm.** İkinci mesajı gönderin. Watch the draft disappear and the ticket ID appear. The target is a response time, not a repair deadline.
3. **1:00 · Kayıt sorgula / Ticket lookup.** Hazır örnek, seed kaydı `YV-2026-000001` ve uydurma `4821` ile çalışır. Show the read badge and the unchanged ticket list.
4. **1:25 · Çöp toplama / Waste collection** (canlı mod). Toplama günü ve bildirim yolunu sorun. Inspect the dataset and any cited passages, publisher and synthetic/real labels. **New conversation** clears the sandbox.

Gemini yavaşsa sunucuyu durdurup aşağıdaki komutu çalıştırın veya sunumdaki kayıtlı slaytlara geçin. Offline backup supports the streetlight, confirmation and lookup buttons in both languages.

```sh
python -m tools.demo.server --provider scripted --retrieval none --open
```

## Paylaşım ve sınırlar / Sharing and limits

macOS/Linux üzerinde `cloudflared` kuruluysa repo kökünde `sh tools/demo/paylas.sh` çalıştırın. For offline model responses over the tunnel, append `--provider scripted`. Share the complete temporary link including its fragment with the class. Keep the terminal open, then press Ctrl+C to stop sharing.

Onay kapısı sonraki mesajda açık bir onay ifadesi arar. Gemini’s free quota and the server-wide model call cap can interrupt a turn. The single process runs one turn at a time and admits four concurrent operations. Sessions expire after 30 minutes idle. Opening a 21st session evicts the least recently used one. Restarting clears all sessions and the call counter. Visitor questions stay out of console and retrieval logs.
