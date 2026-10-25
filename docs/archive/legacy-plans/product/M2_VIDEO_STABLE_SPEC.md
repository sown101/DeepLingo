# M2 — Đặc tả video dùng ổn định

**Trạng thái:** bản nháp ngày 2026-10-19. Chủ dự án duyệt 2026-10-20: điều kiện vào M2 (mục 2), D5 và lát bắt đầu
(mục 6); D1–D4 còn chờ duyệt. Đây là *task
specification* của mốc M2 trong [kế hoạch tổng thể](DEEPLINGO_MASTER_PLAN.md) (video P3–P5 trong
[kế hoạch video](VIDEO_LEARNING_PLAN.md)). Tiến độ ghi ở [STATUS](STATUS.md), không ghi ở đây.

## 1. Kết quả cần đạt

Vòng học video của M1 dùng được hằng ngày, không cần người hỗ trợ: video dài hoặc bất kỳ đoạn nào đều học
được, quay lại là tiếp tục đúng chỗ trên web và trên ứng dụng Flutter, chi phí mỗi phiên và mỗi vùng được đo
và bị chặn bởi trần, và luồng mới được phát hành có kiểm soát (bật/tắt được, quay lui được, không hỏng bài đang
làm hay dữ liệu cũ).

**Ngoài M2:** IELTS/HSK (M3), bài viết và Reading (M4), Evidence từ hội thoại/Shadowing, sửa công thức mastery,
nhắc chủ động, realtime voice.

## 2. Điều kiện vào M2

Quyết định của chủ dự án 2026-10-20: M2 được bắt đầu khi phần triển khai M1 đã xong, **trước** khi M1 qua hết
cổng của nó ([đặc tả M1](M1_VIDEO_SESSION_SPEC.md) mục 5). M1 **chưa được nghiệm thu**. Các cổng còn mở trở thành
điều kiện phát hành cho người dùng thật: pilot web, đo độ trễ web đầu cuối (bắt đầu tới câu đầu p95 ≤ 1 s,
chuyển câu ≤ 300 ms), kiểm chứng Gemini (chi phí 10 vùng đầu, eval companion 40 kịch bản, duyệt 50 câu).
Trong lúc làm M2, M1 chỉ nhận bản sửa lỗi về quyền truy cập, dữ liệu hoặc chấm điểm. Lỗi tìm thấy ở pilot
được sửa trước khi mở rộng; nếu pilot cho thấy người học chưa tự dùng được, M2 dừng lại để sửa M1.

## 3. Quyết định cần chủ dự án chốt

| # | Câu hỏi | Đề xuất |
|---|---|---|
| D1 | Flutter làm những luồng M1 nào? | Ngang web: workspace (vùng học, Dictation, Shadowing, companion theo vùng, câu hỏi, tóm tắt), Ôn nhanh (bỏ mục, xem ngữ cảnh), Từ của tôi. Dùng đúng API web đang dùng, không thêm API riêng cho Flutter. |
| D2 | Flutter có thu hẹp như web (Q1) không? | Có: ẩn tiến bộ theo mastery, thẻ kế hoạch học, Practice video cũ; phiên dở vẫn hoàn tất. Hết thời gian đóng băng Flutter. |
| D3 | Môi trường phát hành | Một môi trường không phải production cho pilot mở rộng; production chỉ sau khi đạt mục 5 và có kế hoạch migration riêng cho các migration M1. |
| D4 | Cách bật luồng mới | Cờ theo người học (danh sách cho phép) trên backend; tắt cờ trả người học về luồng cũ mà không mất dữ liệu. |
| D5 | Độ dài video hỗ trợ | Thử 5/10/20/60 phút; mặc định chặn trên 60 phút cho tới khi có số đo; nguồn transcript theo O15. **Chốt 2026-10-20.** |

## 4. Phạm vi

**4.1 Video dài và tiếp tục (content + web + Flutter).** Chuẩn bị theo vùng ở bất kỳ vị trí nào (đã có từ S2)
được đo với video 5/10/20/60 phút. Không chuẩn bị cả video khi không cần. Trang chủ có "Tiếp tục học" mở đúng
video và đoạn kế tiếp. Vị trí xem và vùng học đồng bộ giữa web và Flutter qua API hiện có.

**4.2 Chi phí có trần (content + learning + vận hành).** Trần chuẩn bị một vùng (chốt từ 10 vùng đầu của M1) và
trần chi phí phiên được thực thi trên server, không chỉ đo. Vượt trần thì từ chối có thông báo, không làm lỗi
phiên. Báo cáo chi phí theo ngày từ `llm_usage` (đã có scope từ S7).

**4.3 Flutter theo contract đã ổn định.** Theo D1/D2. Test hợp đồng Flutter cho mọi endpoint M1 nó dùng. Không
có quyền chấm hay ghi learner state ở client.

**4.4 Phát hành có kiểm soát (vận hành).** Cờ theo D4; kế hoạch migration production cho các migration M1
(S1–S7d) gồm kiểm tra ledger, grants, RLS và quay lui; theo dõi lỗi, độ trễ và chi phí; STATUS phân biệt
code xong, đã deploy, đã bật và đã qualified theo môi trường.

**4.5 Nợ phải xử lý trước khi phát hành.** [A24](../architecture/DEBT_REGISTER.md) (Example practice chấm sai mọi
câu trong luồng thật), A19 (nghĩa chưa có nguồn), O03 (qualify model theo workload), O07 (bảo mật live).

## 5. Nghiệm thu

- Video 5/10/20/60 phút: chọn được vùng cuối video, chuẩn bị đúng vùng, retry không nhân bản, chi phí vùng
  dưới trần đã chốt.
- Tiếp tục: đóng ứng dụng trên web, mở lại trên Flutter (và ngược lại) thì về đúng video, vị trí và vùng.
- Flutter: `flutter test` và `flutter analyze` sạch; test hợp đồng cho mọi endpoint M1 Flutter dùng; luồng
  workspace và Ôn nhanh chạy trên thiết bị thật.
- Cờ: tắt cờ giữa phiên không làm mất câu trả lời đã gửi, không ghi đè lịch FSRS, không lỗi màn hình.
- Chi phí: trần vùng và trần phiên được thực thi; báo cáo chi phí ngày khớp số liệu nhà cung cấp trong ±10%.
- Pilot mở rộng: ≥ 15 người học dùng cả web và Flutter, mỗi người ≥ 5 phiên trong 3 tuần; ≥ 70% phiên đi hết
  không cần hỗ trợ; không có lỗi mất dữ liệu.
- Migration production: chạy thử trên bản sao không phải production, có bằng chứng kiểm tra và đường quay lui.

## 6. Thứ tự thực hiện

M2.1 cờ theo người học và báo cáo chi phí → M2.2 video dài và "Tiếp tục học" → M2.3 trần chi phí được thực thi →
M2.4 Flutter workspace → M2.5 Flutter Ôn nhanh và Từ của tôi → M2.6 sửa A24 và các nợ mục 4.5 → M2.7 kế hoạch
migration và phát hành có kiểm soát → M2.8 pilot mở rộng. Mỗi lát nêu migration của nó; áp dụng lên môi trường
nào cũng cần chủ dự án duyệt riêng.

Bắt đầu theo quyết định 2026-10-20: M2.2 phần web (video dài và "Tiếp tục học") trước, cùng phần báo cáo chi phí
của M2.1 để chuẩn bị đo chi phí. Cờ theo người học (D4), Flutter (D1/D2) và môi trường phát hành (D3) chờ các
quyết định tương ứng. A24 đã sửa trong code và migration đã áp trên dev (xem debt register).
