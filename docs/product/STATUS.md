# DeepLingo — trạng thái hiện tại

Nơi duy nhất ghi **đang làm gì, cái gì bị hoãn**. Mỗi dòng có ngày; trạng thái triển khai ghi rõ là
code xong, đã deploy, đã bật hay đã qualified, và ở môi trường nào. Lý do và lịch sử để trong ADR,
debt register hoặc git; file này chỉ trỏ tới.

Cập nhật lần cuối: 2026-10-19.

## Hướng hiện tại

Video + companion là vòng học cốt lõi; ghi nhớ từ vựng chạy bằng Ôn nhanh MCQ theo FSRS; Dictation và
Shadowing là công cụ luyện nghe–nói riêng. Tiếng Anh trước, tiếng Trung kiểm chứng ngay trong M1. Web là
client pilot. Nguồn: [kế hoạch tổng thể](DEEPLINGO_MASTER_PLAN.md), [đặc tả M1](M1_VIDEO_SESSION_SPEC.md).

## Mốc đang làm: M1 — phiên học video

| Lát | Nội dung | Trạng thái |
|---|---|---|
| S1 | Workspace, vùng học, vị trí xem | Code xong 2026-10-19 (`3a50642`; sửa lỗi lưu vị trí khi đọc workspace thất bại ở `91dafa4`), chỉ chạy test cục bộ: pytest, import-linter, web typecheck/test/build, Playwright deterministic. Migration `20261019090000_library_video_workspace_m1s1` đã áp dụng 2026-10-19 trên DB phát triển `sqlcckgdfxyrepqawahn` (ledger `20261018201925`, chủ dự án duyệt); chưa áp dụng ở môi trường khác. Kiểm chứng trên DB đó trong một transaction đã rollback, 14/14 đạt: FK ghép chặn lưu Library item dưới chủ khác (cả khi upsert); check vùng thiếu cột và vị trí âm; lưu vùng giữ vị trí và ngược lại (mô phỏng upsert merge-duplicates bằng SQL, chưa đi qua PostgREST); RLS: authenticated chỉ đọc dòng của mình, không insert/update; anon không đọc; xóa Library item xóa dòng; cả hai FK là ON DELETE CASCADE (kiểm tra catalog, không xóa profile thật). Không còn dữ liệu test; advisor bảo mật không có cảnh báo mới. Backend chưa deploy. Tab Companion và Câu hỏi mới là khung; nội dung theo vùng thuộc S3 và S6 |
| S2 | Chuẩn bị nội dung theo vùng | Code xong 2026-10-19 (`b1f0032`): stage `region_preparation` trên hàng đợi việc bền, bổ sung ADR-010/011/012. Test cục bộ: toàn bộ pytest (1937 qua; lần chạy đầu có 1 lỗi `test_prefork` không lặp lại khi chạy lại), web typecheck/test (354)/build/bundle, Playwright deterministic 32/32. Migration `20261019120000_region_preparation_m1s2` đã áp dụng trên DB phát triển `sqlcckgdfxyrepqawahn` (ledger `20261018204617`, chủ dự án duyệt); kiểm chứng trong transaction đã rollback, 25/25 đạt (admission idempotent và ngân sách, sai chủ, sai version, fencing theo khoảng vùng, hai vùng chồng nhau chỉ ra một occurrence, retry/hết lượt/lease chỉ đổi vùng, stage video không đổi). Chưa kiểm chứng: phiên DB đồng thời thật, broker/worker thật, gọi Gemini thật (cần duyệt riêng), deploy. Chưa áp dụng ở môi trường khác. |
| S3 | Companion theo vùng + `suggest_tool` | Code xong 2026-10-19 (`f8a9c0c`): hội thoại video dùng vùng học làm ngữ cảnh (dữ liệu có thẻ `<video_part>`), từ gợi ý lấy trong vùng và không đọc mastery; prompt `companion-turn-v2` có gợi ý luyện tập tùy chọn, server chỉ giữ gợi ý trên câu đã đưa; tab Companion nhúng hội thoại, chỉ bắt đầu khi bấm, mở công cụ tại đúng câu. Không có migration. Test cục bộ: toàn bộ pytest (1960 qua), web typecheck/test (357)/build/bundle, Playwright deterministic 32/32. Chưa kiểm chứng: chạy bộ eval companion với model thật (schema/rò rỉ/tiêm lệnh cho prompt v2, cần duyệt chi phí), xem trực tiếp trên trình duyệt với backend thật, deploy. Mức trình độ vẫn A1/HSK1 theo ADR-018 (chưa đổi sang người đã biết cơ bản). |
| S4 | Nhật ký luyện, nối Dictation/Shadowing | Code xong 2026-10-19 (`be2125c`): bảng `v3.learner_practice_events` (Dictation do server chấm lại và chỉ lưu tóm tắt, Shadowing chỉ ghi đã luyện, tra từ), 90 ngày, có trong xuất dữ liệu; companion đọc tối đa 5 sự kiện gần nhất mỗi lượt (prompt `companion-turn-v3`); nội dung quyền riêng tư cập nhật trên tài liệu, web và Flutter. Test cục bộ: toàn bộ pytest (1975 qua), web typecheck/test (360)/build/bundle, Playwright deterministic 32/32, Flutter analyze + test (323). Migration `20261019150000_practice_log_m1s4` đã áp dụng 2026-10-19 trên DB phát triển `sqlcckgdfxyrepqawahn` (ledger `20261018212449`, chủ dự án duyệt); chưa áp dụng ở môi trường khác. Kiểm chứng trong transaction đã rollback, 20/20 đạt: FK ghép chặn ghi dưới chủ khác; check kind, origin, payload phải là object và tối đa 2048 byte; cùng id lần hai bị từ chối (23505) và chỉ còn một dòng; hết hạn mặc định 90 ngày, dòng hết hạn không được đọc và bị xoá khi dọn; RLS: authenticated chỉ đọc dòng của mình, không insert/update/delete; anon không đọc; xoá Library item xoá dòng; cả hai FK là ON DELETE CASCADE (kiểm tra catalog). Không còn dữ liệu test; advisor bảo mật không có cảnh báo mới. Đường ghi qua PostgREST và repository chưa chạy với DB thật. Chưa có: tóm tắt cuối phiên hiển thị cho người học, eval companion với model thật, deploy. |
| S5 | Ôn nhanh + chính sách `quick_review_v1` | Code xong 2026-10-19 (`fcecc51`): lô tối đa 20 câu "chọn nghĩa trong câu" dựng sẵn không qua model (đáp án là nghĩa từ điển lưu dạng chỉ số, 2 nghĩa của từ khác, "Không nhớ" tính là sai, ngữ cảnh là một ExampleSentence); thẻ đến hạn trước, rồi từ đã lưu chưa có thẻ; chính sách không đọc/ghi mastery, chỉ cập nhật FSRS khi đúng phiên bản thẻ đã cấp hoặc thẻ mới chưa tồn tại, kiểm tra lại sau mỗi lần CAS. Test cục bộ: toàn bộ pytest (1997 qua; một lần chạy có 1 lỗi giật thời gian ở `test_realtime_companion`, chạy riêng 3/3 qua và chạy lại toàn bộ qua), web typecheck/test (364)/build/bundle, Playwright deterministic 32/32. Migration `20261019180000_quick_review_m1s5` đã áp dụng 2026-10-19 trên DB phát triển `sqlcckgdfxyrepqawahn` (ledger `20261019033608`, chủ dự án duyệt). Kiểm chứng trong transaction rollback phát hiện lỗi: mục từ mới làm `review_origin` thành NULL, nên mọi lô có từ mới bị từ chối; migration sửa `20261019190000_quick_review_m1s5_new_card_fix` (`4c5a9fa`) đã áp dụng 2026-10-19 trên DB phát triển (ledger `20261019034148`, chủ dự án duyệt); kiểm tra lại với hàm thật sau khi áp dụng, 4/4 đạt (lô chỉ có từ mới, lô trộn thẻ đến hạn và từ mới, người học không có hồ sơ bị từ chối). Trước đó, chạy kèm bản sửa trong transaction rollback, 24/24 đạt: lô hợp lệ, mở lại lô đang mở, một lô mở cho mỗi người và ngôn ngữ, từ chối thẻ của người khác, chưa đến hạn, sai phiên bản, từ đã có thẻ, từ chưa lưu, đáp án dạng chữ hoặc chỉ vào "Không nhớ", thiếu "Không nhớ", 5 lựa chọn, câu ví dụ của từ khác, sai policy, trùng từ, sai ngôn ngữ (lần từ chối không để lại phiên); thẻ mới tạo qua origin `quick_review` không ghi mastery; JSON `null` cho mastery thì RPC lỗi; ứng dụng chỉ-luyện không đổi lịch. Chưa kiểm tra từ chối từ đã biết trên DB (có test đơn vị). Trên dev hiện có 0 câu ví dụ và 0 từ đã lưu nên Ôn nhanh trên dev sẽ trống tới khi có dữ liệu. Không còn dữ liệu test. Chưa có: "Bỏ mục này", từ đã tra làm mục mới (nhật ký tra từ không giữ Concept), thẻ đến hạn của từ chưa có câu ví dụ bị bỏ qua, đo độ trễ (≤1 s câu đầu, ≤300 ms chuyển câu), người duyệt 50 câu mẫu, nghĩa đang là định nghĩa từ điển tiếng Anh. Phát hiện nợ A24 (Example practice chấm sai mọi câu trong luồng thật). |
| S6 | Câu hỏi hiểu vùng | Chưa bắt đầu |
| S7 | Pilot | Chưa bắt đầu |

