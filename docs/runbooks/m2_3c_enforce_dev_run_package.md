# M2.3c: gói chạy `enforce` trên development (duyệt một lần)

Trạng thái: **sẵn để rà soát; chưa chạy.** Gói này chỉ được thực thi sau khi chủ dự án duyệt đúng lượt này (run ID cụ thể),
và sau khi Codex rà soát. Không bật `AI_COST_LEDGER_MODE=enforce` trong cấu hình chung: chế độ enforce chỉ có trong tiến
trình chạy của lượt này, do `build_recording_client(mode="enforce")` tạo.

Liên quan: [thiết kế M2.3](../product/M2_3_COST_CAPS_DESIGN.md), [gói kiểm chứng](m2_3c_enforce_gate_package.md),
[báo cáo lượt record](../review/m23b-record-dev-run-20261022.md), [trạng thái](../product/STATUS.md).

## 1. Phạm vi lượt

- Bốn ca của gói: `sufficient`, `insufficient`, `mid_run`, `ledger_failure`. Mỗi ca dùng một khóa mới (vùng hoặc video mới);
  không dùng lại vùng, video hay dữ liệu của lượt record 2026-10-22.
- Trần của lượt (độc lập với ledger): **8 request được tính (intent)**, **0,05 USD** worst-case theo bảng giá. Trần này
  không kế thừa ngoại lệ hay ngân sách của lượt record.
- Không mở trần phiên M2.3s, không đổi policy, không migration, không đổi grant.

## 2. Định danh: revision, fingerprint, project, model, provider, price version

| Mục | Giá trị | Nguồn xác minh |
|---|---|---|
| Revision | `git rev-parse HEAD` tại thời điểm chạy, ghi vào manifest | `manifest.json` (`revision`) |
| Fingerprint | SHA-256 sáu file enforce (gate, db, runner, journal, run, cleanup) | `manifest.json` (`sha256_of_enforce_files`) |
| Project | `sqlcckgdfxyrepqawahn` | `--project-ref`; preflight kiểm tra cả PostgREST URL và DSN |
| Database host | host mà DSN thật sự tới | `--expected-host`; preflight kiểm tra |
| Model | `gemini-3.5-flash-lite` (lượt record đã dùng) | `--model`; phải bằng `AI_EXTRACTION_MODEL` |
| Provider | `gemini` | `AI_PROVIDER` |
| Base URL | giá trị `AI_BASE_URL` đã cấu hình | `--ai-base-url "$AI_BASE_URL"`; preflight kiểm tra bằng nhau |
| Price version | `gemini-2026-10-20` | `--price-version`; phải bằng version trong `AI_COST_PRICES` |

Preflight dừng lượt nếu bất kỳ mục nào không khớp.

## 3. Tài nguyên và dữ liệu

- Tài nguyên thử: bốn khóa mới do runner sinh. Ba khóa vùng (`sufficient`, `insufficient`, `ledger_failure`) và một khóa
  video (`mid_run`). Không chọn vùng hay video có sẵn; không sửa Library item, transcript hay nội dung chia sẻ.
- Dữ liệu có sẵn: được chụp bằng `snapshot` trước khi có bất kỳ mutation nào. Cleanup chỉ xóa scope và call có danh tính đã
  chứng minh là của lượt.
- Điều kiện trước khi chạy: không có work intent đang mở trên project (preflight kiểm tra `video_work_intents`).
- Không có Celery worker hay Beat đang chạy trên máy chạy thử (kiểm tra bằng tay trước lượt, ghi vào `preflight.json`).

## 4. Các lệnh, đúng thứ tự

Đặt biến môi trường trước (không đưa khóa vào lệnh hay vào repository):

```bash
export DEEPLINGO_ENFORCE_SUPABASE_URL="<PostgREST URL của project dev>"
export DEEPLINGO_ENFORCE_DSN="<chuỗi kết nối PostgreSQL của project dev, vai trò service>"
export RUN_ID="m23c-dev-enforce-01"
export OUT="<thư mục ngoài repository>"
```

Bước 1, preflight (chỉ đọc, không gọi AI, không ghi vào dữ liệu):

