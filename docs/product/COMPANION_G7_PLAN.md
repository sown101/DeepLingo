# Kế hoạch G7: tính lời nói là bằng chứng đã học

Trạng thái: **bản nháp chờ chủ dự án quyết định (2026-10-17)**. Chưa có mã, schema, chính sách hay cấu
hình nào thay đổi. Quyết định đề xuất nằm trong [ADR-023](../architecture/adr/023-spoken-production-evidence.md)
(PROPOSED). G7 là pha P4 của [tầm nhìn sản phẩm](PRODUCT_VISION.md) và bước cuối của
[kế hoạch người đồng hành](COMPANION_AGENT_PLAN.md). Giá trong tài liệu là ước tính tháng 10/2026, phải
kiểm tra lại trên trang giá chính thức trước khi đặt ngân sách.

## 1. G7 là gì

Hiện nay mọi phần nói (shadowing, JAM, companion, realtime) đều **chỉ để luyện**
([ADR-014](../architecture/adr/014-speaking-practice.md)): nói đúng hay sai cũng không thay đổi mức
thuộc từ, kỹ năng hay lịch ôn. Vì vậy thang "biết dùng" chỉ ghi nhận được tới bậc 4 (dùng có hướng dẫn,
bằng cách gõ câu); bậc 5–6 (dùng tự do, dùng ở tình huống mới) chưa bao giờ được tính.

G7 cho phép **một phần lời nói được tính là Evidence**, có kiểm soát. Đây là thay đổi về quyền quyết
định trạng thái học, nên cần ADR mới và phải sửa một dòng trong [hiến pháp dự án](../../AGENTS.md)
(dòng về Speech) trong cùng một thay đổi được duyệt.

## 2. Hiện trạng liên quan (đã kiểm tra, 2026-10-17)

- **Đã có sẵn đường tính điểm cho câu tự đặt:** chế độ ôn `PRODUCTION_PROMPT` tạo bài `SENTENCE_BUILD`.
  Học viên gõ câu; backend ghi Attempt bất biến (ADR-009), chấm ngữ nghĩa có cấu trúc chặt, rồi
  `SemanticEvidencePolicy` chấp nhận Evidence chiều PRODUCTION khi độ tin cậy từ 0,7, từ chối khi
  "không chắc", lỗi hoặc tin cậy thấp.
- **Đã có nhận dạng giọng nói phía server** (ADR-014): Azure Speech và phiên âm qua LLM.
- **Chiều `SPEAKING` và `PRONUNCIATION` đã có trong mô hình** nhưng chưa có gì nuôi.
- Vì vậy G7 **không cần pipeline chấm mới**: chỉ cần cho phép trả lời bài `SENTENCE_BUILD` bằng giọng
  nói, và phiên âm của server trở thành câu trả lời.

## 3. Rủi ro riêng của lời nói

| Rủi ro | Ví dụ | Cách chặn đề xuất |
|---|---|---|
| Nhận dạng sai | Máy nghe "I went" thành "I want", học viên bị chấm sai oan hoặc đúng oan | Ngưỡng tin cậy phiên âm; dưới ngưỡng thì không tính SPEAKING |
| Không phải tự nói | Đọc to câu mẫu vừa hiện, phát giọng máy (TTS) vào mic | Mở câu mẫu thì không tính SPEAKING; câu gần trùng chữ đã hiện thì không tính; trọng số thấp; tối đa 1 lần/từ/ngày |
| Điểm phát âm chưa hiệu chuẩn | Azure chấm giọng người mới thấp hoặc thất thường | Chưa tính PRONUNCIATION trong G7 |
| Nhà cung cấp lỗi | Phiên âm hết thời gian chờ | Báo lỗi thử lại, không tạo Attempt, không tính là học viên sai |
| Gửi lại sau khi mạng chập chờn | Gửi lại cùng câu trả lời, phiên âm lần hai ra chữ khác | Tra `submission_id` trước khi phiên âm; khóa đã tồn tại thì trả Attempt cũ |

## 4. Các quyết định cần chủ dự án chọn

