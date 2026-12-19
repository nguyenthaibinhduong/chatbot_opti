# Chạy bộ 399 bài trên macOS

Dùng Terminal trên macOS với zsh. Thực hiện các lệnh trong cùng một cửa sổ. Các lệnh dưới đây thuộc gói Harbor-Notes-Live, có thêm live.py so với bản Starter. Gói này có danh mục, script và test. Markdown được tải trực tiếp từ Help Center.

## 1. Tài khoản và giao diện

1. Đăng nhập [Google AI Studio](https://aistudio.google.com/). Chọn hoặc tạo Google Cloud project riêng cho bài test, ví dụ Harbor Notes.
2. Kiểm tra hạn mức và Billing của project trong AI Studio / Google Cloud Console. Kiểm tra quyền sử dụng model `gemini-3.1-flash-lite` (mặc định nhanh cho chatbot CSKH với `thinking_level="minimal"`; có thể đổi sang `gemini-3.5-flash-lite` hoặc `gemini-4-hydrogen` tùy project) và File Search API trước khi chạy.
3. Mở [AI Studio Prompt / Playground](https://aistudio.google.com/prompts/new_chat). Kiểm tra project và chọn model `gemini-3.1-flash-lite` (hoặc model Gemini hỗ trợ `file_search` mà project cho phép). Đặt cùng tên model cho biến `GEMINI_MODEL` trong Terminal.
4. Mở [API Keys](https://aistudio.google.com/apikey) của chính project, chọn **Create API key**. Giữ giá trị trong trình quản lý mật khẩu. Script cần quyền tạo/quản lý File Search Stores, upload Documents và gọi Interactions API. Không dán khóa vào chat, README, ảnh hoặc video.

## 2. Cài đặt và tải dữ liệu cục bộ

Nếu giải nén bằng Finder, mở Terminal, gõ `cd ` rồi kéo thư mục có main.py vào và nhấn Enter. Hoặc dùng lệnh sau với ZIP trong Downloads và thư mục đích còn trống.

```bash
cd ~/Downloads
unzip Harbor-Notes-Live.zip
cd harbor-notes-live
python3.12 --version
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python main.py --corpus full
python live.py check --expect 399
```

Nếu thiếu Python 3.12, cài qua Homebrew bằng `brew install python@3.12` hoặc dùng [trình cài Python](https://www.python.org/downloads/macos/). Lệnh check chỉ kiểm tra tệp cục bộ. Mốc tham chiếu 18/12/2026 là 399 bài en-us, 819 phần tải lên. Nếu số bài đã thay đổi, kiểm tra data/catalog.csv và bài 360051014713 trước khi điều chỉnh số sau --expect. Không tạo bài giả, không cắt mất bài mới để ép số đếm.

## 3. Tạo hoặc tìm kho (File Search Store)

Nhập từng lệnh sau. Dán khóa khi Terminal hiện lời nhắc rồi nhấn Enter. Ký tự không hiện khi nhập. Các biến chỉ tồn tại trong Terminal này. (Script cũng hỗ trợ biến cũ `API_KEY` và `VECTOR_STORE_ID` để tương thích ngược, nhưng khuyến nghị dùng `GEMINI_API_KEY` và `FILE_SEARCH_STORE_NAME`).

```bash
read -rs "GEMINI_API_KEY?Gemini API key (hidden): "
echo
export GEMINI_API_KEY
export GEMINI_MODEL=gemini-3.1-flash-lite
export CORPUS=full
unset FILE_SEARCH_STORE_NAME
python live.py create --expect 399
cat runs/store.txt
```

Nếu dán khóa từ clipboard, hãy thay nội dung clipboard trước lúc quay phim. Script tìm lại File Search Store được quản lý có `display_name=harbor-notes-v1-full`. Nếu không tìm thấy, nó tạo kho mới có `display_name=harbor-notes-v1-full` bằng API và trả về tên tài nguyên dạng `fileSearchStores/...`. Lệnh tạo chưa gửi tài liệu. Đừng tạo kho trống bằng UI rồi truyền tên bất kỳ. Khi có nhiều kho phù hợp, đặt `FILE_SEARCH_STORE_NAME` thành tên `fileSearchStores/...` đã chọn và chạy lại create.

## 4. Upload và xác minh

```bash
export FILE_SEARCH_STORE_NAME="$(cat runs/store.txt)"
python live.py upload --expect 399
cat runs/upload.json
python live.py verify
```

- Upload đọc chính các bài đã chuẩn hóa, kiểm hash và gọi `file_search_stores.upload_to_file_search_store` với `chunking_config` (`white_space_config`: `max_tokens_per_chunk=512`, `max_overlap_tokens=0`) và `custom_metadata`. Mã nằm trong `sync_store.py`. Các phần được xử lý tuần tự và poll operation tới khi hoàn tất, có log sau bài đầu và mỗi 5 bài. Giữ máy thức bằng cách thêm `caffeinate -i` trước lệnh upload nếu cần.
- Nếu bị ngắt, đợi phần đang xử lý hoàn tất rồi chạy lại cùng lệnh với cùng kho. Document đã ở trạng thái `STATE_ACTIVE` trùng mã bài, hash và số thứ tự sẽ được dùng lại. Mỗi lần chỉ chạy một tiến trình đồng bộ trên kho.
- Nếu thành công, `status=completed` và `chunks_active=chunks_prepared`. Lần đầu với kho rỗng dự kiến added=399 và files_uploaded=819. Lần thứ hai khi dữ liệu không đổi dự kiến skipped=399 và files_uploaded=0. Đây là số phần do ứng dụng tạo.
- Verify đọc toàn bộ danh sách document từ File Search Store và so `custom_metadata` với danh mục. Kiểm tra `inventory_ok=true`, `complete_articles=399`, `matching_parts=819`, `unexpected_entries=0`. Sau đó nó chạy một lượt `interactions.create` với công cụ `file_search` (`top_k=5`) hỏi thử câu YouTube. Kỳ vọng `youtube_in_top5=true`. Kết quả ở runs/verification.json.
- Nếu có file thừa hoặc thiếu, xem statuses, missing_articles, tên kho và phiên bản dữ liệu. Đợi quá trình lập chỉ mục ổn định rồi xác minh lại. Khi đổi bài, script xóa (`force=True`) bản cũ thuộc ứng dụng sau khi tất cả phần mới đã xong. Bài biến mất hoàn toàn được giữ lại để kiểm tra thủ công.

## 5. Google AI Studio và ảnh chụp

Chạy `pbcopy < resources/prompt.txt`. Trong Google AI Studio, chọn đúng project và model (`gemini-3.1-flash-lite` hoặc model hỗ trợ File Search). Dán nguyên văn vào trường **System Instructions**. Giữ nguyên nội dung theo đề. Bật công cụ **File Search** (nếu UI hỗ trợ chọn File Search Store) và chọn kho đã tạo ở bước 3 (`runs/store.txt`). Tắt Google Search / Grounding web và các công cụ khác.

Trong tin nhắn User, hỏi chính xác **How do I add a YouTube video?**. Kiểm tra các bước Files/Assets → Apps → YouTube, dán URL và Save. Kiểm tra dòng Article URL: trỏ tới [bài YouTube](https://support.optisigns.com/hc/en-us/articles/360051014713). Mở link, so sánh các bước và chụp màn hình thật với Shift + Command + 4. Nếu UI chưa chọn được store trực tiếp, dùng `python chat.py` để kiểm tra API và trích dẫn thực tế.

## 5b. Chạy Web Chatbot & Quản lý Kho Kiến Thức (OptiBot)

Xem thêm sơ đồ luồng kiến trúc, bản đồ module và danh sách tính năng chi tiết tại [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

Giao diện web CSKH chạy bằng một lệnh Python duy nhất và tự động đọc khóa từ `.env` hoặc biến môi trường Terminal (không nhập khóa lên trình duyệt khi quay màn hình):

```bash
# Cách 1: tạo .env từ .env.sample rồi điền GEMINI_API_KEY (không commit .env)
cp -n .env.sample .env
# Cách 2: dùng trực tiếp biến môi trường đã export trong Terminal
python app.py
```

<a id="quyen-web"></a>

### Quyền truy cập web

Mở `http://127.0.0.1:8000`. Nút **Đăng nhập** nhận mã riêng của ứng dụng. **Không nhập GEMINI_API_KEY vào trình duyệt.** Mã chỉ nằm trong bộ nhớ trang. Khi tải lại trang hoặc đăng xuất, mã truy cập được xóa khỏi bộ nhớ. Hãy đăng nhập lại để mở lịch sử nội bộ. Tin nhắn đã lưu vẫn còn trên máy chủ.

| Cấu hình | Quyền |
|---|---|
| Không có mã | Xem hồ sơ và danh mục công khai. Hỏi đáp Help Center nếu chưa đặt `HARBOR_CHAT_TOKEN`. |
| `HARBOR_CHAT_TOKEN` | Tùy chọn. Khi đặt, chat yêu cầu đăng nhập. Người đọc có thể hỏi và xem trước tài liệu nội bộ, không có quyền quản trị. |
| `HARBOR_ADMIN_TOKEN` | Quản lý hồ sơ, nạp, xem, đồng bộ và xóa nguồn. Để trống sẽ khóa thao tác quản trị cho mọi người. |

Tạo mã ngẫu nhiên riêng cho mỗi quyền cần dùng bằng `python -c 'import secrets; print(secrets.token_urlsafe(32))'`. Thêm từng biến vào `.env` hiện tại theo [.env.sample](.env.sample) rồi khởi động lại web. Không đưa mã vào Git, ảnh chụp hay tham số URL. Khi gọi API dùng tiêu đề `Authorization: Bearer <mã>`. Các mã này dùng chung cho một không gian làm việc, chưa tách người dùng và tổ chức.

- **Trò chuyện** có ngăn RAG để xem nguồn, kiểm tra trích dẫn, đổi mô hình và chọn chế độ. Tự động ưu tiên tài liệu mới khớp câu hỏi nhưng chưa lên Store. Tìm kiếm cục bộ vẫn dùng Gemini để soạn câu trả lời. Mỗi IP được gửi tối đa 20 yêu cầu chat trong 60 giây trên mỗi tiến trình.
- **Kho kiến thức** cho phép quản trị viên nạp URL công khai, tệp Markdown, văn bản hoặc HTML. Giới hạn 120.000 ký tự, trang tải qua URL tối đa 2 MiB và yêu cầu phản hồi không nén. Toàn bộ phần thân yêu cầu API tối đa 1 MiB. Nếu đồng bộ thất bại, vào **Nguồn tự nạp → Đồng bộ** để thử lại.
- **Dữ liệu** nằm tại `data/assistant.json`, `data/custom/` và `data/custom_sources.json`. Hồ sơ trợ lý hiển thị công khai. Người có mã nội bộ có quyền đọc toàn bộ kho tự nạp. Gemini nhận câu hỏi và phần tài liệu liên quan khi trả lời, kể cả khi chưa đồng bộ tệp lên Store.
- **Docker** dùng `Dockerfile.web`, truyền mã bằng biến môi trường và gắn ổ bền vững ghi được tại `/app/data`. Giữ một tiến trình web khi dùng tệp. Khi triển khai bên ngoài máy cá nhân, dùng HTTPS và kiểm soát hạn mức tại cổng API.

<a id="chan-doan"></a>

### Chẩn đoán thiết bị và lịch sử hội thoại

1. Chọn **Chẩn đoán thiết bị** hoặc nhập “Màn hình Lobby bị đen vào thứ Bảy”. Chọn **Online → Schedule → Không có sự kiện → None** để xem cách xử lý khoảng trống trong lịch. Thử **Offline** để kiểm tra nguồn, mạng và ứng dụng. Bạn cũng có thể mô tả trực tiếp “TV không có tín hiệu”, “Thiết bị không kết nối được Wi-Fi” hoặc “Không ghép nối được”. Không gửi mã ghép nối thật.
2. Bot hỏi theo mô tả của bạn, mỗi lần một câu. Các nhánh này chạy bằng quy tắc trên máy chủ và dẫn tới bài Help Center liên quan, kể cả khi chưa có khóa Gemini. Bot chưa kết nối thiết bị, chưa đọc được trạng thái thật và không tự thay đổi cấu hình. Câu hỏi ngoài các nhánh này vẫn theo luồng tra cứu Gemini.
3. Nhấn **Đã giải quyết** hoặc **Vẫn gặp lỗi** để đánh giá câu trả lời gần nhất. Với sự cố còn tồn tại, bạn có thể sửa và sao chép bản tóm tắt. Ứng dụng không gửi thông tin cho bộ phận hỗ trợ. Các sửa đổi trong bản nháp chỉ ở bộ nhớ trang.
4. **Mới** mở cuộc trò chuyện riêng. Trong **Lịch sử trò chuyện**, chọn tiêu đề để tiếp tục hoặc nút **×** để xóa cả cuộc và phản hồi. Khi tải lại cùng tab, trang mở lại cuộc đang chọn nếu vẫn có quyền. Trên điện thoại, chạm tiêu đề lịch sử để mở danh sách.

**Phạm vi lưu trữ.** Web tự tạo `data/chat.sqlite3` khi truy cập lịch sử. SQLite lưu nội dung các cặp hỏi và trả lời thành công, nguồn, phản hồi, thời điểm, số token nếu có và trạng thái chẩn đoán. Khi tiếp tục một cuộc, máy chủ lấy 8 tin nhắn gần nhất từ SQLite làm ngữ cảnh, kể cả khi chuyển từ chẩn đoán sang Gemini. Thông tin đăng nhập của trình duyệt không nằm trong tin nhắn. Dữ liệu lưu ở dạng văn bản, chỉ đưa thông tin phù hợp vào chat và bảo vệ cả tệp lẫn bản sao lưu.

- Mỗi lịch sử gắn với cookie HttpOnly của trình duyệt, vai trò và mã truy cập tương ứng. Một người khác dùng chung hồ sơ trình duyệt và quyền có thể xem cùng lịch sử. Xóa cookie hoặc đổi mã sẽ mất quyền mở lại các cuộc cũ. Không có đồng bộ đa thiết bị.
- `HARBOR_HISTORY_DAYS` mặc định là 30, giới hạn 1–365 ngày từ tin nhắn cuối. Các cuộc hết hạn được dọn trong lần truy cập cơ sở dữ liệu kế tiếp. Với Docker, gắn ổ lưu trữ bền vững ở `/app/data`. Một máy dùng một tiến trình web.
- Chạy `python -m evals.chat_report` trên máy chủ để xem tổng hợp toàn bộ phiên còn hạn. Nếu thiết lập thời hạn khác mặc định, đặt cùng biến môi trường khi chạy lệnh. Báo cáo chỉ tính tỷ lệ giải quyết trên câu có phản hồi. Độ trễ đo phần xử lý trả lời, số token dựa trên dữ liệu mô hình trả về.

**Tích hợp API.** Dùng cùng một trình khách giữ cookie qua các lần gọi. Gửi `POST /api/chat` với `question` để tạo cuộc mới. Câu trả lời trả về `session_id`, `version`, `message_id` và có thể kèm `suggestions`. Gửi lại `session_id` cùng `version` mới nhất cho lượt tiếp theo. Khi gặp HTTP 409, tải lại lịch sử trước khi gửi tiếp. Không cần gửi lại nội dung các lượt cũ.

| Đường dẫn | Chức năng |
|---|---|
| `GET /api/conversations?offset=0` | Liệt kê 50 cuộc gần nhất thuộc người xem |
| `GET /api/conversations/{id}` | Xem các tin nhắn, nguồn và phản hồi |
| `PUT /api/conversations/{id}/feedback` | Gửi `message_id` của trợ lý và `feedback` bằng `resolved` hoặc `unresolved` |
| `DELETE /api/conversations/{id}` | Xóa cuộc trò chuyện và các tin nhắn liên quan |

Chạy `python -m evals.compare_retrieval` để so sánh hai bộ tìm kiếm cục bộ. Xem [lộ trình chẩn đoán, đọc trạng thái và tạo lịch có xác nhận](docs/implementation_plan.md).

## 6. Test thật và đọc kết quả

```bash
python evaluate.py --live --suite smoke
python live.py report
```

Sau 6 ca, kiểm tra kết quả. Nếu lỗi quyền, quota, model hoặc sai kho, xử lý xong rồi chạy tiếp.

```bash
python evaluate.py --live --suite full
python live.py report
```

Bộ full chạy lại cả 6 câu thử nhanh trong số 30 câu. Hai lệnh đánh giá cộng lại là 36 lượt hỏi, chưa gồm Playground. Lệnh report không gọi API. Nó chọn lần chạy live gần nhất, bỏ qua replay và in đường dẫn results.csv. Mở file bằng Numbers hoặc Excel. Trong cùng thư mục còn có summary.json và round1.jsonl. Muốn thử độ ổn định, dùng `--repeat 3` sau khi xem chi phí.

| Trường | Cách đọc |
|---|---|
| mode, suite, total | Với lần chạy đủ, cần live, full và 30. |
| checks_pass | Số câu qua các quy tắc định dạng, nguồn và từ khóa. Đọc tay câu quan trọng để xác nhận ý nghĩa. |
| hit_at_5_count / retrieval_cases | Số câu có ít nhất một ID kỳ vọng trong 5 kết quả đầu. Tập full có 24 câu cần tài liệu và 6 câu giới hạn. |
| errors | Lỗi khi chạy, bao gồm lỗi API. Xem http_status, api_code trong JSONL. |
| issues | retrieval_miss là thiếu nguồn kỳ vọng. missing_expected_citation là thiếu URL mong đợi. citation_not_retrieved là dẫn bài không nằm trong danh sách truy xuất. |
| tokens, latency_ms | Token và thời gian của các lượt có dữ liệu. Xem Usage của project để tính chi phí thực. |

Bộ chấm yêu cầu dòng nguồn dạng văn bản thuần. Nếu model bọc URL bằng cú pháp Markdown hoặc trả lời bằng từ đồng nghĩa, có thể bị gắn cờ dù nội dung đúng. Kiểm tra câu gốc, URL thật và tài liệu đã truy xuất, ghi rõ đánh giá thủ công. Giữ bằng chứng thô. Không thay câu trả lời bằng dữ liệu mẫu.

## 7. Khắc phục nhanh

- HTTP 401 hoặc 403 (`PERMISSION_DENIED` / `UNAUTHENTICATED`) → kiểm tra `GEMINI_API_KEY` còn hiệu lực, đúng Google Cloud project và đã bật Generative Language API.
- HTTP 404 (`NOT_FOUND`) → đối chiếu tên model (`GEMINI_MODEL=gemini-3.1-flash-lite`) và tên File Search Store (`fileSearchStores/...`). Kho của project khác không truy cập được.
- HTTP 429 (`RESOURCE_EXHAUSTED`) → phân biệt giới hạn tốc độ (rate limit) với hết hạn mức / chưa bật Billing trên Google Cloud project. Nếu rate limit, đợi rồi chạy lại.
- Lỗi `No completed live run` → chạy evaluate.py với --live tới khi có summary. Bộ mẫu --replay chỉ thử bộ chấm.
- Nếu mở Terminal mới, trở về thư mục dự án, kích hoạt môi trường và khai báo lại `GEMINI_API_KEY`, `GEMINI_MODEL` và `FILE_SEARCH_STORE_NAME`. Không cần tạo kho mới. Kết thúc bằng `unset GEMINI_API_KEY` nếu muốn xóa khóa khỏi phiên hiện tại.

## 8. Triển khai lên Render

Repo có sẵn [render.yaml](render.yaml) (Blueprint), [Dockerfile.web](Dockerfile.web) và [docker-web-start.sh](docker-web-start.sh).

1. Commit và push các tệp trên (kèm thư mục `kb/`, `assistant/`, `web/`, `static/js/`) lên GitHub/GitLab. Không commit `.env` hay `data/`.
2. Trên Render Dashboard chọn **New → Blueprint**, kết nối repo rồi xác nhận dịch vụ `optibot`.
3. Render hỏi các biến `sync: false`: nhập `GEMINI_API_KEY`; nhập `FILE_SEARCH_STORE_NAME` (nội dung `runs/store.txt`) nếu đã tạo kho, để trống sẽ chạy Local BM25 + Gemini; `HARBOR_CHAT_TOKEN` để trống nếu cho phép khách chat tự do.
4. `HARBOR_ADMIN_TOKEN` do Render tự sinh. Mở **Environment** của dịch vụ để xem giá trị, dùng nút **Đăng nhập** trên web để vào quyền quản trị.
5. Khi deploy xong, mở `https://<tên-dịch-vụ>.onrender.com` và kiểm tra `/healthz` trả về `{"ok":true}`.

**Luồng build.** `Dockerfile.web` chạy `python main.py --corpus full` (không cần API key) để tải 399 bài Help Center vào `seed/`, vì `data/` không nằm trong Git. Mỗi lần khởi động, `docker-web-start.sh` chép `seed/en-us` và `seed/catalog.csv` vào `data/` rồi chạy một tiến trình `uvicorn` trên cổng `$PORT`. Nếu Help Center không truy cập được, build sẽ thất bại thay vì chạy với kho rỗng. Muốn cập nhật bài mới, chọn **Manual Deploy → Deploy latest commit** (hoặc **Clear build cache & deploy** nếu Render dùng lại lớp cũ).

**Lưu ý vận hành.**

- Gói `free` không có ổ đĩa bền vững và ngủ sau khoảng 15 phút không có truy cập. Lịch sử chat (`data/chat.sqlite3`), nguồn tự nạp và hồ sơ trợ lý sẽ mất khi khởi động lại. Nguồn đã đồng bộ lên File Search Store vẫn còn trên Store. Muốn giữ dữ liệu, đổi `plan` sang gói trả phí và bỏ comment khối `disk` (gắn tại `/app/data`). Container chạy bằng user `10001`; sau lần deploy đầu có ổ đĩa, thử nạp một nguồn và gửi một câu chat để xác nhận ổ đĩa ghi được.
- Giữ **một instance**. Giới hạn tốc độ và SQLite nằm trong tiến trình, không chia sẻ giữa nhiều instance.
- Render kết thúc HTTPS tại proxy. Ứng dụng hiện không tin header chuyển tiếp nên: (a) giới hạn 20 câu/phút có thể áp chung cho mọi người dùng đi qua cùng địa chỉ proxy; (b) cookie lịch sử `harbor_chat` không gắn cờ `Secure`, dù vẫn đi qua HTTPS tới trình duyệt. Bật `--proxy-headers` sẽ sửa (b) nhưng làm giới hạn tốc độ dựa vào `X-Forwarded-For` mà client có thể giả mạo, nên chưa bật mặc định.
- Không dùng `GEMINI_API_KEY` làm mã đăng nhập web. Khi cần đổi mã, cập nhật trong tab Environment rồi deploy lại.

### Nguồn tra cứu

[Gemini API Quickstart](https://aistudio.google.com/docs/get-started) · [File Search](https://aistudio.google.com/docs/file-search) · [Interactions API](https://aistudio.google.com/docs/interactions-overview) · [Gemini 4 Hydrogen](https://aistudio.google.com/docs/models/gemini-4-hydrogen) · [Giá API](https://aistudio.google.com/docs/pricing) · [Quản lý API Keys](https://aistudio.google.com/docs/api-key)
