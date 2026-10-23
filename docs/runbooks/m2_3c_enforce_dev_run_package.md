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
| Project | `sqlcckgdfxyrepqawahn` | `--project-ref` |
| Client và DSN | URL `SUPABASE_URL` mà app dùng để dựng client, và DSN, đều phải chỉ tới project; `DEEPLINGO_ENFORCE_SUPABASE_URL` (nếu đặt) phải bằng URL đó | kiểm tra trước **mọi** kết nối |
| Host | host DSN thực sự tới | `--expected-host`; preflight kiểm tra |
| Model | `gemini-3.5-flash-lite` | `--model`, phải bằng `AI_EXTRACTION_MODEL` |
| Provider | `gemini` | `AI_PROVIDER` |
| Base URL | `AI_BASE_URL` đã cấu hình | `--ai-base-url "$AI_BASE_URL"`; phải bằng |
| Price version | `gemini-2026-10-20` | `--price-version`; phải bằng version trong `AI_COST_PRICES` |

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

## 7. Đối soát: từng attempt với từng call

`reconcile` ghép mỗi attempt với call ledger **theo id mà journal đã ghi**, không theo thứ tự hay tổng tiền/token:

- Mỗi `provider_answer` (hoặc lỗi) được ghép với đúng một `rpc_settle_begin` trong cùng ca, nằm giữa attempt và attempt kế tiếp,
  cùng HTTP status và cùng tổng token. Không ghép được duy nhất thì là issue, không được đoán.
- Mỗi settle đã gửi được so với dòng ledger có cùng id: token, HTTP status, chi phí thực tế, scope, khóa, model, provider,
  price version, reservation. Mỗi sai lệch là một issue riêng, gắn với call id.
- Mỗi dòng ledger trong scope của lượt phải có reserve đã journal. Dòng không có reserve là `unjournaled_row`.

Mỗi issue có **lớp** và **tác động** rõ:

| Lớp | Ví dụ | Tác động lên trạng thái |
|---|---|---|
| `definite` | token của journal khác token của ledger; dòng không được journal; charge khác chi phí thực; overrun; giá khác version; released có charge | `failed`, mã thoát 5 |
| `unclear` | reservation còn mở (`reserved`); reservation hết hạn không có settle (`expired`); chi phí `null`; xung đột settle; attempt không có settle; kết quả reserve hoặc settle không được journal | `needs_reconciliation`, mã thoát 3 |
| `missing` | ca được lập kế hoạch không có `case_start` trong lượt đã kết thúc | `needs_reconciliation`, mã thoát 3 |

Trạng thái đối soát, theo thứ tự ưu tiên:

- `not_run`: không có ca nào bắt đầu và không có `run_end`. Không bao giờ là `completed`.
- `failed`: có ít nhất một issue `definite`.
- `interrupted`: không có `run_end`, hoặc có ca bắt đầu mà không kết thúc.
- `needs_reconciliation`: có issue `unclear` hoặc `missing`.
- `completed`: không issue; mọi ca đã kết thúc; mọi call đã đối soát; chi phí đã biết.

Tổng chi phí: `actual_total_usd` là `null` khi có bất kỳ call `reserved`, `expired`, hoặc `settled` mà chi phí `null`. Không bao giờ là
0 thay cho chưa biết. `released` có charge 0 đã được xác nhận là 0 (đếm riêng: `confirmed_zero_releases`). `reconcile` ghi
`accounting.json`. Mã thoát: `completed` 0; `needs_reconciliation`, `interrupted`, `not_run` 3; `failed` 5.

Verdict (kết quả enforce của các ca) và đối soát được báo riêng trong `accounting.json`. Verdict đạt không che issue đối soát.

**Lưu ý về ca `ledger_failure`:** lỗi reserve được tiêm ở client, nên lượt không biết reserve có tới database hay không. Vì vậy
ca này luôn để lại `reserve_outcome_unknown` (`needs_reconciliation`) trừ khi có bằng chứng khác. Đây là kết luận bảo thủ,
không phải lỗi của lượt; chủ dự án quyết định trên cơ sở báo cáo.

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
| Unit/fake | đối soát: bốn reproduction của rà soát, mỗi lớp issue, null, trạng thái, mã thoát qua CLI; journal, cap, preflight, project guard | `test_ai_cost_enforce_accounting.py` 16 đạt; `test_ai_cost_enforce_runner.py` và `test_ai_cost_enforce_gate.py` đạt |
| SDK/HTTP qua CLI với HTTP giả | `run_package` với SDK OpenAI và client PostgREST thật, kịch bản phản hồi của test PostgREST contract | `test_ai_cost_enforce_cli_wire.py` đạt khi test contract có mặt; **skip có lý do** khi chưa commit |
| PostgreSQL RPC thật (client kiểu PostgREST trên kết nối local) | bốn ca qua RPC; đối soát ra đúng một issue (`reserve_outcome_unknown` của `ledger_failure`); lượt gián đoạn được đối soát rồi dọn từ manifest; hai reserve đua | `test_ai_cost_enforce_runner_pg.py` và `test_ai_cost_enforce_cleanup_pg.py`: 12 đạt |
| Đối chứng âm | tắt kiểm tra token trong đối soát: 3 test thất bại; gỡ điểm dừng khi kết quả chưa rõ: 2 test thất bại; đã khôi phục | đạt |
| Regression và import-linter | toàn bộ backend | 2746 đạt, 56 skip; 19 contract giữ |

Các test PostgreSQL và một số test khác skip khi thiếu `DEEPLINGO_IT_PG_RUNTIME` hoặc khi chưa có điều kiện. Các skip này không
phải kết quả mới.

Độ bền của manifest và bằng chứng: ghi qua `atomic_write_text` (ghi file tạm, fsync file, thay thế nguyên tử, fsync thư mục khi
nền tảng cho phép). Trên Windows không fsync được thư mục, nên **không** khẳng định lượt bền qua mất điện giữa lúc thay tên
file. Journal fsync từng dòng.

## 12. Chưa được qualify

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