| # | Câu hỏi | Lựa chọn | Khuyến nghị |
|---|---|---|---|
| D1 | Lời nói nào được tính? | A. Chỉ câu trả lời bằng giọng nói cho bài `SENTENCE_BUILD` (ôn tập và phiên học). B. Thêm lượt nói trong trò chuyện với companion. C. Cả hai ngay | **A.** Bài có đề do server chọn, có từ mục tiêu rõ ràng. Trò chuyện tự do khó biết học viên định dùng từ nào; để sau, chạy "bóng" trước (D9) |
| D2 | Tính vào chiều nào? | A. Chỉ PRODUCTION (như gõ). B. PRODUCTION + SPEAKING có cổng kiểm soát. C. Thêm PRONUNCIATION | **B.** Chỉ tính PRODUCTION thì nói không khác gõ, mất ý nghĩa; PRONUNCIATION chờ nghiên cứu hiệu chuẩn |
| D3 | Trọng số SPEAKING | 1,0 / 0,5 / 0,25 | **0,5**, cộng giới hạn 1 lần mỗi từ mỗi ngày |
| D4 | Phiên âm bằng gì? | A. Azure Speech (đã có khóa, trả độ tin cậy từng câu). B. Phiên âm qua LLM như JAM (không có độ tin cậy đáng tin) | **A.** Cổng tin cậy (mục 3) cần con số từ nhà cung cấp |
| D5 | Đã xem gợi ý thì sao? | A. Xem câu mẫu thì không tính SPEAKING, vẫn tính PRODUCTION như gõ. B. Không tính gì cả. C. Vẫn tính | **A.** Giống quy tắc hiện hành của bài gõ, chỉ chặn trường hợp đọc to câu mẫu |
| D6 | Có cập nhật lịch ôn (FSRS) không? | A. Có, giống hệt khi gõ trong chế độ `PRODUCTION_PROMPT`. B. Không, chỉ mức thuộc từ | **A.** Câu trả lời đi qua cùng pipeline; tách riêng sẽ thành pipeline thứ hai |
| D7 | Bắt đầu thế nào? | A. Chạy "bóng": tính quyết định SPEAKING, ghi log không chứa nội dung, chưa áp dụng. B. Áp dụng ngay cho chủ dự án | **A**, tới khi qua bộ hiệu chuẩn (D8) |
| D8 | Bộ hiệu chuẩn | Số câu, ai gán nhãn, độ chính xác yêu cầu | **Khoảng 120 câu nói** (60 tiếng Anh, 60 tiếng Trung, A1–A2) do chủ dự án và 1–2 người tự nguyện ghi âm; người gán nhãn "đúng/sai/không rõ"; **độ chính xác của "chấp nhận" ≥ 90%** và tỷ lệ chấp nhận nhầm ≤ 5% |
| D9 | Trò chuyện thì sao? | A. Sau khi D1-A ổn, chạy "bóng" trên các lượt nói của companion để thu số liệu. B. Không làm | **A**, nhưng cần quyết định riêng trước khi áp dụng thật |
| D10 | Ai, ở đâu? | Chỉ chủ dự án, môi trường development, bật bằng cờ | **Đồng ý**; mở rộng cần tác vụ kiểm chứng production riêng |

## 5. Các bước nếu duyệt

| Bước | Nội dung | Điều kiện để đi tiếp |
|---|---|---|
| G7.0 | Duyệt ADR-023; sửa dòng Speech trong hiến pháp, ADR-014, DOMAIN_MODEL, DATA_AUTHORITY, thông báo quyền riêng tư | Chủ dự án chấp nhận |
| G7.1 | Backend: route câu trả lời bằng giọng nói cho một session activity; tra khóa trước, phiên âm Azure ngoài giao dịch, ghi Attempt qua writer hiện có; PRODUCTION như cũ; SPEAKING chỉ chạy "bóng"; test wrong-owner, gửi lại, lỗi nhà cung cấp | Hồi quy backend xanh |
| G7.2 | Web và Flutter: nút "Trả lời bằng giọng nói" trong bài `SENTENCE_BUILD`; hiện phiên âm trước khi gửi để học viên biết máy nghe được gì | Test client xanh |
| G7.3 | Bộ hiệu chuẩn: ghi âm, gán nhãn, script so sánh quyết định "bóng" với nhãn; chọn ngưỡng tin cậy | Đạt D8 |
| G7.4 | Áp dụng SPEAKING cho chủ dự án | Không có cảnh báo bất thường sau 1–2 tuần |
| G7.5 | (Tùy D9) Chạy "bóng" trên lượt nói của companion | Quyết định riêng |

Việc **hiện phiên âm cho học viên trước khi gửi** (G7.2) có hai mặt: học viên thấy máy nghe sai thì nói
lại được, nhưng nếu cho sửa chữ thì đó là câu gõ, không còn là câu nói. Đề xuất: chỉ cho **nói lại**,
không cho sửa chữ.

## 6. Chi phí ước tính

| Khoản | Ước tính |
|---|---|
| Phiên âm Azure (khoảng 1 USD mỗi giờ âm thanh) | Câu trả lời 10 giây ≈ 0,003 USD |
| Chấm ngữ nghĩa | Như bài gõ hiện nay, không tăng |
| Bộ hiệu chuẩn 120 câu | Dưới 1 USD tiền nhà cung cấp; chủ yếu là thời gian ghi âm và gán nhãn (khoảng 2–3 giờ) |
| Dùng thật (chủ dự án, 20 câu/ngày) | Khoảng 0,06 USD/ngày |

## 7. Ngoài phạm vi

- Điểm phát âm thành Evidence (PRONUNCIATION).
- Evidence từ shadowing, JAM, companion lượt một và realtime (trừ chạy "bóng" ở G7.5 nếu duyệt).
- Mở cho người học khác, môi trường production, xóa Evidence đã áp dụng.
