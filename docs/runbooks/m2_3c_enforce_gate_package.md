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

## Danh tính, bằng chứng và dọn dẹp

Hai bản ghi được tách riêng:

- **Danh tính (kế hoạch):** id, loại và khóa của từng scope, cùng id các call. Lưu một lần khi lập plan, trước mọi lần
  xóa, và không đổi. Mọi lần chạy sau chỉ làm việc theo kế hoạch: không nhận scope nào khác, chỉ xóa đúng call id đã
  lưu, và dừng khi thấy call lạ dưới scope đã lập kế hoạch (kể cả call xuất hiện trong lúc xóa; call đó được giữ nguyên).
  Loại scope phải khớp khóa: scope `video_preparation` mang khóa vùng bị từ chối.
- **Bằng chứng:** toàn bộ dòng chi phí của call (trạng thái, `reserved_usd`, `charged_usd`, `actual_usd`, `late_actual_usd`,
  cờ vượt trần và xung đột, mã HTTP, token, model, nhà cung cấp, price version, thời điểm) và dòng scope (loại, khóa, trần,
  khóa). Được **đọc lại đầy đủ và lưu ngay trước** lần xóa của scope đó; lưu lỗi thì không xóa. Bằng chứng được gộp theo
  call id, nên một call đã xóa ở lần trước vẫn còn bằng chứng.
- **Call còn `reserved`:** plan có thể lập khi call đang giữ chỗ, nhưng cleanup dừng trước mọi lần xóa cho tới khi call
  settle hoặc hết hạn. Khi đó bằng chứng ghi trạng thái settled thật, không phải trạng thái lúc lập plan.
- **Đối soát sau xóa:** mọi call trong kế hoạch có bằng chứng, đã settled với `charged_usd = actual_usd`, không vượt bound,
  không xung đột, và tổng chi của mỗi scope không vượt trần. Không đạt thì cleanup báo lỗi và transaction bị rollback.
- **Transaction:** toàn bộ lần xóa nằm trong một transaction; mọi từ chối hoặc lỗi đều rollback. Kế hoạch và bằng chứng vẫn
  còn để chạy lại.

## Kênh kết nối: cùng một project dev

Đường runtime và sổ chi phí của ứng dụng dùng PostgREST (`SUPABASE_URL`). Dọn dẹp dùng PostgreSQL (chuỗi kết nối) để giữ
transaction. Hai kênh phải cùng project. `same_project(supabase_url, dsn, project_ref)` kiểm tra cả hai trước khi đọc
hoặc ghi; lệch thì dừng với thông báo nêu kênh nào lệch. Lệnh CLI cũng bắt buộc `--project-ref` và từ chối chuỗi kết nối
của project khác.

## Ánh xạ từng yêu cầu sang kiểm chứng

