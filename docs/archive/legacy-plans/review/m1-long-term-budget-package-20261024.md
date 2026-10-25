# Gói ngân sách sản phẩm lâu dài (tách khỏi lượt nghiệm thu) — 2026-10-24

Đây là việc vẫn phải làm và không bị bỏ khỏi dự án. Gói này không nằm trong lượt nghiệm thu M1 EN/ZH, không mở rộng gói
bảo vệ, và không đổi chính sách hiện tại. Gói bảo vệ lượt nằm ở [m1-acceptance-protection-package-20261024.md](m1-acceptance-protection-package-20261024.md).

Trạng thái: **đề xuất để duyệt; chưa triển khai.**

## 1. Vấn đề cần giải

Theo M2.3 và test 171, ngân sách chỉ áp dụng cho công việc chuẩn bị nội dung (video, vùng). Companion, STT, TTS, Azure PA,
phiên âm native và realtime không có trần USD trong sản phẩm. Mọi ngân sách sản phẩm cần một quyết định về phạm vi, quyền
sở hữu và số liệu trước khi có schema.

## 2. Phạm vi và quyền sở hữu (đề xuất)

- **Scope theo tính năng**: `companion`, `speech` (STT, TTS, PA), `preparation` (video, vùng hiện có), `acceptance_run`
  (chỉ nghiệm thu). Mỗi scope có trần, chu kỳ và chủ sở hữu.
- **Ai quyết định trần**: chủ dự án, qua một bản ghi duyệt có ngày và lý do. Trần cấu hình không được vượt trần đã duyệt. Trần
  chỉ hạ được tự động; nâng cần duyệt mới.
- **Trần theo người dùng**: không đề xuất trong gói này. Cần một quyết định sản phẩm riêng về đơn vị công bằng và quyền
  học viên, và có thể dùng bảng thứ hai sau khi có số liệu thật.

## 3. Schema (tối thiểu, sau khi duyệt)

1. Mở rộng `v3.ai_budget_scopes.kind` thêm các giá trị scope mục 2. Đây là thay đổi ràng buộc duy nhất; RPC không đổi.
2. Bảng bản ghi duyệt trần (`v3.ai_budget_grants`): scope, trần, chu kỳ, người duyệt, ngày, lý do, trạng thái. Chỉ được ghi
   qua migration hoặc một RPC có quyền hẹp; cấu hình chỉ đọc từ đây.
3. Không đổi `ai_cost_calls`, không đổi grant hiện có, không đổi RLS.

Mọi migration là forward-only (AGENTS: database rules).

## 4. Đơn vị tính phí theo đường

| Đường | Đơn vị | Giữ chỗ | Settle |
|---|---|---|---|
| Text LLM | token | input bound + max_tokens | usage thực |
| STT | giây audio × token/giây + token transcript | theo bound thời lượng | usage thực |
| TTS Azure | ký tự | ký tự tối đa | ký tự đã gửi |
| PA Azure | giây audio | thời lượng tối đa | thời lượng đo được |
| Phiên âm native | giây audio hoặc token | chưa định nghĩa | chưa định nghĩa |

Đơn giá nằm trong bảng giá có phiên bản (`price_version`), tương tự LLM. Phiên âm native cần định nghĩa đơn vị trước khi bật.

## 5. Rollout và tương thích

1. **Giai đoạn 0 (hiện tại)**: `AI_COST_LEDGER_MODE=off`. Không đổi gì.
2. **Giai đoạn 1**: `record` cho companion và speech: ghi chi phí, không chặn. Đo phân bố thật để đặt trần có căn cứ.
3. **Giai đoạn 2**: `enforce` cho từng scope đã có trần duyệt, bắt đầu từ `speech` (thấp rủi ro nhất) rồi tới `companion`.
   Mỗi bước là một quyết định riêng; có thể quay lại `record` mà không mất dữ liệu.
4. **Tương thích**: request ngoài mọi scope vẫn đi qua như hiện tại cho tới khi scope của nó được duyệt. Không đổi hợp đồng API.
   Test 171 được cập nhật trong cùng bước với giai đoạn 2, không trước.

## 6. Điều kiện trước khi triển khai

- Receipt giá và model runtime cho từng client (hiện chưa có; xem gói nghiệm thu mục 8).
- Đơn vị PA đã đối soát trên hóa đơn Azure của tài khoản.
- Đo kích thước prompt thật của companion và vùng để đặt input bound.
- Chủ dự án duyệt phạm vi mục 2 và trần đầu tiên.

## 7. Không làm trong gói này

- Không đổi chính sách mặc định, không bật `enforce` ở cấu hình chung.
- Không tạo migration hay schema ở bước này.
- Không xây framework ngân sách đa năng: mỗi đường chỉ dùng cơ chế ledger đã có và boundary mỏng của nó.
