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

## 5b. Chạy Web Chatbot & Quản lý Kho Kiến Thức (Trợ lý OptiCare AI)

Giao diện web CSKH chạy bằng một lệnh Python duy nhất và tự động đọc khóa từ `.env` hoặc biến môi trường Terminal (không nhập khóa lên trình duyệt khi quay màn hình):

```bash
# Cách 1: tạo .env từ .env.sample rồi điền GEMINI_API_KEY (không commit .env)
cp .env.sample .env
# Cách 2: dùng trực tiếp biến môi trường đã export trong Terminal
python app.py
```

Mở trình duyệt tại `http://127.0.0.1:8000`, gồm 2 phần trên cùng một trang web:
- **Trò chuyện với trợ lý**: Hiển thị thẻ mô tả trợ lý (cho phép **Sửa tên & mô tả trợ lý** trực tiếp trên giao diện, lưu vào `data/assistant.json`), 4 kịch bản demo (`YT01`, `YT02`, `SC01`, `NO01`), gợi ý nối tiếp `SC02`, và ngăn **Chi tiết RAG** mở ra khi cần kiểm tra Guardrail, độ trễ, tokens, hoặc đổi model.
- **Quản lý kho kiến thức**: Cho phép dán **Link URL công khai**, tải tệp (`.md`, `.txt`, `.html`) hoặc dán văn bản để AI học ngay lập tức (lưu riêng ở `data/custom/`, không ảnh hưởng mốc 399 bài của `live.py`, hỗ trợ đồng bộ lên Gemini File Search Store khi có `FILE_SEARCH_STORE_NAME`), cùng công cụ tìm kiếm & xem trước toàn bộ 399 bài Help Center chuẩn.
- Khi cần đóng gói web lên Cloud Run, dùng `Dockerfile.web`.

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

### Nguồn tra cứu

[Gemini API Quickstart](https://aistudio.google.com/docs/get-started) · [File Search](https://aistudio.google.com/docs/file-search) · [Interactions API](https://aistudio.google.com/docs/interactions-overview) · [Gemini 4 Hydrogen](https://aistudio.google.com/docs/models/gemini-4-hydrogen) · [Giá API](https://aistudio.google.com/docs/pricing) · [Quản lý API Keys](https://aistudio.google.com/docs/api-key)
