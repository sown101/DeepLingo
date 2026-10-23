# M2.3c: gói chạy `enforce` trên development (duyệt một lần)

Trạng thái: **sẵn để rà soát; chưa chạy.** Chỉ thực thi sau khi Codex rà soát và chủ dự án duyệt đúng run ID này. Không bật
`AI_COST_LEDGER_MODE=enforce` trong cấu hình chung: chế độ enforce chỉ có trong tiến trình của lệnh `run`.

Liên quan: [thiết kế M2.3](../product/M2_3_COST_CAPS_DESIGN.md), [gói kiểm chứng](m2_3c_enforce_gate_package.md),
[báo cáo lượt record](../review/m23b-record-dev-run-20261022.md), [trạng thái](../product/STATUS.md).

## 1. Phạm vi lượt

- Bốn ca: `sufficient`, `insufficient`, `mid_run`, `ledger_failure`. Mỗi ca dùng một khóa mới, chọn **trước** mọi thao tác
  ghi và lưu vào manifest. Không dùng vùng, video hay dữ liệu của lượt record 2026-10-22.
- Trần của lượt, đếm bởi harness (không phụ thuộc ledger): **8 intent**, **0,05 USD** worst-case theo bảng giá.
- Không mở trần phiên M2.3s, không đổi policy, không migration, không đổi grant.

## 2. Định danh

| Mục | Giá trị | Nguồn |
|---|---|---|
| Revision và fingerprint | `git rev-parse HEAD` và SHA-256 sáu file enforce | `manifest.json` (`revision`, `sha256_of_enforce_files`) |
| Project | `sqlcckgdfxyrepqawahn` (khớp host của `SUPABASE_URL` trong cấu hình hiện có) | `--project-ref` |
| Client và DSN | URL `SUPABASE_URL` mà app dùng để dựng client, và DSN, đều phải chỉ tới project; `DEEPLINGO_ENFORCE_SUPABASE_URL` (nếu đặt) phải bằng URL đó | kiểm tra trước **mọi** kết nối |
| Host | host DSN thực sự tới | `--expected-host`; preflight kiểm tra |
| Model | **Chưa xác nhận từ cấu hình.** `AI_EXTRACTION_MODEL` đang trống trong cấu hình nạp ở môi trường này; tên `gemini-3.5-flash-lite` trong báo cáo lượt record chỉ là tham chiếu, không phải nguồn xác nhận | `--model`, phải bằng `AI_EXTRACTION_MODEL` của cấu hình được duyệt |
| Provider | `gemini` (đã xác nhận trong cấu hình) | `AI_PROVIDER` |
| Base URL | host `generativelanguage.googleapis.com`, https, không có thông tin đăng nhập trong URL (đã xác nhận trong cấu hình) | `--ai-base-url "$AI_BASE_URL"`; phải bằng |
| Price version | **Chưa xác nhận.** `AI_COST_PRICES` đang trống trong cấu hình nạp ở môi trường này; giá trị `gemini-2026-10-20` trong báo cáo record không được coi là đã xác nhận | `--price-version`; phải bằng version trong `AI_COST_PRICES` |

## 3. Lệnh, đúng thứ tự

Đặt biến môi trường trước; khóa API không đưa vào lệnh hay vào repository:

```bash
export DEEPLINGO_ENFORCE_SUPABASE_URL="$SUPABASE_URL"
export DEEPLINGO_ENFORCE_DSN="<chuỗi kết nối PostgreSQL của project dev, vai trò service>"
export RUN_ID="m23c-dev-enforce-01"
export OUT="<thư mục ngoài repository>"
```

Bước 1, preflight (chỉ đọc):

```bash
python -m scripts.platform.smoke_ai_cost_enforce_run preflight --run-id "$RUN_ID" --out "$OUT" \
  --expected-host "<host đã ghi trong preflight>" --project-ref sqlcckgdfxyrepqawahn \
  --model gemini-3.5-flash-lite --price-version gemini-2026-10-20 --ai-base-url "$AI_BASE_URL" \
  --max-requests 8 --max-usd 0.05
```

Bước 2, chạy (chỉ khi preflight `ok: true` và đã duyệt; `--confirm-run-id` phải bằng `--run-id`):