## Đóng băng, hoãn, ẩn (chốt 2026-10-19)

"Hiệu lực ngay" là quy tắc làm việc, áp dụng từ hôm nay. "Chưa triển khai" là hành vi runtime đã được chốt
nhưng code web/backend chưa đổi; khi lát tương ứng xong, ghi ngày, commit và môi trường vào đây.

| Phần | Hướng đã chốt | Trạng thái | Ghi chú |
|---|---|---|---|
| Flutter (`deeplingo_app/`) | Ngừng tính năng mới tới hết M2 | Hiệu lực ngay | Chỉ sửa lỗi, bảo mật, tương thích backend |
| Video Practice Cloze/Dictation | Web không mở phiên mới | Chưa triển khai | Backend vẫn phục vụ phiên dở và Flutter |
| Thẻ kế hoạch học (ADR-021 G1/G4) | Web không mở phiên mới | Chưa triển khai | Như trên |
| Màn hình tiến bộ theo mastery | Web ẩn | Chưa triển khai | Dữ liệu giữ nguyên |
| ConceptMastery / LearnerSkillState | Luồng M1 không ghi, không đọc | Áp dụng khi xây M1 | Công thức có lỗi đã biết: [A23](../architecture/DEBT_REGISTER.md) |
| Curriculum ([ADR-019](../architecture/adr/019-curriculum-excerpt-index-lessons.md)) | Hoãn triển khai | Hiệu lực ngay | ADR còn hiệu lực |
| Companion G5 nhắc chủ động | Hoãn | Hiệu lực từ 2026-10-17 | [COMPANION_G5_PLAN](COMPANION_G5_PLAN.md) |
| Realtime voice ([ADR-022](../architecture/adr/022-realtime-voice-companion.md), G6) | Hoãn sau G6.3 | Hiệu lực ngay | Không mở rộng ngoài thử nghiệm của chủ dự án |
| Spoken Evidence ([ADR-023](../architecture/adr/023-spoken-production-evidence.md), G7) | Hoãn, vẫn PROPOSED | Hiệu lực ngay | |
| IELTS/HSK, bài viết | Sau M2 | Hiệu lực ngay | Kế hoạch tổng thể M3–M4 |

## Mở ngoài M1

Các mục MUST/SHOULD trong [debt register](../architecture/DEBT_REGISTER.md); ưu tiên những mục M1 chạm tới:
A19 (nghĩa chưa có nguồn), A20/A21 (chọn mục và phạm vi chuẩn bị), O03 (qualify model), O07 (bảo mật live), O15 (nguồn transcript).
