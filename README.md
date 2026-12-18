# Harbor Notes

Public Zendesk Help Center scraper, deterministic Markdown normalizer, Gemini File Search Store delta sync, and customer-support assistant (with a bilingual EN/VI web workspace as Extra Credit).

## 1. Setup & Local Run

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.sample .env   # set GEMINI_API_KEY (and optional FILE_SEARCH_STORE_NAME)

# Run tests, scrape 399 en-us articles, upload to Gemini File Search Store, verify, and chat
python -m unittest discover -s tests -v
python main.py --corpus full --sync
python live.py verify
python chat.py
```

## 2. Chunking & Delta Sync Strategy

- **Scrape & Normalize (`ingest.py`)**: Fetches published `en-us` articles via Zendesk Help Center API (`support.optisigns.com`), strips navigation/ads/related clutter while preserving headings, relative links, and fenced code blocks, and writes `# <Title>\n\nArticle URL: <url>\n\n<body>` to `data/en-us/<id>.md`.
- **Upload Chunking (`ingest.py`, `sync_store.py`)**: Splits each article into `<= 3,600`-byte UTF-8 line-bounded upload parts (repeating the title/URL header and closing/reopening code fences across splits), producing **819** parts across **399** articles. Gemini File Search ingests each part with `white_space_config` (`max_tokens_per_chunk=512`, `max_overlap_tokens=0`).
- **Delta Detection**: Stores `article_id`, `sha256`, `part`, `parts`, and `rev` in `custom_metadata`. Re-runs hash normalized Markdown, skip unchanged `STATE_ACTIVE` parts, upload only new/changed articles concurrently, remove superseded parts after new parts complete, and log `added`, `updated`, and `skipped` to `runs/last-run.json`.

## 3. Docker & Daily Scheduled Cloud Job

```bash
docker build -t harbor-notes .
docker run --rm -e API_KEY="$GEMINI_API_KEY" -e FILE_SEARCH_STORE_NAME -v "$PWD/runs:/app/runs" harbor-notes main.py
```

- **Verified Live Store (`fileSearchStores/harbornotesv1full-hsnfgjf48shv`)**: Initial sync uploaded `399` articles / `819` active parts (`files_uploaded=819`); subsequent Docker `main.py` delta run exited `0` with `added=0, updated=0, skipped=399, files_uploaded=0, chunks_active=819`.
- **Daily Cloud Schedule**: Automated daily delta sync (`15 2 * * *` UTC) via [`.github/workflows/daily-sync.yml`](.github/workflows/daily-sync.yml), publishing `runs/last-run.json` artifacts on **[Actions → Daily Help Center Delta Sync](../../actions/workflows/daily-sync.yml)** (alongside CI verification in [`.github/workflows/verify.yml`](.github/workflows/verify.yml)).

## 4. Sanity Check (`"How do I add a YouTube video?"`)

![OptiBot YouTube Sanity Check](docs/youtube-sanity-check.svg)

## Extra Credit: Bilingual Support & Knowledge Workspace

Run `python app.py` (or containerize with `Dockerfile.web`) and open `http://127.0.0.1:8000` for an EN/VI customer-support chat UI using Gemini File Search Store (with local BM25 fallback), collapsible RAG inspection drawer, editable assistant profile, and SSRF-safe URL/file/text ingestion (`data/custom/`). See [HUONG-DAN.md](HUONG-DAN.md) for macOS setup notes.