```bash
python -m scripts.platform.smoke_ai_cost_enforce_run run --run-id "$RUN_ID" --confirm-run-id "$RUN_ID" --out "$OUT" \
  --expected-host "<host>" --project-ref sqlcckgdfxyrepqawahn \
  --model gemini-3.5-flash-lite --price-version gemini-2026-10-20 --ai-base-url "$AI_BASE_URL" \
  --max-requests 8 --max-usd 0.05
```

Bước 3, đối soát (chỉ đọc; ghi `accounting.json`). Mã thoát 0 chỉ khi trạng thái là `completed`:

```bash
python -m scripts.platform.smoke_ai_cost_enforce_run reconcile --run-id "$RUN_ID" --out "$OUT" \
  --expected-host "<host>" --project-ref sqlcckgdfxyrepqawahn
```

Bước 4, dọn dẹp từ manifest. Lệnh này từ chối nếu chưa có `accounting.json`. Chạy khi trạng thái là `completed`, hoặc khi chủ
dự án đã chấp nhận các issue đã nêu trong báo cáo:

```bash
python -m scripts.platform.smoke_ai_cost_enforce_run cleanup --run-id "$RUN_ID" --out "$OUT" \
  --expected-host "<host>" --project-ref sqlcckgdfxyrepqawahn
```

## 4. Giới hạn theo ca

| Ca | Intent | Worst-case USD | Attempt tới provider (kỳ vọng) | Trần của ca |
|---|---|---|---|---|
| `sufficient` | 3 | 3 × 0,0028 | 3 | 0,10 USD |
| `insufficient` | 1 | 0,0028 | 0 | 0,001 USD (dưới worst-case của request đầu) |
| `mid_run` | 3 | 3 × 0,0028 | 1 | đúng một worst-case + 1e-8 |
| `ledger_failure` | 1 | 0,0028 | 0 | 0,10 USD (reserve không xác nhận được) |
| **Tổng** | **8** | **0,0224** (trần 0,05) | **4** tối đa | |

`mid_run` không phụ thuộc số token cố định: request thứ hai chỉ bị từ chối khi request đầu settle với chi phí dương. Nếu một
phản hồi không có chi phí dương, sổ cho phép request thứ hai và lượt ghi đúng như vậy.

## 5. Trạng thái lượt

Manifest đi qua các trạng thái, mỗi trạng thái ghi trước bước kế tiếp:

1. `identity_saved`: khóa đã chọn và lưu, trước mọi kết nối tới database và mọi request.
2. `snapshot_taken`: chụp dữ liệu có sẵn (chỉ đọc).
3. `ran`: các ca đã chạy xong, hoặc lượt đã dừng vì kết quả chưa rõ (`verdict.stopped_run`).
4. `interrupted`: tiến trình dừng giữa chừng (ngoại lệ bất kỳ); khóa vẫn có trong manifest để phục hồi.

Journal ghi, cho mỗi ca: `case_start`, `intent`, `rpc_reserve_begin` (id và giá trị gửi), `rpc_reserve_ok` hoặc
`rpc_reserve_error` (kèm mã lỗi), `provider_attempt`, `provider_answer` (HTTP status và usage) hoặc `provider_error`,
`rpc_settle_begin` và `rpc_settle_ok`, rồi `case_end`. Ca bị từ chối ghi `refused`; ca bị cap ghi `harness_cap`; ca có kết quả
chưa rõ ghi `unknown_outcome`. `run_end` ghi khi lượt kết thúc.

**Lưu ý về `provider_attempt`:** ghi trước khi chuyển request tới provider, chỉ chứng minh lượt gửi được journal chấp nhận.
Nó không chứng minh request đã rời tiến trình hay provider đã nhận. Kết quả là `provider_answer` hoặc `provider_error` sau đó;
attempt không có một trong hai là kết quả chưa rõ.

## 6. Điều kiện dừng

- Preflight có bất kỳ `ok: false`: lượt không chạy.
- Kiểm tra project thất bại: dừng **trước mọi kết nối**, không tạo manifest.
- Journal không ghi được: request đó không được chuyển đi.
- Trần của harness bị chạm (`harness_cap`): ca dừng, lượt báo không đạt.
- Một kết quả chưa rõ (`unknown_outcome`, gồm lỗi HTTP của provider sau một attempt): **toàn bộ lượt dừng**; các ca sau không
  được bắt đầu; không retry mù.
- Tiến trình dừng giữa chừng: manifest `interrupted`; không chạy lại cùng run ID.
- Cleanup từ chối (`CleanupRefused`): transaction rollback; không chạy lại cho đến khi đọc bằng chứng.

