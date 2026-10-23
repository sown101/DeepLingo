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

Bước 3, đối soát (chỉ đọc; ghi `accounting.json`; mã thoát 0 chỉ khi `status` là `completed`):

```bash
python -m scripts.platform.smoke_ai_cost_enforce_run reconcile --run-id "$RUN_ID" --out "$OUT" \
  --expected-host "<host>" --project-ref sqlcckgdfxyrepqawahn
```

Bước 4, dọn dẹp từ manifest (chỉ khi `status` là `completed`, hoặc khi người duyệt đã chấp nhận từng issue đã nêu):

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
3. `ran`: các ca đã chạy xong hoặc lượt đã dừng vì kết quả chưa rõ (`verdict.stopped_run`).
4. `interrupted`: tiến trình dừng giữa chừng (ngoại lệ bất kỳ); khóa vẫn có trong manifest để phục hồi.

Journal: `case_start` → `intent` → `provider_attempt` → `provider_answer` hoặc `provider_error`, hoặc `refused`,
`harness_cap`, `unknown_outcome` → `case_end`. Một ca không có `case_end` là ca bị gián đoạn.

**Lưu ý về `provider_attempt`:** ghi trước khi chuyển request tới provider, chỉ chứng minh lượt gửi đã được journal chấp nhận.
Nó không chứng minh request đã rời tiến trình hay provider đã nhận. Chỉ `provider_answer` hoặc `provider_error` sau đó cho biết
kết quả; một attempt không có một trong hai là kết quả chưa rõ.

## 6. Điều kiện dừng

- Preflight có bất kỳ `ok: false`: lượt không chạy.
- Kiểm tra project thất bại (client hoặc DSN không chỉ tới project): dừng **trước mọi kết nối**, không tạo manifest.
- Journal không ghi được: request đó không được chuyển đi.
- Trần của harness bị chạm (`harness_cap`): ca dừng, lượt báo không đạt.
- Một kết quả chưa rõ (`unknown_outcome`, gồm lỗi HTTP của provider sau một attempt): **toàn bộ lượt dừng**; các ca sau không được
  bắt đầu; không retry mù.
- Tiến trình dừng giữa chừng: manifest `interrupted`; không chạy lại cùng run ID.
- Cleanup từ chối (`CleanupRefused`): transaction rollback; không chạy lại cho đến khi đọc bằng chứng.

## 7. Đối soát: ba trạng thái và tổng null

`reconcile` in ba phần tách riêng: **kết quả enforce** (verdict trong manifest), **đối soát** (`accounting.status`), và
**kết quả cleanup** (từ lệnh `cleanup`). Trạng thái đối soát:

- `completed`: mọi ca đã kết thúc; mọi attempt có một call; mọi chi phí biết trước và nằm trong bound; không xung đột.
- `needs_reconciliation`: có kết quả chưa rõ, ca bị gián đoạn, call còn `reserved`, xung đột settle, hoặc call settled với chi phí
  `null`.
- `failed`: overrun; giá của call khác version đã chọn; attempt không có call và không có kết quả chưa rõ nào giải thích.

Tổng chi phí: `actual_total_usd` là `null` khi có bất kỳ call settled nào có chi phí `null`; không bao giờ là 0 thay cho
chưa biết. `charged_usd` gồm reservation của call có chi phí chưa biết (cách sổ tính).

Lượt chỉ đạt khi: `accounting.status == completed`, `verdict.problems` rỗng, và cleanup không từ chối.

## 8. Phục hồi

- **Lượt gián đoạn**: manifest giữ khóa. `reconcile` liệt kê ca không có `case_end` trong `interrupted_cases`.
- **Call còn `reserved`** (lượt dừng khi đang giữ reservation): cleanup từ chối cho tới khi reservation hết hạn hoặc được settle.
  Sau khi hết hạn, sổ tính đủ reservation. Chạy lại `cleanup` với cùng manifest. Đã kiểm chứng trên PostgreSQL local.
- **Cleanup lỗi giữa chừng**: transaction rollback; chạy lại cùng manifest. Kế hoạch và bằng chứng đã có.
- **Kết quả chưa rõ của provider**: không gửi lại tự động; chủ dự án quyết định trên cơ sở `reconcile`.

## 9. Bằng chứng

Mọi file nằm trong `$OUT/$RUN_ID/`, ngoài repository:

| File | Nội dung | Ghi khi |
|---|---|---|
| `manifest.json` | run ID, revision, fingerprint, project, model, price version, trần, khóa, trạng thái, verdict | mỗi trạng thái |
| `preflight.json` | từng check, đạt hay không | trước mọi thao tác |
| `snapshot.json` | budget rows có sẵn | sau `identity_saved`, trước request |
| `journal.jsonl` | mọi sự kiện trên, có seq | fsync từng dòng |
| `accounting.json` | đối soát | lệnh `reconcile` |
| `plan.json`, `plan.evidence.json` | danh tính và bằng chứng từng dòng | trước mọi lần xóa |

## 10. Tiêu chí đạt / không đạt từng ca

Ca đạt khi verdict của ca không có vấn đề và journal của ca có `case_end` với cùng số attempt, số call và số kết quả như kỳ vọng.
Lượt đạt khi cả bốn ca đạt, `accounting.status == completed`, và cleanup thành công với `snapshot_intact` và
`evidence_reconciles` đều `true`.

## 11. Bằng chứng đã có và nhãn

| Lớp | Nội dung | Kết quả |
|---|---|---|
| Unit/fake | journal, trần, đối soát, preflight, project guard, run refusal | offline, đạt |
| SDK/HTTP contract với HTTP giả | CLI `run_package`, SDK OpenAI qua recording client, PostgREST qua client Supabase thật, kịch bản phản hồi của contract test | 7 ca, đạt (`test_ai_cost_enforce_cli_wire.py`) |
| PostgreSQL RPC thật (client kiểu PostgREST trên kết nối local) | 4 ca qua RPC; hai reserve đua; lượt gián đoạn dọn từ manifest; khóa dòng chặn settle đến muộn | 12 ca PG đạt |
| Đối chứng âm | gỡ điểm dừng khi kết quả chưa rõ trong bản sao: 2 test thất bại; đã khôi phục | đạt |
| Regression và import-linter | toàn bộ backend; 19 contract | xem commit gần nhất |

## 12. Chưa được qualify

1. **PostgREST HTTP thật tới dev**: contract test thay HTTP bằng giả; chưa gọi project dev.
2. **Provider thật (Gemini)**: chưa gọi. Lượt live là lần đầu gọi thật.
3. **`ledger_failure` ở HTTP thật**: ca này dùng lỗi tiêm ở client (không phải mất quyền). Ca HTTP 503 trên reserve được kiểm
   chứng với HTTP giả, không với dev.
4. **Khóa dòng trên dev chia sẻ**: đã kiểm chứng trên PostgreSQL local; trên dev, các ghi khác vào scope của lượt sẽ chờ tới
   `lock_timeout` 30 giây rồi bị từ chối.
5. **Giá trị môi trường**: `<host>`, `<chuỗi kết nối>`, `<thư mục ngoài repository>` do chủ dự án cung cấp; preflight kiểm tra.

## 13. Không làm trong lượt này

- Không bật `enforce` trong cấu hình; không đổi cờ cloud; không áp migration; không đổi grant hay RPC.
- Không dùng ngoại lệ chờ hay ngân sách của lượt record trước.
- Không mở trần phiên M2.3s.