| Yêu cầu | Kiểm chứng | Ghi chú |
|---|---|---|
| Đủ ngân sách: reserve → gọi → settle, đúng scope | `test_ai_cost_enforce_gate.py::test_a_sufficient_budget_at_the_cap_...` (vùng và video) | Thứ tự `reserve, send, settle`; scope đúng khóa và trần 0,10; đối soát tiền theo scope |
| Không đủ ngay từ đầu: không gửi request | `test_a_budget_below_the_first_requests_worst_case_sends_nothing` | Không reservation nào được lưu |
| Hết giữa chừng: dừng, giữ nội dung dùng được | `test_ai_cost_enforcement.py::test_after_a_refusal_...`, `test_an_exhausted_budget_refuses_...`; PG: `test_enforce_refuses_before_sending_and_keeps_the_usable_part`, `test_a_video_stopped_by_its_budget_is_partial_ready` | `budget_exhausted`, `partial_ready` |
| Ledger lỗi / kết quả chưa rõ | `test_ai_cost_enforcement.py::test_an_unconfirmed_reservation_...`, `test_a_lost_reserve...`, `test_a_lost_settle...`, `test_exhausted_and_locked_are_permanent...`, `test_unavailable_is_transient...`; PG: `test_an_unreachable_ledger_sends_nothing...`, `test_a_lost_settle_that_never_lands...` | `unavailable` là tạm thời, không phải hết tiền |
| Plan lập khi call còn reserved → settle → cleanup | Offline: `test_a_plan_made_while_a_call_is_reserved...`; PG: `test_a_plan_made_while_reserved_waits_for_the_settle...` | Bằng chứng ghi trạng thái settled thật; đối soát sau cleanup đạt |
| Bằng chứng lỗi thì không xóa | Offline: `test_an_evidence_save_that_fails_deletes_nothing` | |
| Đối soát sau xóa | Offline: `test_a_call_that_reconciles_badly_after_the_deletes_refuses_the_cleanup` | Lỗi làm rollback transaction (CLI) |
| Call lạ không bị xóa (trước và trong lúc xóa) | Offline: `test_a_call_written_during_the_delete...`, `test_a_call_written_after_the_plan...`; PG: `test_a_call_committed_by_another_connection_during_the_delete...` | |
| Chạy lại không nhận scope mới | Offline: `test_a_rerun_after_a_completed_cleanup...`; PG: `test_a_scope_created_after_a_completed_cleanup...` | |
| Loại không khớp khóa | Offline: `test_a_video_scope_carrying_the_trials_region_key...`; PG: `test_a_video_scope_on_the_trials_region_key...` | |
| Tranh chấp qua CLI transaction thật, rollback các lần xóa trước | PG: `test_the_cli_refusal_rolls_back_the_deletes_made_before_it` | Kết nối của CLI không autocommit |
| Hai kênh cùng project | Offline: `test_the_two_channels_must_name_the_same_supabase_project`; CLI: `test_the_cli_refuses_another_project...` | |

Kết quả (2026-10-22, local):
- Offline (`test_ai_cost_enforce_gate.py`, `test_ai_cost_enforcement.py`, `test_ai_cost_ledger.py`, `test_ai_cost_recording.py`): **157 đạt**.
- PostgreSQL local (`test_ai_cost_enforce_cleanup_pg.py`, qua adapter và CLI, migration đầy đủ): **7 đạt**, trên PostgreSQL 16.15,
  dùng một runtime tạm và đã dọn. Test CLI đặt tên project của runtime local bằng một hàm giả (chuỗi kết nối local không có tên
  Supabase); việc đặt tên được kiểm chứng offline.

## Gói chạy cụ thể: ba lệnh CLI

Module `scripts/platform/smoke_ai_cost_enforce_cleanup.py`. Chuỗi kết nối đặt trong `DEEPLINGO_ENFORCE_DSN`; phải trỏ tới
`--project-ref` và `--expected-host`. Mọi file (snapshot, kế hoạch, bằng chứng) nằm ngoài repository.

1. **Snapshot** trước lượt chạy, file mới (không ghi đè):
   `snapshot --expected-host HOST --project-ref REF --out <ngoài repo>/snapshot.json`
2. **Plan** sau lượt chạy: chốt danh tính, không xóa gì:
   `plan --expected-host HOST --project-ref REF --snapshot <snapshot.json> --region-id <R> [--video-id <V>] --plan <ngoài repo>/plan.json`
3. **Cleanup**: lưu bằng chứng, xóa đúng danh tính đã chốt, đối soát bằng chứng, rồi commit một lần:
   `cleanup --expected-host HOST --project-ref REF --snapshot <snapshot.json> --plan <plan.json>`

Lượt live chưa có phạm vi, môi trường, chi phí trần và người duyệt. Việc đó cần phê duyệt riêng; gói này không tự chạy.

## Chưa làm (phải xong trước khi xin duyệt live)

1. **Harness chạy các ca enforce có gọi AI:** chưa có. Gói hiện chỉ có phần dọn dẹp và kiểm tra kênh. Cần runner cho bốn ca
   (đủ ngân sách, không đủ từ đầu, hết giữa chừng, lỗi sổ) dùng đường PostgREST của ứng dụng, trên dữ liệu thử mới; không dùng
   harness record để kết luận.
2. **Kiểm chứng trên dev:** chưa làm và không được làm trước phê duyệt live. Không bật cờ, không gọi AI.

## Điều không được làm trong gói này

- Không bật `enforce` mặc định, không đổi cấu hình môi trường thật, không thêm migration.
- Không gọi model trong kiểm chứng offline; không dùng khóa thật trong test.
- Không kết luận `enforce` đạt từ lượt `record`.