## 7. Đối soát: ma trận bằng chứng hai chiều

**Định danh tương quan.** Mỗi reservation có một id (`id` của ledger). Id này đi qua mọi lớp mà không đổi:

- reserve RPC: `rpc_reserve_begin` và `rpc_reserve_ok` (hoặc `rpc_reserve_error`) mang `p_id`/`id`;
- attempt của provider: `provider_attempt` mang `call_id`, lấy từ reservation mà ledger xác nhận gần nhất trong cùng ca;
- settle RPC: `rpc_settle_begin` mang `p_id`;
- dòng ledger: `id`.

Việc ghép diễn ra **theo id**, không theo vị trí trong chuỗi sự kiện và không theo tổng tiền hay token. Lưu ý trung thực:
`call_id` trên attempt được lấy từ reservation xác nhận gần nhất trong ca; runner không sửa SDK hay transport, nên đây là
định danh được ghi lại tại thời điểm attempt, không phải một header đi cùng request.

**Ma trận hai chiều.** Mỗi dòng ledger phải có bằng chứng journal tương ứng với trạng thái của nó, và mỗi kết quả RPC đã
xác nhận trong journal phải khớp trạng thái của dòng:

| Trạng thái ledger | Bằng chứng cần có trong journal | Nếu thiếu hoặc trái |
|---|---|---|
| `settled` | reserve được xác nhận; attempt có `call_id` đó và có answer hoặc error; settle đã gửi và được xác nhận | `settled_without_settle` / `settled_without_attempt`: definite |
| `released` | release được xác nhận; không có attempt cho call đó; charge 0; không có chi phí | `released_without_release`, `released_with_charge`, `released_after_attempt`: definite |
| `expired` | reserve được xác nhận; không có settle được xác nhận | `expired_cost_unknown`: unclear, tổng chi phí null |
| `reserved` | reserve được xác nhận; chưa settle | `open_reservation`: unclear, tổng chi phí null |

Trạng thái RPC đã xác nhận trong journal (`released` nếu có release được xác nhận, `settled` nếu có settle được xác nhận,
`reserved` nếu chỉ có reserve) phải khớp trạng thái dòng; lệch là `state_mismatch`, definite.

**Token và chi phí.** So từng trường (đầu vào, đầu ra, tổng) giữa: usage của answer (đầu ra suy ra như app là `tổng - đầu vào`),
settle đã gửi, và dòng ledger. Thiếu usage (`None`) khác với usage 0 (`0`): thiếu ở một phía và có số ở phía kia là mismatch;
thiếu cả hai là unclear (`usage_missing`). Tổng phải bằng đầu vào cộng đầu ra. Chi phí được tính lại từ chính số token của
dòng theo bảng giá **đã lưu trong manifest** (`prices`); lệch là `cost_mismatch`, definite; thiếu giá của model là unclear.

**Lớp issue và tác động:**

| Lớp | Ví dụ | Trạng thái | Mã thoát |
|---|---|---|---|
| `definite` | token ledger khác journal; trạng thái ledger khác trạng thái RPC đã xác nhận; settled không có attempt; chi phí không khớp token; trùng attempt hoặc settle | `failed` | 5 |
| `unclear` | reservation còn mở; hết hạn không settle; chi phí null; thiếu usage; attempt chưa có settle; ack của reserve, settle hoặc release không được journal; giá model không có | `needs_reconciliation` | 3 |
| `missing` | ca đã lập kế hoạch không có `case_start` trong lượt đã kết thúc | `needs_reconciliation` | 3 |

Trạng thái đối soát, theo thứ tự ưu tiên: `not_run` (không ca nào và không `run_end`), `failed`, `interrupted`
(không có `run_end` hoặc ca chưa kết thúc), `needs_reconciliation`, `completed`.

**Ma trận danh tính ở từng biên.** Mỗi biên được kiểm cả hai chiều: thiếu, thừa, sai ID, sai case, sai key.