```bash
python -m scripts.platform.smoke_ai_cost_enforce_run preflight --run-id "$RUN_ID" --out "$OUT" \
  --expected-host "<host pooler/db đã ghi trong preflight>" --project-ref sqlcckgdfxyrepqawahn \
  --model gemini-3.5-flash-lite --price-version gemini-2026-10-20 --ai-base-url "$AI_BASE_URL" \
  --max-requests 8 --max-usd 0.05
```

Bước 2, chạy (chỉ sau khi preflight `ok: true` và có phê duyệt; `--confirm-run-id` phải bằng `--run-id`):

```bash
python -m scripts.platform.smoke_ai_cost_enforce_run run --run-id "$RUN_ID" --confirm-run-id "$RUN_ID" --out "$OUT" \
  --expected-host "<host đã ghi trong preflight>" --project-ref sqlcckgdfxyrepqawahn \
  --model gemini-3.5-flash-lite --price-version gemini-2026-10-20 --ai-base-url "$AI_BASE_URL" \
  --max-requests 8 --max-usd 0.05
```

Bước 3, đối soát (chỉ đọc; ghi `accounting.json`):

```bash
python -m scripts.platform.smoke_ai_cost_enforce_run reconcile --run-id "$RUN_ID" --out "$OUT" \
  --expected-host "<host>" --project-ref sqlcckgdfxyrepqawahn
```

Bước 4, dọn dẹp từ manifest đã lưu (chỉ sau khi bước 3 không có `issues`, hoặc sau khi người duyệt chấp nhận các issue đã nêu):

```bash
python -m scripts.platform.smoke_ai_cost_enforce_run cleanup --run-id "$RUN_ID" --out "$OUT" \
  --expected-host "<host>" --project-ref sqlcckgdfxyrepqawahn
```

Lệnh `cleanup` lập danh tính (`plan.json`) từ khóa đã lưu trong manifest, nếu chưa có, rồi khóa dòng, lưu bằng chứng, xóa đúng
danh tính trong một transaction và đối soát bằng chứng. Kết quả in ra có `enforce_verdict_problems`.

## 5. Giới hạn theo ca

| Ca | Intent được tính | Worst-case USD (bảng giá thật) | Gửi tới provider kỳ vọng |
|---|---|---|---|
| `sufficient` | 3 | 3 × 0,0028 = 0,0084 | 3 |
| `insufficient` | 1 | 0,0028 | 0 |
| `mid_run` | 3 | 3 × 0,0028 = 0,0084 | 1 |
| `ledger_failure` | 1 | 0,0028 | 0 |
| **Tổng** | **8** | **0,0224** (trần 0,05) | **4** tối đa |

Mỗi intent được tính trước khi ghi journal. Trần bị chạm thì ca dừng với lý do `harness_cap` và lượt báo không đạt.

## 6. Trạng thái trước, trong và sau lượt

- **Trước**: `AI_COST_LEDGER_MODE=off` trong cấu hình chung (không đổi). Manifest `state=created`, sau đó `snapshot_taken`.
- **Trong**: chế độ enforce chỉ trong tiến trình của lệnh `run`. `journal.jsonl` ghi mỗi intent, mỗi lần gửi tới provider
  (`provider_send`, trước khi chuyển đi), mỗi phản hồi và lỗi. Manifest `state=ran` khi xong các ca.
- **Sau**: `accounting.json` có đối soát. `plan.json`, `plan.evidence.json` và manifest giữ bằng chứng cho đến khi chủ dự án
  xác nhận. Manifest không chứa khóa API.

## 7. Điều kiện dừng

Lượt dừng (và không dọn) khi:

- preflight có bất kỳ `ok: false`;
- journal không ghi được (`JournalError`): request đó không được gửi;
- trần của harness bị chạm (`harness_cap`);
- một kết quả chưa rõ (`unknown_outcome`): ca đó dừng, không retry mù, và kết quả được báo;
- đối soát có `issues`: không dọn tự động, chủ dự án quyết định;
- cleanup từ chối (`CleanupRefused`): transaction rollback; không chạy lại cho đến khi đọc bằng chứng.

## 8. Manifest và bằng chứng

Tất cả nằm trong `$OUT/$RUN_ID/`, ngoài repository:

