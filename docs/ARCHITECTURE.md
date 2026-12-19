# Kiến trúc hệ thống & Danh sách tính năng — OptiBot (Harbor Notes)

Tài liệu này mô tả luồng kiến trúc tổng thể, bản đồ các module Backend/Frontend sau khi refactor và danh sách đầy đủ các tính năng hiện có của hệ thống hỗ trợ khách hàng **OptiBot** cho OptiSigns.

---

## 1. Tổng quan kiến trúc

Hệ thống gồm 2 lớp độc lập dùng chung kho dữ liệu cục bộ `data/` và Gemini File Search Store:

```mermaid
flowchart LR
    subgraph Browser["Trình duyệt (Native ES Modules)"]
        UI["static/index.html + static/js/*"]
    end

    subgraph Web["FastAPI Server (app.py)"]
        SEC["web_security.py\nAuth · Rate Limit · CSP · 1 MiB Limit"]
        DIAG["diagnosis.py\nChẩn đoán thiết bị cục bộ"]
        RAG["rag.py\nHybrid Store + BM25 (RRF)"]
        GUARD["guardrails.py\nKiểm tra nguồn · Lột URL inline"]
        CAT["catalog.py\nDanh mục 399 bài · Cache BM25 · Phân trang"]
        KN["knowledge.py + web_fetch.py\nHồ sơ trợ lý · Nạp URL/Tệp/Text · Chống SSRF"]
        CONV["conversations.py\nLịch sử chat SQLite"]
        PROMPT["prompts.py\nStrict RAG System Prompt"]
    end

    subgraph Storage["Lưu trữ & Dịch vụ ngoài"]
        FS["data/en-us/*.md · catalog.csv · custom/"]
        DB["data/chat.sqlite3"]
        STORE["Gemini File Search Store\n+ Interactions API"]
    end

    UI --> SEC
    SEC --> DIAG
    SEC --> RAG
    SEC --> CAT
    SEC --> KN
    SEC --> CONV
    RAG --> PROMPT
    RAG --> CAT
    RAG --> STORE
    RAG --> GUARD
    CAT --> FS
    KN --> FS
    KN --> STORE
    CONV --> DB
```

---

## 2. Luồng xử lý một lượt Chat (`POST /api/chat`)

```mermaid
sequenceDiagram
    participant U as Khách hàng (UI)
    participant A as app.py + web_security.py
    participant D as diagnosis.py
    participant R as rag.py (Hybrid)
    participant G as Gemini Interactions API
    participant V as guardrails.py
    participant S as conversations.py (SQLite)

    U->>A: POST /api/chat (question, session_id, version, mode, model, lang)
    A->>A: Kiểm tra quyền (guest/reader/admin), rate-limit 20 req/phút, ẩn bí mật (redact)
    A->>S: Nạp 8 tin nhắn gần nhất & trạng thái chẩn đoán (kiểm tra version chống 409)
    A->>D: Kiểm tra khớp kịch bản chẩn đoán cục bộ
    alt Khớp chẩn đoán thiết bị (màn hình đen, mất mạng, ghép nối...)
        D-->>A: Trả bước hướng dẫn + gợi ý nhanh + bài Help Center (không tốn Gemini)
    else Hỏi đáp tài liệu (RAG)
        A->>R: answer_from_knowledge()
        R->>R: Chọn chế độ (auto ưu tiên BM25 nếu có tài liệu tự nạp chưa sync Store)
        alt Chế độ File Search Store (Hybrid 1-call)
            R->>R: Lọc tối đa 2 bài BM25 khớp từ khóa hiếm trong tiêu đề (<=5% DF)
            R->>G: Gửi câu hỏi + <local_keyword_candidates> + tool file_search (top_k=5)
            G-->>R: Câu trả lời + file_citation IDs
            R->>R: Hợp nhất Store IDs + BM25 IDs bằng RRF (k=20, top 5)
        else Chế độ Local BM25 + Gemini
            R->>G: Gửi đoạn trích BM25 (<retrieved_docs>) + Strict RAG prompt
            G-->>R: Câu trả lời
        end
        R->>R: Chặn nguồn c_* nếu là guest (HTTP 502)
        R->>V: finalize_reply() — xác thực top-5 URL, lột URL inline lạ, fallback nếu thiếu nguồn
        V-->>A: Câu trả lời sạch + citations + guardrails + retrieved_docs
    end
    A->>S: Lưu cặp hỏi/đáp vào data/chat.sqlite3 (tự động hết hạn theo HARBOR_HISTORY_DAYS)
    A-->>U: JSON kết quả (answer, citations, guardrails, session_id, version, message_id)
```

