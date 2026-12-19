# Lộ trình OptiCare từ tra cứu đến xử lý yêu cầu

**Đã triển khai P1 chẩn đoán có hướng dẫn và P2 lưu lịch sử, phản hồi trên SQLite.** Một cuộc hội thoại tốt phải giúp người dùng xác định được nguyên nhân có bằng chứng, biết bước cần làm và có cách kiểm tra kết quả. Chỉ mở quyền thay đổi lịch hoặc nội dung sau khi hệ thống nhận diện được người dùng, thiết bị và phạm vi tài khoản.

## Mốc hiện tại

Web lưu hội thoại, nguồn, trạng thái chẩn đoán và phản hồi ở `data/chat.sqlite3`. Hồ sơ và tài liệu tự nạp vẫn nằm ở `data/`. Máy chủ đọc lại tối đa 8 tin nhắn khi tiếp tục một cuộc. Xem [hướng dẫn thử chẩn đoán và quản lý lịch sử](../HUONG-DAN.md#chan-doan). Chưa có kết nối tài khoản OptiSigns hay thao tác điều khiển thiết bị.

- Khách tra Help Center. Người đọc nội bộ có thể hỏi về tài liệu tự nạp. Quản trị viên có thể sửa hồ sơ, thêm, đồng bộ và xóa nguồn. [Hướng dẫn bật quyền](../HUONG-DAN.md#quyen-web).
- Chế độ Tự động ưu tiên bản cục bộ khi tìm thấy tài liệu liên quan chưa đồng bộ trong 5 kết quả đầu. Nếu không có kết quả phù hợp ở chế độ cục bộ, bot hỏi thêm thông tin và bỏ qua lần gọi mô hình. BM25 chỉ tìm bài, phần tổng hợp câu trả lời vẫn dùng Gemini.
- Tìm kiếm cục bộ bổ sung từ khóa Anh–Việt, ưu tiên tiêu đề và lấy đoạn liên quan trong bài dài. Câu hỏi có dấu hiệu hỏi tiếp được ghép với câu hỏi trước. Đây là quy tắc từ khóa, có thể nhận sai khi người dùng đổi chủ đề.
- Web chỉ tạo liên kết trích dẫn khớp danh mục và nằm trong 5 mã bài đầu. Trong chế độ Store, mã bài được suy ra từ chú thích của mô hình. Danh sách này có thể thiếu các đoạn đã truy xuất. Nhãn kiểm tra chỉ phản ánh định dạng và đối chiếu nguồn, chưa chứng minh từng khẳng định đúng.

### Kết quả đo cục bộ

Chạy `python -m evals.compare_retrieval` tại thư mục dự án sau khi chuẩn bị đủ bài. Hai bộ tìm kiếm cùng dùng 399 bài tiếng Anh. Hit@5 đếm câu có ít nhất một bài kỳ vọng trong 5 kết quả đầu. MRR@5 lấy trung bình nghịch đảo vị trí bài đúng đầu tiên, tính 0 nếu trượt.

| Bộ câu hỏi | Tìm kiếm | Đúng vị trí đầu | Hit@5 | MRR@5 |
|---|---|---:|---:|---:|
| 24 câu có mã bài kỳ vọng trong `evals/cases.json` | BM25 gốc | 15/24 | 20/24 | 0,6840 |
| Cùng 24 câu | Web mới | 16/24 | 23/24 | 0,7597 |
| 10 ví dụ tiếng Việt bổ sung | BM25 gốc | 0/10 | 0/10 | 0,0000 |
| Cùng 10 ví dụ | Web mới | 8/10 | 10/10 | 0,9000 |

Các câu trên đã được xem khi phát triển. Cần một bộ câu hỏi độc lập trước khi ước lượng chất lượng trên khách hàng thật. Phép đo không chạy Gemini, không chấm độ đúng câu trả lời và loại 6 câu ngoài phạm vi không có mã bài kỳ vọng. **SC04** vẫn trượt khi hỏi lịch dùng chung ở hai múi giờ. Nên thử xếp hạng lại bằng tiêu đề mục và kiểm tra riêng đoạn nêu quy tắc múi giờ.

## P1 đã triển khai · Chẩn đoán có hướng dẫn

**Tình huống mẫu** — “Màn hình Lobby bị đen vào thứ Bảy.”

1. Nếu chưa biết trạng thái, hỏi “Trong mục Screens, Lobby đang Online hay Offline?” và đưa đường dẫn hướng dẫn.
2. Nếu Offline, kiểm tra thời điểm cập nhật cuối, nguồn điện, mạng và trạng thái trình phát. Nếu Online, kiểm tra nội dung được gán, lịch theo giờ địa phương, khoảng trống và Default Content.
3. Nếu người dùng trả lời “Chỉ bị cuối tuần”, giữ thiết bị đang xét và các bước đã thử. Khi tích hợp danh sách thiết bị thật ở P3, cần cho chọn địa điểm nếu có nhiều thiết bị trùng tên.
4. Kết thúc bằng bước xác minh. Nếu chưa khắc phục được, tạo bản tóm tắt gồm hiện tượng, thời điểm, thiết bị, nguồn và bước đã thử để người dùng duyệt trước khi chuyển hỗ trợ.

Bot cũng hướng dẫn khi TV báo mất tín hiệu, trình phát mất Wi-Fi hoặc không ghép nối được. Các nhánh kiểm tra chạy bằng quy tắc Anh–Việt trong `diagnosis.py`, hỗ trợ cả một số câu không dấu. Hệ thống không đọc được thiết bị hoặc xác minh những gì khách đã thử. Cần mở rộng bộ tình huống theo phản hồi thực tế và kiểm thử thêm lỗi gõ, đổi chủ đề, chỉ dẫn độc hại trong tài liệu.

## P2 đã triển khai · Lịch sử và phản hồi

- `chat_sessions` lưu thông tin phiên, phiên bản và bước chẩn đoán. `chat_messages` lưu từng lượt, nguồn, chỉ số và phản hồi. Ghi cặp tin nhắn trong một giao dịch và từ chối cập nhật trên phiên bản cũ.
- Người dùng có thể mở, tiếp tục hoặc xóa cuộc trò chuyện, chọn **Đã giải quyết** hoặc **Vẫn gặp lỗi**. Bản tóm tắt hỗ trợ có thể chỉnh sửa, chỉ sao chép khi người dùng chọn.
- Lịch sử phân tách bằng trình duyệt và quyền truy cập trong một không gian làm việc. Thời hạn mặc định là 30 ngày từ tin nhắn cuối. Cookie dùng HttpOnly, SameSite Strict và Secure trên HTTPS theo [hướng dẫn quản lý phiên của OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html).
- `python -m evals.chat_report` thống kê phản hồi, câu lặp, lượt đánh dấu đã giải quyết, token và độ trễ p95. Chưa có tính phí theo giá từng mô hình.

## P3 tiếp theo · Gắn danh tính và đọc dữ liệu thật

- Thay mã dùng chung bằng đăng nhập cá nhân. Máy chủ lấy người dùng, tổ chức và quyền từ phiên xác thực. Giới hạn truy vấn, tài liệu và lịch sử theo tổ chức. Tách kho riêng khi dữ liệu có mức nhạy cảm khác nhau.
- Chuyển SQLite sang PostgreSQL trước khi chạy nhiều bản sao. Thêm `pending_actions` và `audit_logs` cho thao tác nghiệp vụ, che thông tin nhạy cảm trong log. Chuyển hàng đợi đồng bộ và hạn mức dùng chung ra khỏi bộ nhớ tiến trình.
- Tạo lớp kết nối nghiệp vụ với `list_devices`, `get_device_status`, `list_assets`, `list_schedules`. Ban đầu dùng dữ liệu giả lập có nhãn rõ ràng, sau đó đối chiếu API và quyền truy cập thật. Thiết bị, tài sản và lịch lấy từ hệ thống nguồn. Không suy ra trạng thái trực tiếp từ bài hướng dẫn.
- Mỗi kết quả đọc kèm thời điểm và múi giờ. Nếu API lỗi hoặc dữ liệu cũ, bot nói rõ phần chưa xác minh. Bắt đầu bằng chẩn đoán chỉ đọc, giới hạn số lần gọi công cụ, thời gian chờ và chi phí mỗi lượt.

**Điều kiện nghiệm thu** — Bộ kiểm thử hai tổ chức không có lượt đọc chéo. Bot phân biệt được trạng thái đã đọc, nguyên nhân giả định và dữ liệu còn thiếu. Khi dịch vụ mất kết nối, bot không khẳng định đã kiểm tra thiết bị.

## P4 và P5 · Hành động có xác nhận và kiểm toán

Thử trước với yêu cầu “Phát playlist Sale trên Lobby từ 09:00 đến 17:00 thứ Hai đến thứ Sáu, ngoài giờ hiện logo”. Mở lần lượt tạo bản nháp lịch, gán nội dung, thêm asset, rồi ghép thiết bị.

| Bước | Trách nhiệm của máy chủ |
|---|---|
| Chuẩn bị | Kiểm tra quyền, ID, múi giờ IANA, ngày hiệu lực, trùng lịch, nội dung mặc định và quyền sử dụng asset. Hỏi lại nếu còn thiếu. |
| Xem trước | Lưu bản nháp có thời hạn với người tạo, tổ chức, dữ liệu trước và sau, phiên bản tài nguyên, mã chống lặp. Hiện rõ màn hình chịu ảnh hưởng và ví dụ ngoài giờ. |
| Duyệt hoặc hủy | Chỉ nhận xác nhận từ người có quyền trong giao diện. Lời nói của mô hình, nội dung tài liệu và lịch sử chat không cấp quyền. Sửa tham số phải duyệt lại. |
| Thực thi | Kiểm tra lại quyền, thời hạn và xung đột. Chuyển trạng thái một lần trong giao dịch. Nếu kết quả gọi API chưa rõ, đối soát trước khi thử lại. |
| Xác minh | Đọc lại lịch và nội dung đã gán, báo từng bước thành công hoặc thất bại. Chỉ báo đang phát nếu có dữ liệu từ thiết bị. Ghi nhật ký đã che bí mật. |

**Điều kiện nghiệm thu** — Không có lượt ghi khi chưa duyệt, khi đã hủy hoặc hết hạn, khi đổi tổ chức hay khi lịch vừa bị sửa. Nhấn duyệt hai lần chỉ tạo một thay đổi. Kiểm thử riêng việc chọn công cụ, tham số, xung đột giờ, lỗi từng phần và khôi phục sau mất kết nối.

## Trước khi đưa ra Internet

Chạy một tiến trình web khi còn dùng tệp và khóa trong bộ nhớ. Lưu `data/` trên ổ bền vững, giới hạn kết nối đi ra ở tầng mạng, dùng HTTPS và đặt hạn mức theo người dùng tại cổng API. Hạn mức trong ứng dụng chỉ tính theo IP trên từng tiến trình. Xác minh bộ lọc dữ liệu bằng kho thử riêng trước khi dùng tài liệu nhạy cảm. Với kho có từ trước, kiểm kê các bản cũ có thể đã mất mã tham chiếu trước khi áp dụng bản sửa. Không tự động xóa tài liệu chưa xác định chủ sở hữu.

Cơ sở triển khai gồm [kiểm soát quyền và luồng thao tác của OWASP](https://cheatsheetseries.owasp.org/cheatsheets/REST_Security_Cheat_Sheet.html), [phòng ngừa SSRF của OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html), [xác thực tên miền với urllib3](https://urllib3.readthedocs.io/en/stable/advanced-usage.html#custom-sni-hostname) và [bộ lọc metadata của Gemini File Search](https://aistudio.google.com/docs/file-search).
