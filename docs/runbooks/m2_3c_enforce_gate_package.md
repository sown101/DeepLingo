# M2.3c: gói kiểm chứng `enforce` (vùng và video, trần 0,10 USD)

Trạng thái: **chuẩn bị offline và PostgreSQL local đã kiểm chứng cho phần dọn dẹp; chưa chạy live.** Gói này không chứng
minh `enforce` đã đạt. Lượt `record` ngày 2026-10-22 ([báo cáo](../review/m23b-record-dev-run-20261022.md)) chỉ chứng minh
ghi sổ, không kiểm chứng việc chặn trước khi gửi. Không bật `AI_COST_LEDGER_MODE=enforce` ở môi trường nào trước khi có
phê duyệt live riêng.

Tham chiếu: [thiết kế M2.3](../product/M2_3_COST_CAPS_DESIGN.md) mục 4–7, [trạng thái](../product/STATUS.md),
[runbook record](m2_3b_record_dev_trial_package.md).

## Quy tắc `enforce` được kiểm chứng

- Trần mặc định 0,10 USD cho mỗi vùng (`region_preparation`) và mỗi video (`video_preparation`). Mỗi lần gửi đặt trước
  (reserve) đúng phần tối đa theo bảng giá và `max_tokens`.
- Chỉ gửi khi reserve được xác nhận. Từ chối trước khi gửi: không request nào tới nhà cung cấp.
- Một lần từ chối dừng cả tác vụ: không còn request và không còn lệnh gọi sổ nào.
- Lỗi sổ, kết quả chưa rõ và scope bị khóa đều được phân loại đúng, không báo nhầm là hết tiền.
- Dọn dẹp chỉ xóa scope và call mà danh tính đã chốt là của lượt thử; bằng chứng được lưu trước mọi lần xóa.

## Danh tính và dọn dẹp (sửa theo rà soát của `ed80a81`)

Danh tính được chốt **một lần, trước lần xóa đầu tiên**: mỗi scope là bộ ba `(id, loại, khóa)`, cùng danh sách id các call của
nó. Lưu bằng `store.save`; nếu lưu lỗi thì không xóa gì. Các lần chạy sau chỉ làm việc theo kế hoạch đã lưu:

- Không nhận thêm scope, kể cả scope cùng loại và cùng khóa tạo sau khi kế hoạch được lưu.
- Chỉ xóa đúng call id đã lưu. Call lạ dưới scope đã lập kế hoạch thì dừng trước khi xóa, hoặc (nếu xuất hiện trong lúc xóa)
  để nguyên scope và dừng; trong cả hai trường hợp call lạ không bị xóa.
- Loại scope phải khớp khóa: scope `video_preparation` mang khóa của vùng bị từ chối.
- Call còn `reserved` làm dừng: không xóa dưới một lượt giữ chỗ còn có thể settle.
- Lượt dọn dẹp chạy trong một transaction; mọi lỗi hoặc từ chối đều rollback. Kế hoạch đã lưu giữ nguyên để chạy lại.

Các ca tái hiện ba lỗi của rà soát đã có trong test offline và PostgreSQL (xem bảng dưới).

## Ánh xạ từng yêu cầu sang kiểm chứng