---

## 3. Luồng đồng bộ dữ liệu Help Center (CLI & Cron)

```mermaid
flowchart LR
    HC["Zendesk Help Center API\n(support.optisigns.com)"] --> ING["ingest.py\nLàm sạch HTML → Markdown chuẩn"]
    ING --> LOCAL["data/en-us/*.md\n+ data/catalog.csv (399 bài)"]
    LOCAL --> SPLIT["ingest.pieces()\nTách phần <= 3.600 byte UTF-8 (819 phần)"]
    SPLIT --> SYNC["sync_store.py\nSo hash SHA-256 → chỉ upload bài mới/đổi"]
    SYNC --> GFS["Gemini File Search Store\n(512 tokens/chunk, overlap=0)"]
    GFS --> VER["live.py verify\nĐối chiếu inventory + sanity check YouTube"]
```

---

## 4. Bản đồ module mã nguồn

### Backend (Python / FastAPI)
| Tệp | Vai trò chính |
| --- | --- |
| `app.py` | Khởi tạo FastAPI, schema Pydantic, định tuyến HTTP và delegate tương thích ngược cho bộ test |
| `prompts.py` | System Prompt **Strict RAG** cho **OptiBot** (giới hạn tri thức, thân thiện/súc tích, tối đa 5 bước, chống prompt injection) |
| `rag.py` | Điều phối chế độ `file_search_store` / `local_bm25_gemini`, Hybrid RRF (`fuse_rrf`), lọc từ khóa hiếm theo tiêu đề |
| `guardrails.py` | Kiểm định câu trả lời (`inspect_reply`), lột URL inline không tin cậy (`sanitize_body_urls`), fallback an toàn (`finalize_reply`) |
| `catalog.py` | Nạp `.env`, đọc/cache danh mục 399 bài, cache BM25 theo mtime/size, xem trước bài viết, tìm kiếm & phân trang (`search_articles`) |
| `knowledge.py` | Quản lý hồ sơ trợ lý tùy chỉnh (`assistant.json`), lưu/sửa/xóa nguồn tự nạp (`custom_sources.json`), đồng bộ Store |
| `web_fetch.py` | Kiểm định URL công khai chống SSRF (ghim IP, xác thực TLS/SNI, kiểm lại redirect) và chuyển HTML → Markdown |
| `diagnosis.py` | Cây chẩn đoán sự cố thiết bị chạy cục bộ bằng quy tắc (màn hình đen, offline, Wi-Fi, ghép nối) |
| `conversations.py` | Lưu lịch sử hội thoại & phản hồi theo cookie/role trong SQLite (`data/chat.sqlite3`), tự xóa phiên quá hạn và che thông tin nhạy cảm |
| `web_security.py` | Phân quyền `guest`/`reader`/`admin` qua Bearer token, giới hạn tốc độ 20 câu/phút/IP, giới hạn body 1 MiB, CSP & header bảo mật |
| `retrieval.py` & `baseline.py` | Tìm kiếm BM25 song ngữ Việt–Anh (mở rộng từ đồng nghĩa VI→EN, chuẩn hóa số nhiều, trích đoạn quanh từ khóa) |
| `ingest.py`, `sync_store.py`, `main.py`, `live.py`, `evaluate.py`, `chat.py` | Pipeline thu thập 399 bài Help Center, delta sync lên File Search Store, xác minh và đánh giá tự động |