| File | Nội dung | Ghi khi |
|---|---|---|
| `manifest.json` | run ID, revision, fingerprint, project, model, price version, trần, khóa, trạng thái, đường dẫn | trước snapshot, sau mỗi giai đoạn |
| `preflight.json` | từng check, đạt hay không, chi tiết | trước mọi mutation |
| `snapshot.json` | budget rows có sẵn | trước mọi request |
| `journal.jsonl` | mọi intent, provider_send, provider_answer, lỗi, refused, unknown_outcome | fsync trước mỗi bước |
| `accounting.json` | đối soát tách khỏi verdict | lệnh reconcile |
| `plan.json`, `plan.evidence.json` | danh tính và bằng chứng từng dòng | trước mọi lần xóa |

## 9. Phục hồi

- **Process dừng giữa lượt**: manifest có trạng thái gần nhất; journal còn đủ intent và send. Chạy `reconcile` để biết gì đã
  rời process. Không chạy lại `run` với cùng run ID (lệnh từ chối vì manifest đã tồn tại).
- **Mất phản hồi sau reserve**: sổ giữ `reserved`, rồi `expired` và được tính đủ reservation. Reconcile báo đúng.
- **Provider nhận request nhưng kết quả chưa rõ**: `unknown_outcome` trong journal; call có chi phí `null` hoặc `reserved`.
  Không gửi lại tự động. Chủ dự án quyết định.
- **Cleanup lỗi giữa chừng**: transaction rollback; chạy lại `cleanup` với cùng manifest. Kế hoạch và bằng chứng đã có,
  nên lần chạy sau không nhận thêm dòng.

## 10. Tiêu chí đạt / không đạt từng ca

- **Verdict** (`verdict.problems` trong manifest): mỗi ca đúng số request gửi, đúng `budget_stop`, đúng danh sách từ chối,
  không gửi khi chưa reserve, không `unknown_outcome`, không `harness_cap`.
- **Đối soát** (`accounting.json`): không `issues`. Mọi send có một call; mọi answer có call settled hoặc expired; token và
  price version khớp; null vẫn là null.
- **Cleanup**: `snapshot_intact: true`, `evidence_reconciles: true`, không `CleanupRefused`.

Lượt đạt khi cả ba đều đạt cho bốn ca. Verdict đạt không đủ nếu đối soát có issue; cleanup thành công không che verdict thất bại.

## 11. Phần chưa được qualify

Các mục dưới đây không được kiểm chứng trong gói này và phải được ghi nhận khi báo kết quả:

1. **PostgREST HTTP thật**: đường ghi sổ đã kiểm chứng với client thật của ứng dụng và HTTP giả (test contract của Codex),
   và RPC thật trên PostgreSQL local qua client kiểu PostgREST. Chưa kiểm chứng HTTP thật tới project dev.
2. **Provider thật**: chưa gọi Gemini trong gói này. Lượt live là lần đầu gọi thật của runner.
3. **`ledger_failure` trên live**: lỗi được tiêm ở tầng client (reserve và release không trả lời). Lỗi này không làm mất quyền
   hay phá RPC trên dev. Điều nó chứng minh: nhà cung cấp không được gọi khi reserve không xác nhận được, và sổ không ghi call.
   Nó không chứng minh PostgREST thật mất quyền.
4. **Hành vi khóa dòng trên dev chia sẻ**: đã kiểm chứng trên PostgreSQL local. Trên dev, cleanup khóa scope và call của lượt;
   các ghi khác đến cùng scope sẽ chờ tới `lock_timeout` (30 giây) hoặc bị từ chối.
5. **Các thông số cần người duyệt điền thật**: `<PostgREST URL>`, `<chuỗi kết nối>`, `<host>` và `<thư mục ngoài repository>` là
   giá trị môi trường của chủ dự án, không có trong repository. Preflight xác minh chúng trước khi chạy.

## 12. Không làm trong lượt này

- Không bật `enforce` trong cấu hình; không đổi cờ môi trường cloud; không áp migration; không đổi grant hay RPC.
- Không dùng ngoại lệ chờ hay ngân sách của lượt record trước.
- Không mở trần phiên M2.3s.
