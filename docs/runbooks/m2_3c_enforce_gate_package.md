# M2.3c: gói kiểm chứng `enforce` (vùng và video, trần 0,10 USD)

Trạng thái: **chuẩn bị offline và PostgreSQL local đã kiểm chứng; chưa chạy live.** Gói này không chứng minh `enforce`
đã đạt. Lượt `record` ngày 2026-10-22 ([báo cáo](../review/m23b-record-dev-run-20261022.md)) chỉ chứng minh ghi sổ, không
kiểm chứng việc chặn trước khi gửi. Không bật `AI_COST_LEDGER_MODE=enforce` ở môi trường nào trước khi có phê duyệt live riêng.

Tham chiếu: [thiết kế M2.3](../product/M2_3_COST_CAPS_DESIGN.md) mục 4–7, [trạng thái](../product/STATUS.md),
[runbook record](m2_3b_record_dev_trial_package.md).

## Quy tắc `enforce` được kiểm chứng

- Trần 0,10 USD cho mỗi vùng (`region_preparation`) và mỗi video (`video_preparation`). Mỗi lần gửi đặt trước (reserve)
  đúng phần tối đa theo bảng giá và `max_tokens`.
- Chỉ gửi khi reserve được xác nhận. Từ chối trước khi gửi: không request nào tới nhà cung cấp. Một lần từ chối dừng cả tác vụ.
- Lỗi sổ và kết quả chưa rõ được phân loại đúng (tạm thời, không phải hết tiền).

## Hai câu hỏi tách riêng: ca đạt hay không, và có dọn được không

- **Kết quả enforce** (`enforce_verdict`, `scope_reconciles`): mọi call phải `settled` với chi phí biết trước, bằng đúng số
  đã tính, không vượt bound, không xung đột, và tổng chi trong trần. Call `released`, `expired`, hoặc `settled` với chi phí
  `null` **không đạt** ca enforce, nhưng vẫn được dọn.
- **Điều kiện dọn** (`evidence_reconciles`, `call_consistent`): theo từng trạng thái kết thúc:
  - `settled` với chi phí biết trước: `charged = actual`.
  - `settled` với chi phí `null`: giữ `null`, và `charged = reserved` (đúng cách sổ tính).
  - `released`: `charged = 0`.
  - `expired`: `charged = reserved`.
  - Vượt bound: được ghi vào bằng chứng, không chặn dọn; kết quả enforce báo lỗi.
  - Chặn: call còn `reserved`; `settle_conflict` tại thời điểm chụp bằng chứng; trạng thái lạ; thiếu số liệu.

## Danh tính, bằng chứng và khóa

- **Danh tính** (kế hoạch): id, loại, khóa của mỗi scope và id các call. Lưu một lần khi lập plan, trước mọi lần xóa, và không đổi.
  Lần chạy sau chỉ làm việc theo kế hoạch: không nhận scope lạ, chỉ xóa đúng call id đã lưu, dừng khi thấy call lạ.
  Loại scope phải khớp khóa.
- **Bằng chứng**: toàn bộ dòng chi phí của từng call và dòng scope (có trần). Được đọc lại và lưu ngay trước lần xóa của scope.
  Lưu lỗi thì không xóa. Gộp theo call id, nên bằng chứng của call đã xóa ở lần trước vẫn còn.
- **Khóa dòng**: cleanup đọc scope và call bằng `SELECT ... FOR UPDATE` trong một transaction. Một lần settle đến sau lúc chụp
  bằng chứng phải chờ, và bị từ chối khi hết `lock_timeout`; nó không thể đổi dòng đã lưu. Mọi lượt đọc trước khi xóa cũng
  so dòng hiện tại với bằng chứng: lệch thì giữ dòng và dừng.
- **Transaction**: toàn bộ lần xóa nằm trong một transaction; mọi từ chối hoặc lỗi đều rollback. Kế hoạch và bằng chứng giữ lại để chạy lại.

## Kênh kết nối: cùng một project, kiểm tra trước mọi truy cập

PostgREST (đường sổ của ứng dụng, `DEEPLINGO_ENFORCE_SUPABASE_URL`) và PostgreSQL (dọn dẹp, `DEEPLINGO_ENFORCE_DSN`) phải cùng
project `--project-ref`. `connect()` gọi `same_project` **trước** khi import hoặc mở bất kỳ kết nối nào; lệch thì dừng và nêu
kênh nào lệch. Test kiểm chứng thứ tự này (`test_the_projects_are_checked_before_the_connection_is_made`).

## Bốn ca enforce (runner)

`scripts/platform/ai_cost_enforce_runner.py`. Client là đối tượng kiểu PostgREST (`schema("v3").rpc(name, params)`) và
`SupabaseAICostLedger` cùng `BudgetedTransport` của ứng dụng xử lý từng request.

| Ca | Trần | Kỳ vọng |
|---|---|---|
| `sufficient` | 0,10 | 3 request gửi, mỗi request reserve trước và settle sau |
| `insufficient` | 0,001 | 0 request gửi; từ chối `exhausted` |
| `mid_run` | 0,003 | 1 request gửi; request thứ 2 bị từ chối; request thứ 3 không gọi sổ; dừng `exhausted` |
| `ledger_failure` | 0,10 | 0 request gửi; reserve không xác nhận được (lỗi kết nối, đến khi hết lần thử) → `unavailable` |

`ledger_failure` dùng một lỗi có chủ đích ở tầng client (reserve và release không trả lời). Lỗi này không xuất hiện trong lượt
live; live cần một cách làm lỗi khác (xem phần chưa làm).