### Frontend (Native ES Modules — không cần bước build)
| Tệp | Vai trò chính |
| --- | --- |
| `static/index.html` | Giao diện 2 màn hình (Trò chuyện + Kho kiến thức), hộp thoại đăng nhập, chỉnh hồ sơ trợ lý và xem trước bài viết |
| `static/init.js` | Áp dụng sớm giao diện Sáng/Tối từ `localStorage` trước khi render để tránh nháy màn hình |
| `static/js/i18n.js` | Từ điển song ngữ đầy đủ VI/EN và hằng số phân trang (`CATALOG_PAGE_SIZE = 30`) |
| `static/js/state.js` | State dùng chung, cache DOM refs, `apiFetch`/`apiJson` tự gắn Bearer token trong RAM |
| `static/js/dom.js` | Helper tạo DOM an toàn (chống XSS), render Markdown chat, chuyển đổi theme Sáng/Tối, fallback `<dialog>` |
| `static/js/status.js` | Hiển thị trạng thái server, chọn model/mode và chỉnh sửa/đặt lại hồ sơ trợ lý |
| `static/js/inspector.js` | Ngăn kiểm tra RAG (guardrails PASS/CHECK, độ trễ, tokens, top-5 nguồn) và hộp thoại xem trước nội dung bài |
| `static/js/knowledge.js` | Tìm kiếm & phân trang danh mục 399 bài OptiSigns, quản lý nguồn tự nạp và nạp URL/Tệp/Văn bản |
| `static/js/chat.js` | Render luồng hội thoại, lịch sử chat SQLite, nút gợi ý chẩn đoán, đánh giá Đã giải quyết / Vẫn gặp lỗi, tạo bản tóm tắt chuyển hỗ trợ |
| `static/js/main.js` | Điểm khởi chạy, điều hướng tab, đồng bộ ngôn ngữ/theme giữa các tab và gắn toàn bộ sự kiện |

---

## 5. Danh sách tính năng

### 5.1. Trợ lý CSKH OptiBot (Strict RAG)
- **Trả lời có căn cứ chặt chẽ:** chỉ dựa trên tài liệu truy xuất, tối đa 5 bước rõ ràng, không bịa tính năng/URL, từ chối lịch sự câu hỏi ngoài phạm vi OptiSigns và chống prompt injection.
- **Hybrid BM25 + File Search Store (RRF):** kết hợp ngữ nghĩa từ File Search Store với từ khóa chính xác từ BM25 (lọc theo từ khóa hiếm trong tiêu đề) trong cùng **1 lượt gọi Gemini**, giúp bắt chuẩn các truy vấn kỹ thuật như `html`, `sso`, `power bi`.
- **Hậu kiểm Guardrails tự động:** đối chiếu tối đa 3 `Article URL:` với top-5 nguồn thực sự truy xuất, lột sạch URL inline/lạ khỏi thân bài mà vẫn giữ câu trả lời có căn cứ, hiển thị rõ trạng thái kiểm tra trong ngăn **Chi tiết RAG**.
- **Song ngữ Việt / Anh:** tự động trả lời đúng ngôn ngữ câu hỏi hoặc ép tiếng Anh khi bật chế độ `EN`; toàn bộ UI hỗ trợ chuyển đổi VI/EN tức thì.
- **Chọn Model & Chế độ truy xuất:** hỗ trợ chuyển đổi model Gemini và chế độ (`Tự động`, `File Search Store`, `Local BM25 + Gemini`).

### 5.2. Chẩn đoán thiết bị cục bộ & Lịch sử hội thoại
- **Chẩn đoán theo quy tắc không cần Gemini:** hướng dẫn từng bước cho sự cố màn hình đen, mất tín hiệu, player offline, lỗi Wi-Fi và ghép nối kèm nút chọn nhanh và link bài Help Center.
- **Lưu lịch sử SQLite theo trình duyệt/vai trò:** tự mở lại phiên gần nhất trong tab, hỗ trợ xem thêm (`offset`), mở lại, xóa phiên, tự động dọn phiên hết hạn (`HARBOR_HISTORY_DAYS`, mặc định 30 ngày) và ẩn thông tin nhạy cảm (`redact`).
- **Phản hồi & Bản nháp chuyển bộ phận hỗ trợ:** đánh dấu **Đã giải quyết** / **Vẫn gặp lỗi**; khi chưa xử lý xong sẽ tạo sẵn bản tóm tắt sự cố, bước đã thử và nguồn tham khảo có thể chỉnh sửa và sao chép.