| Biên | Kiểm tra | Nếu sai |
|---|---|---|
| Reserve RPC | ack có lệnh gửi cùng id, case, key; lệnh gửi không ack là unclear | `reserve_ack_without_send`, `reserve_identity_mismatch`: definite |
| Settle RPC | ack có lệnh gửi cùng id, case, key; lệnh gửi không ack là unclear; settle phải thuộc attempt cùng case và key | `settle_ack_without_send`, `settle_identity_mismatch`, `settle_without_attempt`: definite |
| Release RPC | ack có lệnh gửi cùng id | `release_ack_without_send`: definite |
| Answer và error | ghép theo `call_id` với attempt cùng case và key; attempt không có outcome là unclear; outcome không có attempt mở cùng ID là definite; outcome có ID thuộc case hoặc key khác là definite | `outcome_without_attempt`, `outcome_identity_mismatch`, `outcome_before_attempt`: definite; `outcome_without_call_id`, `attempt_without_outcome`: unclear |
| Attempt | có `call_id`; có reserve được xác nhận cùng ID | `attempt_without_call_id` (unclear), `attempt_without_reservation` (definite) |
| Sự kiện theo case | case đã bắt đầu; key khớp key đã chốt | `event_without_case_start`, `event_key_mismatch`: definite |
| Journal đến ledger | mọi ID đã xác nhận phải có dòng ledger | `missing_ledger_row` (definite, gắn call id); tổng chi phí thực tế là null |
| Ledger đến journal | mọi dòng trong scope của lượt phải có reserve đã journal | `unjournaled_row`: definite |

**Bằng chứng trùng và thiếu.** Reserve được ledger thử lại với cùng id khi chưa có kết quả; id làm các lần thử này idempotent,
nên nhiều `rpc_reserve_begin` cùng id không tự nó là bằng chứng trùng. Trùng ack, trùng settle, trùng attempt, hoặc settle
không có attempt là bằng chứng trùng hoặc thiếu và được báo riêng.

Tổng chi phí: `actual_total_usd` là `null` khi có bất kỳ dòng `reserved`, `expired`, hoặc `settled` mà chi phí null. Không
bao giờ là 0 thay cho chưa biết. `released` có charge 0 đã được xác nhận là 0 (đếm riêng: `confirmed_zero_releases`).

Mã thoát: `completed` 0; `needs_reconciliation`, `interrupted`, `not_run` 3; `failed` 5. `reconcile` ghi `accounting.json`.
Verdict (kết quả enforce của các ca) và đối soát được báo riêng.

**Ca `ledger_failure`.** Lỗi reserve được tiêm ở client nên không biết reserve có tới database hay không; lỗi release cũng vậy.
Ca này để lại `reserve_failed_unknown` và `release_outcome_unknown` (unclear), nên lượt ở `needs_reconciliation` trừ khi có
bằng chứng khác. Đây là kết luận bảo thủ, không phải lỗi của lượt; chủ dự án quyết định trên cơ sở báo cáo.

## 8. Phục hồi

- **Lượt gián đoạn**: manifest giữ khóa, trạng thái `interrupted`. Chạy `reconcile` để liệt kê ca không kết thúc (`case_states`).
- **Cleanup chỉ chạy sau khi có `accounting.json`** (lệnh `reconcile` đã chạy). Cleanup không kiểm tra trạng thái `completed`:
  với lượt gián đoạn hoặc cần đối soát, chủ dự án quyết định trên cơ sở báo cáo rồi mới chạy `cleanup`.
- **Call còn `reserved`** (lượt dừng khi đang giữ reservation): cleanup từ chối cho tới khi reservation hết hạn hoặc được settle.
  Sau khi hết hạn, sổ tính đủ reservation. Chạy lại `cleanup`. Đã kiểm chứng trên PostgreSQL local.
- **Cleanup lỗi giữa chừng**: transaction rollback; chạy lại với cùng manifest.
- **Kết quả chưa rõ của provider**: không gửi lại tự động; chủ dự án quyết định trên cơ sở `reconcile`.

## 9. Bằng chứng

Mọi file nằm trong `$OUT/$RUN_ID/`, ngoài repository:

| File | Nội dung | Ghi khi |
|---|---|---|
| `manifest.json` | run ID, revision, fingerprint, project, model, price version, trần, khóa, trạng thái, verdict | mỗi trạng thái (ghi nguyên tử, xem mục 11) |
| `preflight.json` | từng check, đạt hay không | trước mọi thao tác |
| `snapshot.json` | budget rows có sẵn | sau `identity_saved`, trước request |
| `journal.jsonl` | mọi sự kiện trên, có seq | fsync từng dòng |
| `accounting.json` | đối soát: trạng thái, issue có lớp, totals, mã thoát | lệnh `reconcile` |
| `plan.json`, `plan.evidence.json` | danh tính và bằng chứng từng dòng | trước mọi lần xóa |

