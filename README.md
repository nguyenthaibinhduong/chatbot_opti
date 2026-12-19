# Harbor Notes

Public Zendesk Help Center scraper, deterministic Markdown normalizer, Gemini File Search Store delta sync, and customer-support assistant (with a bilingual EN/VI web workspace as Extra Credit).

## 1. Setup & Local Run

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.sample .env   # set GEMINI_API_KEY (and optional FILE_SEARCH_STORE_NAME)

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

Run `python app.py` (or build `Dockerfile.web`) and open `http://127.0.0.1:8000`. To host it on Render, use the [`render.yaml`](render.yaml) Blueprint; see [Render deployment](HUONG-DAN.md#8-triển-khai-lên-render). Guests search public Help Center articles. Set `HARBOR_ADMIN_TOKEN` to enable administration, then use **Sign in**. Optionally set a separate `HARBOR_CHAT_TOKEN` to require sign-in for chat and grant read access to internal documents. Never use the Gemini key as a web token.

The bilingual EN/VI interface supports Gemini File Search, local BM25 retrieval, a RAG inspection drawer and URL/file/text ingestion. Run `python -m evals.compare_retrieval` after collecting the full corpus for an offline comparison. See [setup and access controls](HUONG-DAN.md#quyen-web) and the [chatbot roadmap](docs/implementation_plan.md).

### Guided troubleshooting and saved conversations

Try “My Lobby screen goes black on Saturdays” in the web chat. Guided checks for black screens, signal loss, offline players, Wi-Fi and pairing problems use customer observations and work without Gemini. The assistant has no live device connection.

Web chat automatically saves successful turns, sources, diagnostic state and optional feedback in `data/chat.sqlite3`. Keep `/app/data` on persistent storage for Docker. Conversations are scoped to the browser cookie and workspace access level. They expire after `HARBOR_HISTORY_DAYS` days of inactivity (default 30) on the next database access. See the [usage and API guide](HUONG-DAN.md#chan-doan). Run `python -m evals.chat_report` locally for aggregate feedback and latency.