### 5.3. Kho kiến thức (Knowledge Base)
- **Tra cứu & phân trang 399 tài liệu OptiSigns:** tìm kiếm theo ID, tiêu đề hoặc BM25; phân trang 30 bài/trang (14 trang) với nút Trước/Sau và số trang rút gọn; xem trước Markdown trực tiếp hoặc mở link gốc.
- **Nạp kiến thức nội bộ (Admin):**
  - **URL công khai:** chống SSRF (chặn IP nội bộ/localhost, ghim IP, kiểm tra lại redirect, giới hạn 2 MiB và văn bản không nén), tự làm sạch HTML → Markdown.
  - **Tải tệp (`.md`, `.txt`, `.html`):** kéo thả hoặc chọn tệp, giới hạn 120.000 ký tự.
  - **Văn bản trực tiếp:** nhập tiêu đề, nội dung và link nguồn tùy chọn.
- **Đồng bộ & Xóa trên File Search Store:** tùy chọn đồng bộ ngay khi nạp hoặc bấm đồng bộ lại từng mục; xóa an toàn cả bản cục bộ lẫn document trên Store.
- **Tùy chỉnh hồ sơ trợ lý (Admin):** đổi tên, nhãn ngắn, mô tả, lời chào hoặc đặt lại mặc định **OptiBot**.

### 5.4. Bảo mật & Vận hành
- **Phân quyền 3 mức:** `guest` (chỉ đọc/hỏi Help Center công khai), `reader` (`HARBOR_CHAT_TOKEN` — hỏi và đọc nguồn nội bộ), `admin` (`HARBOR_ADMIN_TOKEN` — toàn quyền quản trị). Mã chỉ giữ trong RAM trình duyệt.
- **Bảo vệ biên API:** CSP chặt (`default-src 'self'`), `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, giới hạn kích thước request 1 MiB, giới hạn tốc độ 20 lượt chat/phút/IP.
- **Đánh giá & Báo cáo:** bộ test tự động (`tests/`, 97 test offline), đánh giá chất lượng RAG (`evaluate.py`), so sánh truy xuất (`evals/compare_retrieval.py`), báo cáo tỷ lệ giải quyết (`evals/chat_report.py`), Docker (`Dockerfile`, `Dockerfile.web`) và GitHub Actions đồng bộ hằng ngày.

---

## 6. Bảng API chính

| Method & Path | Quyền | Chức năng |
| --- | --- | --- |
| `GET /healthz` | Công khai | Kiểm tra tình trạng sống của server |
| `GET /api/status` | Theo token | Trạng thái API key, Store, danh mục, model, vai trò hiện tại |
| `GET /api/assistant` | Công khai | Lấy hồ sơ trợ lý hiện hành |
| `PUT /api/assistant` | Admin | Cập nhật hoặc đặt lại hồ sơ trợ lý về mặc định `OptiBot` |
| `GET /api/articles?q=&limit=&offset=` | Công khai | Tìm kiếm và phân trang 399 bài Help Center |
| `GET /api/articles/{id}` | Công khai (`c_*` cần Reader/Admin) | Xem trước nội dung Markdown của bài viết |
| `GET /api/knowledge/custom` | Admin | Liệt kê danh sách nguồn tự nạp |
| `POST /api/knowledge/urls` | Admin | Nạp danh sách URL công khai (chống SSRF) |
| `POST /api/knowledge/text` | Admin | Nạp tệp hoặc văn bản nội bộ |
| `POST /api/knowledge/custom/{id}/sync` | Admin | Đồng bộ một nguồn tự nạp lên File Search Store |
| `DELETE /api/knowledge/custom/{id}` | Admin | Xóa nguồn tự nạp cục bộ và trên Store |
| `POST /api/chat` | Công khai hoặc Reader (`HARBOR_CHAT_TOKEN`) | Gửi câu hỏi (chẩn đoán cục bộ hoặc Hybrid RAG + Guardrails) |
| `GET /api/conversations?offset=0` | Theo phiên chat | Liệt kê lịch sử hội thoại gần nhất |
| `GET /api/conversations/{id}` | Theo phiên chat | Tải chi tiết tin nhắn, nguồn và phản hồi |
| `DELETE /api/conversations/{id}` | Theo phiên chat | Xóa một cuộc hội thoại |
| `PUT /api/conversations/{id}/feedback` | Theo phiên chat | Lưu phản hồi `resolved` / `unresolved` cho một lượt trả lời |