Manifest không chứa khóa API.

## 10. Tiêu chí đạt / không đạt

Lượt đạt khi: `accounting.status == completed` (mã thoát 0), `verdict.problems` rỗng, và cleanup thành công với
`snapshot_intact` và `evidence_reconciles` đều `true`. Mọi trạng thái khác là chưa đạt, kể cả khi cleanup thành công.

## 11. Bằng chứng đã có và nhãn

| Lớp | Nội dung | Kết quả (2026-10-23, local) |
|---|---|---|
| Unit/fake | ma trận danh tính ở từng biên (thiếu toàn bộ dòng, thiếu một dòng giữa nhiều dòng, answer và error sai ID, thiếu ID, outcome của case khác, ack không có lệnh gửi, sự kiện của case chưa bắt đầu, sai key), mã thoát qua CLI; ma trận hai chiều: ba reproduction của rà soát (settled không có bằng chứng; released với settle trong journal; token sai với tổng đúng), thiếu và trùng bằng chứng, usage thiếu và usage 0, chi phí tính lại, trạng thái, mã thoát qua CLI | `test_ai_cost_enforce_accounting.py` 46 đạt; runner, gate và CLI qua contract đạt |
| SDK/HTTP qua CLI với HTTP giả | `run_package` với SDK OpenAI và client PostgREST thật, kịch bản phản hồi của test PostgREST contract (dependency tích hợp bắt buộc, import trực tiếp) | `test_ai_cost_enforce_cli_wire.py` 7 đạt |
| PostgreSQL RPC thật (client kiểu PostgREST trên kết nối local) | bốn ca qua RPC; đối soát ra đúng hai issue unclear của `ledger_failure`; hai dòng ledger thật bị sửa (một settled thành released, một dòng đổi token) bị bắt là definite; lượt gián đoạn được đối soát rồi dọn; hai reserve đua | `test_ai_cost_enforce_runner_pg.py` và `test_ai_cost_enforce_cleanup_pg.py`: 13 đạt |
| Đối chứng âm | tắt kiểm tra token: 3 test thất bại; gỡ điểm dừng khi kết quả chưa rõ: 2 test; tắt kiểm tra thiếu dòng ledger: 5 test; tắt kiểm tra trạng thái settled: 1 test; đã khôi phục từng bản | đạt |
| Regression và import-linter | toàn bộ backend | 2776 đạt, 57 skip; 19 contract giữ |

Các test PostgreSQL skip khi thiếu `DEEPLINGO_IT_PG_RUNTIME`. Test CLI qua contract **không** skip khi thiếu file: nó import trực tiếp `tests/platform/test_ai_cost_enforce_postgrest_contract.py`, nên checkout cần file đó (xem mục 12). Các skip này không
phải kết quả mới.

Độ bền của manifest và bằng chứng: ghi qua `atomic_write_text` (ghi file tạm, fsync file, thay thế nguyên tử, fsync thư mục khi
nền tảng cho phép). Trên Windows không fsync được thư mục, nên **không** khẳng định lượt bền qua mất điện giữa lúc thay tên
file. Journal fsync từng dòng.

## 12. Chưa được qualify

0. **Dependency tích hợp bắt buộc**: `tests/platform/test_ai_cost_enforce_cli_wire.py` import trực tiếp `tests/platform/test_ai_cost_enforce_postgrest_contract.py`. File đó phải được commit cùng nhánh; checkout sạch không chạy đủ bộ test cho đến khi có. Không dùng skip để che việc thiếu file.

1. **PostgREST HTTP thật tới dev**: test contract thay HTTP bằng giả; chưa gọi project dev.
2. **Provider thật (Gemini)**: chưa gọi. Lượt live là lần đầu gọi thật.
3. **`ledger_failure` ở HTTP thật**: lỗi reserve được tiêm ở client; ca 503 ở HTTP được kiểm chứng với HTTP giả, không với dev.
4. **Khóa dòng trên dev chia sẻ**: đã kiểm chứng trên PostgreSQL local; trên dev, các ghi khác vào scope của lượt chờ tới
   `lock_timeout` 30 giây rồi bị từ chối.
5. **Độ bền khi mất điện**: xem mục 11; chưa kiểm chứng trên Windows và trên hệ thống tệp của dev.
6. **Giá trị môi trường**: `<host>`, `<chuỗi kết nối>`, `<thư mục ngoài repository>` do chủ dự án cung cấp; preflight kiểm tra.