| Yêu cầu | Kiểm chứng | Ghi chú |
|---|---|---|
| Đủ ngân sách: reserve → gọi → settle, đúng scope | `test_ai_cost_enforce_gate.py::test_a_sufficient_budget_at_the_cap_...` (vùng và video) | Thứ tự `reserve, send, settle`; scope đúng khóa và trần 0,10; đối soát tiền theo scope |
| Không đủ ngay từ đầu: không gửi request | `test_a_budget_below_the_first_requests_worst_case_sends_nothing` | Không reservation nào được lưu |
| Hết giữa chừng: dừng, giữ nội dung dùng được | `test_ai_cost_enforcement.py::test_after_a_refusal_...`, `test_an_exhausted_budget_refuses_...`; PG: `test_enforce_refuses_before_sending_and_keeps_the_usable_part`, `test_a_video_stopped_by_its_budget_is_partial_ready` | Trạng thái `budget_exhausted`, `partial_ready` |
| Ledger lỗi / kết quả chưa rõ | `test_ai_cost_enforcement.py::test_an_unconfirmed_reservation_...`, `test_a_lost_reserve...`, `test_a_lost_settle...`, `test_exhausted_and_locked_are_permanent...`, `test_unavailable_is_transient...`; PG: `test_an_unreachable_ledger_sends_nothing...`, `test_a_lost_settle_that_never_lands...` | `unavailable` là tạm thời, không phải hết tiền |
| Rà soát 1: call chưa lưu bằng chứng bị xóa | Offline: `test_a_call_written_during_the_delete_is_kept...`, `test_a_call_written_after_the_plan...`; PG: `test_a_call_committed_by_another_connection_during_the_delete...` | Call lạ không bị xóa; scope giữ nguyên; dừng |
| Rà soát 2: chạy lại nhận scope mới | Offline: `test_a_rerun_after_a_completed_cleanup_...`; PG: `test_a_scope_created_after_a_completed_cleanup...` | Scope mới cùng khóa không được nhận |
| Rà soát 3: loại không khớp khóa | Offline: `test_a_video_scope_carrying_the_trials_region_key...`; PG: `test_a_video_scope_on_the_trials_region_key...` | Từ chối trước mọi lần xóa |
| Call `reserved` | Offline: `test_a_reserved_call_under_the_trial_scope...` | Không xóa dưới lượt giữ chỗ |
| Bằng chứng trước khi xóa, bảo toàn dữ liệu cũ | Offline: `test_the_plan_is_saved_before_anything_is_deleted...`; PG: `test_the_adapter_cleanup_removes_only_the_trials_scope...`, `test_the_three_step_cli_...` | Scope và call cũ còn nguyên |

Kết quả (2026-10-22, local):
- Offline (`test_ai_cost_enforce_gate.py`, `test_ai_cost_enforcement.py`, `test_ai_cost_ledger.py`, `test_ai_cost_recording.py`): **154 đạt**.
- PostgreSQL local (`test_ai_cost_enforce_cleanup_pg.py`, qua adapter thật và CLI, migration đầy đủ): **6 đạt**, trên PostgreSQL 16.15,
  dùng một runtime tạm và đã dọn.

## Gói chạy cụ thể: ba lệnh CLI

Module `scripts/platform/smoke_ai_cost_enforce_cleanup.py`. Chuỗi kết nối đặt trong biến môi trường `DEEPLINGO_ENFORCE_DSN`;
host phải khớp `--expected-host` (không khớp thì dừng trước khi đọc hay ghi). Mọi file bằng chứng nằm ngoài repository.

1. **Snapshot** trước lượt chạy, file mới (không ghi đè):
   `snapshot --expected-host HOST --out <ngoài repo>/snapshot.json`
2. **Plan** sau lượt chạy: chốt danh tính, không xóa gì:
   `plan --expected-host HOST --snapshot <snapshot.json> --region-id <R> [--video-id <V>] --plan <ngoài repo>/plan.json`
3. **Cleanup**: xóa đúng danh tính đã chốt, trong một transaction:
   `cleanup --expected-host HOST --snapshot <snapshot.json> --plan <plan.json>`

Lượt live chưa có phạm vi, môi trường, chi phí trần và người duyệt. Việc đó cần phê duyệt riêng; gói này không tự chạy.

## Chưa làm (phải xong trước khi xin duyệt live)

1. **Harness chạy các ca enforce có gọi AI:** chưa có. Gói hiện chỉ có phần dọn dẹp. Cần runner riêng cho bốn ca chạy
   (đủ ngân sách, không đủ từ đầu, hết giữa chừng, lỗi sổ) trên dữ liệu thử mới; không dùng harness record để kết luận.
2. **Kiểm chứng trên dev:** chưa làm và không được làm trước phê duyệt live. Không bật cờ, không gọi AI.
3. **Chọn kênh kết nối cho dev:** CLI cần chuỗi kết nối PostgreSQL (vai trò service). Lượt record dùng PostgREST; cần chủ dự án
   chọn kênh cho lượt enforce.

## Điều không được làm trong gói này

- Không bật `enforce` mặc định, không đổi cấu hình môi trường thật, không thêm migration.
- Không gọi model trong kiểm chứng offline; không dùng khóa thật trong test.
- Không kết luận `enforce` đạt từ lượt `record`.