## Kiểm chứng đã có

| Yêu cầu | Kiểm chứng |
|---|---|
| Đủ ngân sách: reserve → gọi → settle, đúng scope | Offline: `test_a_sufficient_budget_at_the_cap_...`; runner: `test_a_sufficient_case_reserves_before_each_send...`; PG: `test_the_four_cases_through_the_real_rpcs...` |
| Không đủ ngay từ đầu: không gửi | Offline: `test_a_budget_below_the_first_requests_worst_case_sends_nothing`; runner: `insufficient` |
| Hết giữa chừng: dừng, giữ nội dung dùng được | Offline: `test_ai_cost_enforcement.py::test_after_a_refusal_...`; runner: `mid_run` |
| Ledger lỗi / kết quả chưa rõ | Offline: `test_ai_cost_enforcement.py` (reserve lost, settle lost, unavailable); runner: `ledger_failure` |
| Plan lập khi call còn reserved → settle → cleanup | Offline: `test_a_plan_made_while_a_call_is_reserved...`; PG: `test_a_plan_made_while_reserved_waits_for_the_settle...` |
| Settle đến sau lúc chụp bằng chứng | Offline: `test_a_row_settled_after_its_evidence_was_saved_is_kept...`; PG: `test_a_settle_that_lands_during_the_cleanup_is_blocked_by_the_lock...` (lỗi `55P03`) |
| Trạng thái `released`, `expired`, `settled` chi phí `null` | Offline: `test_terminal_states_are_cleaned...`; PG: `test_terminal_states_are_cleaned_by_their_own_rule...` |
| Settle xung đột khi chụp bằng chứng | Offline: `test_a_settle_conflict_present_at_capture_refuses...` |
| Overrun được ghi nhận, không chặn dọn | Offline: `test_a_bound_overrun_is_recorded_and_cleaned_up...` |
| Lỗi giữa chừng rollback các lần xóa trước | PG: `test_a_refusal_in_the_cli_transaction_rolls_back...` (kèm chứng minh khóa chặn kết nối khác) |
| Call lạ, scope lạ, chạy lại không nhận scope mới | Offline và PG: các ca của gói trước, vẫn đạt |
| Hai kênh cùng project, kiểm tra trước kết nối | Offline: `test_the_two_channels_must_name_the_same_supabase_project`, `test_the_projects_are_checked_before...` |

Kết quả (2026-10-22, local):
- Offline (gate, runner, enforcement, ledger, recording): **166 đạt**.
- PostgreSQL local (`test_ai_cost_enforce_cleanup_pg.py` 7 ca, `test_ai_cost_enforce_runner_pg.py` 3 ca): **10 đạt**, trên
  PostgreSQL 16.15 với migration đầy đủ, một runtime tạm đã dọn. Runner PG gọi các RPC thật của `v3` qua một client kiểu
  PostgREST đặt trên kết nối PostgreSQL; kênh PostgREST thật chưa được gọi.
- Regression Windows: xem lần commit gần nhất.

## Gói chạy cụ thể: CLI ba bước

`scripts/platform/smoke_ai_cost_enforce_cleanup.py`. Biến môi trường: `DEEPLINGO_ENFORCE_SUPABASE_URL`, `DEEPLINGO_ENFORCE_DSN`.
Mọi file (snapshot, kế hoạch, bằng chứng) nằm ngoài repository.

1. **Snapshot** trước lượt chạy, file mới:
   `snapshot --expected-host HOST --project-ref REF --out <ngoài repo>/snapshot.json`
2. **Chạy runner** (sau khi có phê duyệt live): ghi các khóa vùng và video của bốn ca vào `keys`.
3. **Plan**, một `--region-id` cho mỗi vùng và một `--video-id` cho mỗi video; không xóa gì:
   `plan --expected-host HOST --project-ref REF --snapshot <snapshot.json> --region-id R1 --region-id R2 --video-id V1 --plan <ngoài repo>/plan.json`
4. **Cleanup**: khóa dòng, lưu bằng chứng, xóa đúng danh tính, đối soát bằng chứng, commit một lần:
   `cleanup --expected-host HOST --project-ref REF --snapshot <snapshot.json> --plan <plan.json>`
   Kết quả in ra có `enforce_verdict_problems`: danh sách rỗng là ca enforce đạt; khác rỗng thì ca không đạt, nhưng dữ liệu
   vẫn được dọn đúng.

## Chưa làm (phải xong trước khi xin duyệt live)

1. **Lệnh chạy runner với đường PostgREST thật:** runner nhận client và transport từ bên ngoài, nhưng chưa có bước nối với
   client Supabase thật và nhà cung cấp thật. Bước này là phần của lượt live, cần phê duyệt riêng.
2. **Ca `ledger_failure` trên live:** lỗi ở tầng client chỉ là giả lập. Trên live cần cách làm lỗi khác (ví dụ một proxy
   làm rơi phản hồi) hoặc ghi rõ ca này được kiểm chứng offline và PG, không trên live.
3. **Kiểm chứng trên dev:** chưa làm và không được làm trước phê duyệt live. Không bật cờ, không gọi AI.

## Điều không được làm trong gói này

- Không bật `enforce` mặc định, không đổi cấu hình môi trường thật, không thêm migration.
- Không gọi model trong kiểm chứng offline; không dùng khóa thật trong test.
- Không kết luận `enforce` đạt từ lượt `record`.