## 13. Không làm trong lượt này

- Không bật `enforce` trong cấu hình; không đổi cờ cloud; không áp migration; không đổi grant hay RPC.
- Không dùng ngoại lệ chờ hay ngân sách của lượt record trước.
- Không mở trần phiên M2.3s.

## 14. Bàn giao tích hợp

**Commit.** Chuỗi enforce hiện tại kết thúc ở `440de02` (đối soát theo ma trận danh tính ở từng biên). Các commit trước nằm
trong cùng nhánh: `090729e`, `b8c208f`, `3fbf9e7`, `19b5238`, `0506138`. Implementation không đổi trong vòng bàn giao này.

**Dependency bắt buộc: test PostgREST contract.** `tests/platform/test_ai_cost_enforce_postgrest_contract.py` là file chưa
commit (của Codex). `tests/platform/test_ai_cost_enforce_cli_wire.py` import trực tiếp file này và không skip khi thiếu. Trên
checkout sạch, bộ test CLI qua contract lỗi import cho đến khi file được commit trên cùng nhánh. Không dùng skip để che việc
thiếu file. Commit của file này thuộc Codex; không có commit nào trong gói này chứa nó.

**Bằng chứng mới (chạy lại trên `440de02`, không dùng số lịch sử).**
- Bộ enforce (đối soát, runner, gate, CLI qua contract): 99 đạt.
- Regression và import-linter chạy trên cùng code của `440de02` trước khi commit: 2776 đạt, 57 skip; 19 contract giữ.
- Các skip là test PostgreSQL thiếu `DEEPLINGO_IT_PG_RUNTIME` và một số suite khác có điều kiện môi trường; không phải kết quả mới.
- PostgreSQL local trên `440de02`: 13 đạt (runtime tạm đã dừng và xóa).

**Các issue dự kiến của ca `ledger_failure`.** Lỗi reserve và release được tiêm ở client, nên lượt không biết reserve có tới
database hay không. Đối soát sẽ báo đúng hai issue, cả hai `unclear`, gắn ca `ledger_failure`:
- `reserve_failed_unknown`: reserve thất bại không phải từ chối của ngân sách;
- `release_outcome_unknown`: release không có ack.

Kết quả: trạng thái `needs_reconciliation`, mã thoát 3. Ca này không có attempt tới provider, nên không tạo chi phí. Đây là kết
luận bảo thủ, không phải lỗi của lượt. Nếu các ca khác sạch, lượt chỉ còn hai issue này; lượt không được coi là `completed` nếu
không có bằng chứng khác về ca này. Ca `insufficient` và `mid_run` không tạo issue khi hành vi đúng như kỳ vọng.

**Điều kiện cleanup.**
- Lệnh `reconcile` đã chạy và `accounting.json` tồn tại; nếu thiếu, cleanup từ chối trước mọi kết nối.
- Không có call được lập kế hoạch đang `reserved`; nếu có, cleanup từ chối cho tới khi reservation hết hạn hoặc được settle.
- Kiểm tra project chạy trước mọi kết nối; kế hoạch (identity) lưu trước mọi lần xóa; bằng chứng từng dòng lưu trước khi xóa.
- Trạng thái `completed` là điều kiện thông thường. Với `needs_reconciliation`, `interrupted` hoặc `failed`, chỉ dọn sau khi
  chủ dự án đọc báo cáo và chấp nhận từng issue; lệnh cleanup không tự kiểm tra việc chấp nhận này.
- Cleanup chạy trong một transaction; mọi lỗi rollback. Kế hoạch và bằng chứng được giữ để chạy lại.

**Phạm vi phê duyệt.** Phê duyệt cho lượt record `3ed1aea` không áp dụng cho lượt enforce này. Lượt enforce cần phê duyệt mới,
gắn với run ID mới, model và price version đã xác nhận từ cấu hình, và sau khi Codex rà soát gói. Không dùng lại trần, ngoại lệ
hay kết quả của lượt cũ.

**Trạng thái hiện tại.** Chưa chạy dev, chưa gọi AI có phí, chưa bật `enforce`, chưa thay cấu hình cloud. Không in khóa API hay
chuỗi kết nối; chỉ ghi nhận có khóa trong môi trường. Việc cần làm trước khi duyệt: xác nhận `AI_EXTRACTION_MODEL` và
`AI_COST_PRICES` từ cấu hình được duyệt, và commit file contract test trên cùng nhánh.

