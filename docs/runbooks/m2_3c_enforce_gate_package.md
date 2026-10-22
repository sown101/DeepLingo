# M2.3c: gói kiểm chứng `enforce` (vùng và video, trần 0,10 USD)

Trạng thái: **chuẩn bị offline, chưa chạy live.** Gói này không chứng minh `enforce` đã đạt. Lượt `record` ngày 2026-10-22
([báo cáo](../review/m23b-record-dev-run-20261022.md)) chỉ chứng minh ghi sổ, không kiểm chứng việc chặn trước khi gửi.
Không bật `AI_COST_LEDGER_MODE=enforce` ở môi trường nào trước khi có phê duyệt live riêng.

Tham chiếu: [thiết kế M2.3](../product/M2_3_COST_CAPS_DESIGN.md) mục 4–7, [trạng thái](../product/STATUS.md),
[runbook record](m2_3b_record_dev_trial_package.md).

## Quy tắc `enforce` được kiểm chứng

- Trần mặc định 0,10 USD cho mỗi vùng (`region_preparation`) và mỗi video (`video_preparation`); mỗi lần gửi đặt trước
  (reserve) đúng phần tối đa theo bảng giá và `max_tokens`.
- Chỉ gửi khi reserve được xác nhận. Từ chối trước khi gửi: không request nào tới nhà cung cấp.
- Một lần từ chối dừng cả tác vụ: không còn request và không còn lệnh gọi sổ nào.
- Lỗi sổ, kết quả chưa rõ và scope bị khóa đều được phân loại đúng, không báo nhầm là hết tiền.
- Dọn dẹp chỉ xóa scope và call mà danh tính đã chứng minh là của lượt thử; bằng chứng được lưu trước mọi lần xóa.

## Ánh xạ từng yêu cầu sang kiểm chứng

| Yêu cầu | Kiểm chứng offline | Ghi chú |
|---|---|---|
| Đủ ngân sách: reserve → gọi → settle, đúng scope | `test_ai_cost_enforce_gate.py::test_a_sufficient_budget_at_the_cap_...` (vùng và video) | Kiểm thứ tự `reserve, send, settle`, scope đúng khóa và trần 0,10, đối soát tiền theo scope |
| Không đủ ngay từ đầu: không gửi request | `test_ai_cost_enforce_gate.py::test_a_budget_below_the_first_requests_worst_case_sends_nothing` | Không có reservation nào được lưu |
| Hết giữa chừng: dừng, giữ nội dung dùng được | `test_ai_cost_enforcement.py::test_after_a_refusal_...`, `test_an_exhausted_budget_refuses_...`; PG: `test_enforce_refuses_before_sending_and_keeps_the_usable_part`, `test_a_video_stopped_by_its_budget_is_partial_ready` | Trạng thái trả về đúng (`budget_exhausted`, `partial_ready`) |
| Ledger lỗi / kết quả chưa rõ | `test_ai_cost_enforcement.py::test_an_unconfirmed_reservation_sends_nothing_...`, `test_a_lost_reserve...`, `test_a_lost_settle...`, `test_exhausted_and_locked_are_permanent...`, `test_unavailable_is_transient...`; PG: `test_an_unreachable_ledger_sends_nothing...`, `test_a_lost_settle_that_never_lands...` | `unavailable` là tạm thời, không phải `budget_exhausted` |
| Cleanup theo danh tính đã chứng minh, lưu bằng chứng trước khi xóa | `test_ai_cost_enforce_gate.py` (6 ca: thứ tự bằng chứng, bằng chứng lỗi, scope lạ, call lạ, chạy lại từ bằng chứng, call đến muộn) | Module: `scripts/platform/ai_cost_enforce_gate.py` |
| Bảo toàn dữ liệu cũ | Ca cleanup kiểm `snapshot_intact` và scope/call cũ còn nguyên | Scope cũ không bao giờ bị xóa |

Kết quả chạy offline 2026-10-22 (sau khi thêm gói này): `test_ai_cost_enforce_gate.py`, `test_ai_cost_enforcement.py`,
`test_ai_cost_ledger.py`, `test_ai_cost_recording.py`: **149 đạt** (11 mới).

## Chưa kiểm chứng (phải làm trước khi xin duyệt live)

1. **PostgreSQL local cho các ca enforce:** `tests/integration/test_budget_pipeline_pg.py` (12 ca) và chuỗi migration
   M2.3a/b/c. Lần chạy trước đạt 12/12 và 19/19; cần chạy lại trên mã hiện tại. Cần phê duyệt riêng cho runtime tạm.
2. **Adapter cleanup thật:** `cleanup_trial_budget` nhận hàm đọc/xóa làm tham số. Chưa có adapter PostgREST cho
   `v3.ai_budget_scopes` và `v3.ai_cost_calls`. Lượt record không tạo scope (chỉ ghi call), nên harness record chưa bao giờ
   phải dọn `v3.ai_budget_scopes`; enforce thì có.
   Lưu bằng chứng ra thư mục ngoài repo trước mỗi lần xóa.
3. **Harness live enforce:** chưa có. Không dùng harness record để kết luận `enforce`. Lượt live cần một runner riêng
   gọi cùng các ca trên dữ liệu dev thật, có phạm vi và phê duyệt riêng.

## Gói live (chưa duyệt, chưa chạy)

Chỉ thực hiện sau khi chủ dự án duyệt phạm vi, môi trường và chi phí trần. Mọi bước dưới đây là đề xuất.

1. Preflight: xác nhận migration M2.3a/b/c đã áp, `AI_COST_LEDGER_MODE` mặc định vẫn `off`, không có intent mở, không có
   worker/Beat đang chạy trên máy chạy thử.
2. Bật `enforce` chỉ trong tiến trình thử, trần `region_preparation` và `video_preparation` đều 0,10 USD, số request tối đa
   khai báo trước.
3. Chạy các ca: đủ ngân sách (1 vùng), không đủ từ đầu (trần đặt dưới đơn giá tối đa của request đầu), hết giữa chừng,
   lỗi sổ có kiểm soát. Mỗi ca dùng dữ liệu thử tạo mới, không dùng lại dữ liệu của lượt record.
4. Lưu bằng chứng (manifest, result, log, snapshot scope và call) ra thư mục ngoài repo **trước** mọi lệnh xóa.
5. Cleanup theo danh tính đã chứng minh qua `cleanup_trial_budget`; đọc lại để xác nhận dữ liệu cũ còn nguyên và
   không còn scope/call thử.
6. Báo cáo: số request, chi phí theo usage và bảng giá, đối soát theo scope, trạng thái từng ca.

## Điều không được làm trong gói này

- Không bật `enforce` mặc định, không đổi cấu hình môi trường thật, không thêm migration.
- Không gọi model trong kiểm chứng offline; không dùng khóa thật trong test.
- Không kết luận `enforce` đạt từ lượt `record`.
