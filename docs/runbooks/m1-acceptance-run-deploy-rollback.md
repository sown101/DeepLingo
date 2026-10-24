# M1 acceptance run: triển khai, nghiệm thu và rollback

Thiết kế: [m1-acceptance-run-design-v2-20261024.md](../review/m1-acceptance-run-design-v2-20261024.md).
Phạm vi: một lượt EN và một lượt ZH đầy đủ công cụ M1, chạy trên **development** trong một runtime cách ly.
Runbook này không tự cho phép chạy. Mỗi bước có điều kiện; bước áp migration và bước chạy lượt cần chủ dự án duyệt riêng.

## 1. Gói thay đổi

| Lớp | File |
|---|---|
| Migration (forward-only) | `supabase/migrations/20261024120000_acceptance_run_scope_kind.sql` |
| Ledger, scope, transport | `app/platform/llm/cost_ledger.py`, `cost_context.py`, `cost_recording.py`, `openai_compatible.py` |
| Run acceptance (mới) | `app/platform/llm/acceptance.py`, `app/platform/llm/acceptance_speech.py` |
| Cấu hình và composition | `app/platform/config.py`, `app/bootstrap/api.py`, `app/bootstrap/worker.py`, `app/bootstrap/wiring/speaking.py` |
| Đối soát, cleanup, CLI | `scripts/platform/acceptance_reconcile.py`, `acceptance_run.py`, `ai_cost_enforce_gate.py`, `smoke_ai_cost_enforce_cleanup.py` |
| Đo và ngân sách (offline) | `scripts/platform/acceptance_budget.py`, `acceptance_guard.py`, `acceptance_payloads.py`, `acceptance_payloads_worst.py` |
| Test | `tests/platform/test_acceptance_*.py` |

Khi chưa bật, không có thay đổi nào ảnh hưởng hành vi sản phẩm: `ACCEPTANCE_RUN_ID` trống thì không có scope mặc định,
không có boundary Azure, và `openai_compatible` thêm một khóa cap không được dùng.

## 2. Điều kiện trước khi làm bất cứ việc gì trên môi trường

1. Codex đã rà soát commit triển khai, và fingerprint của commit đã được ghi lại.
2. Test offline đạt (mục 3).
3. Chủ dự án duyệt **từng** bước: (a) áp migration lên dev, (b) bật runtime nghiệm thu, (c) chạy từng lượt.
4. Tài khoản dùng một lần đã tạo cho lượt; không dùng tài khoản người dùng thật.
5. Secret (khóa Gemini, Azure, DSN) nằm trong secret store của môi trường. Không ghi vào repo, không in ra log, không đưa vào
   lệnh shell. Runbook này chỉ nêu tên biến.

## 3. Kiểm tra offline (không có kết nối, không có AI)

```bash
cd backend
venv/Scripts/python.exe -m pytest -q tests/platform/test_acceptance_run.py tests/platform/test_acceptance_guard.py tests/platform/test_acceptance_budget.py tests/platform/test_acceptance_reconcile.py tests/platform/test_acceptance_migration.py tests/platform/test_acceptance_cli.py
venv/Scripts/python.exe -m pytest -q tests/platform/test_ai_cost_enforcement.py tests/platform/test_ai_cost_recording.py tests/platform/test_ai_cost_enforce_gate.py
venv/Scripts/lint-imports.exe
venv/Scripts/python.exe -m pytest -q
```

Kỳ vọng: nhóm acceptance 97 đạt; nhóm enforce hiện có không đổi; import-linter giữ đủ contract; toàn bộ backend đạt, các
skip là test PostgreSQL thiếu runtime và được ghi nhận.

## 4. Áp migration (chỉ sau duyệt bước (a))

Kiểm trước, chỉ đọc:

```sql
select pg_get_constraintdef(c.oid)
  from pg_constraint c
  join pg_class t on t.oid = c.conrelid
  join pg_namespace n on n.oid = t.relnamespace
 where n.nspname = 'v3' and t.relname = 'ai_budget_scopes' and c.conname = 'ai_budget_scopes_kind_check';
-- kỳ vọng: CHECK ((kind = ANY (ARRAY['region_preparation', 'video_preparation']))) — chưa có acceptance_run
```

Áp đúng một file, qua công cụ migration của dự án (không chạy tay từng câu):

```bash
# dùng cùng cơ chế áp migration đã dùng cho các migration ai_cost_ledger trước đó
```

Kiểm sau khi áp, chỉ đọc: câu lệnh trên phải trả về chuỗi có `acceptance_run`. Migration đã ghi vào lịch sử migration của
môi trường; không sửa, không xóa bản ghi đó.

## 5. Bật runtime nghiệm thu (chỉ sau duyệt bước (b))

Runtime cách ly là một tiến trình API và worker riêng, chỉ phục vụ tài khoản dùng một lần của lượt. Biến môi trường (tên, không giá trị):

| Biến | Giá trị | Ghi chú |
|---|---|---|
| `ENVIRONMENT` | `development` | bắt buộc; validator từ chối khác |
| `ACCEPTANCE_RUN_ID` | UUID của lượt (EN và ZH có UUID khác nhau) | rỗng = tắt |
| `ACCEPTANCE_ISOLATED` | `1` | bắt buộc khi có run id |
| `ACCEPTANCE_CAP_USD` | `0.33` (EN) hoặc `0.31` (ZH) | tối đa `0.5` |
| `ACCEPTANCE_JOURNAL_PATH` | `<thư mục ngoài repo>/<run id>/journal.jsonl` | bắt buộc |
| `AI_COST_LEDGER_MODE` | `enforce` | bắt buộc |
| `AI_COST_PRICES` | bảng giá của lượt: model với `max_input_tokens` 16000 và `max_output_tokens` 2000 | validator kiểm |
| `CONTENT_TRANSCRIPT_SOURCE` | `caption_track` | bắt buộc |
| `COMPANION_REALTIME_ENABLED` | `0` | bắt buộc |
| `AI_PROVIDER`, `AI_BASE_URL`, `AI_MODEL_NAME` | `gemini`, host Gemini, model của lượt | kiểm bằng `acceptance_runtime_report` |
| `AZURE_SPEECH_KEY`, `AZURE_SPEECH_REGION`, `GEMINI_API_KEY`, `SUPABASE_*` | từ secret store | không in ra |

Tiến trình không khởi động nếu bất kỳ điều kiện nào của validator không đạt. Đó là hành vi mong muốn.

Chạy báo cáo runtime và preflight trước mỗi lượt:

```bash
cd backend
venv/Scripts/python.exe -m scripts.platform.acceptance_runtime_report
venv/Scripts/python.exe -m scripts.platform.acceptance_run preflight --run-id <run id> --out <thư mục ngoài repo> \
  --expected-host <host DSN> --project-ref <project ref>
```

Preflight phải `ok: true`. Nếu không, không chạy lượt. Preflight có DSN ghi `pre_run_snapshot.json` **chỉ khi đạt, và chỉ một lần**: chạy lại không thay file đã có, preflight thất bại không ghi gì. Cleanup lập kế hoạch từ file này (snapshot chụp sau lượt sẽ bảo vệ chính scope của lượt).

**Hàng đợi và beat.** Runtime nghiệm thu không dùng hàng đợi mặc định. API và worker chỉ phát và nhận trên `acceptance-<run id>`:

```bash
cd backend
venv/Scripts/python.exe -m celery -A app.bootstrap.worker worker -Q acceptance-<run id>
```

Runtime không khởi động `celery beat`. Lệnh beat chung của môi trường không được chạy cho runtime này: beat phát lại intent từ DB dùng chung và thuộc về các deployment khác.

## 6. Chạy lượt (chỉ sau duyệt bước (c), từng lượt một)

**Cửa sổ nghiệm thu (bắt buộc, duyệt riêng).** Trong cả cửa sổ, deployment thường (không phải runtime nghiệm thu) phải chạy với
`CONTENT_WORK_DISPATCH_HOLD=1`. Khi cờ bật, task beat `deeplingo.reconcile_content_work_intents` không đọc DB, không phục hồi
và không phát lại intent nào; log ghi "Content reconcile held". Lý do: intent do runtime nghiệm thu tạo nằm trong DB dùng
chung, và reconciler thường sẽ phát lại nó lên hàng đợi mặc định, ngoài trần của lượt.

Trước khi mở cửa sổ:
1. Duyệt việc bật cờ trên deployment thường; xác nhận log "Content reconcile held" sau một chu kỳ beat.
2. Hàng đợi mặc định không còn message nào của intent cần giữ (không tính intent đã xong).
3. Preflight của runtime nghiệm thu không đọc được cờ của deployment khác. Đây là giới hạn đã biết: việc bật cờ được kiểm bằng
   bước 1, không bằng preflight.

Sau lượt: đối soát intent của lượt đã ở trạng thái kết thúc, rồi mới tắt cờ (duyệt riêng).

Lượt đầy đủ công cụ dùng các entry e2e M1 đã có (xem handoff `9a762d8`, mục "Toàn luồng M1"), chạy trong runtime cách ly
với tài khoản dùng một lần. Mỗi lượt có một run id, một thư mục bằng chứng, một trần.

**Điều kiện dừng toàn lượt** (bất kỳ điều nào, không chạy lại trên cùng run id):
- một lần từ chối của guard hoặc ledger (`AIBudgetExhausted`, `AIBudgetScopeLocked`, `AIBudgetMisconfigured`);
- một outcome chưa rõ (send không có answer, settle không có ack);
- số request, số lần đánh giá phát âm, giây audio hoặc ký tự TTS vượt số đếm của thiết kế;
- journal không ghi được (một lần gửi không có sự kiện trước đó thì không xảy ra).

## 7. Đối soát

```bash
venv/Scripts/python.exe -m scripts.platform.acceptance_run reconcile --run-id <run id> \
  --journal <thư mục>/<run id>/journal.jsonl --expected-host <host> --project-ref <project ref>
```

Lệnh chỉ đọc, ghi `accounting.json` cạnh journal. Mã thoát: `0` completed, `3` needs_reconciliation, `5` failed.
`failed` (có definite) không được cleanup. `needs_reconciliation` chỉ cleanup khi chủ dự án đọc báo cáo và chấp nhận.

## 8. Cleanup (sau đối soát, chỉ theo duyệt)

```bash
venv/Scripts/python.exe -m scripts.platform.acceptance_run cleanup --run-id <run id> --out <thư mục> \
  --expected-host <host> --project-ref <project ref> [--accept-unclear]
```

Cleanup lập kế hoạch từ `pre_run_snapshot.json` (không chụp snapshot mới), dùng cổng enforce: kế hoạch lưu trước khi xóa, từng dòng bằng chứng lưu trước khi xóa, từ chối khi còn reservation mở, từ chối khi kế hoạch không có scope nào của lượt. Sau khi xóa, lệnh đọc lại DB: nếu còn scope hoặc call của lượt thì báo lỗi, không báo thành công. Không xóa scope của lượt khác.

## 9. Rollback

**Trước lượt (chưa chạy):** gỡ `ACCEPTANCE_RUN_ID` và `ACCEPTANCE_ISOLATED`, khởi động lại runtime. Kiểm: không có scope mặc định
(`current_scope_budget()` trả `None` ngoài tác vụ chuẩn bị), `azure_client_options()` trả `{}`. Hành vi sản phẩm trở lại như
trước thay đổi. Migration có thể vẫn đã áp; nó không đổi hành vi khi không có scope `acceptance_run`.

**Sau lượt:** không sửa, không xóa migration cũ. Dữ liệu của lượt được dọn bằng mục 8. Nếu cần gỡ giá trị `acceptance_run`
khỏi ràng buộc, phải viết một migration forward mới, chỉ chạy khi không còn dòng nào của kind đó:

```sql
do $$
begin
  if exists (select 1 from v3.ai_budget_scopes where kind = 'acceptance_run') then
    raise exception 'acceptance_run scopes still exist; clean them up first; nothing was changed';
  end if;
end
$$;
alter table v3.ai_budget_scopes drop constraint ai_budget_scopes_kind_check;
alter table v3.ai_budget_scopes add constraint ai_budget_scopes_kind_check
  check (kind in ('region_preparation', 'video_preparation'));
```

Migration rollback này chưa được tạo thành file trong `supabase/migrations`; chỉ tạo khi có quyết định gỡ.

**Nếu ledger lỗi giữa lượt:** dừng lượt, không chạy lại trên cùng run id, đối soát các reservation mở; không hoàn tiền độc lập.

## 10. Giới hạn đã biết

- Cô lập dựa vào deployment, không lọc theo người dùng trong transport (transport không có danh tính người dùng).
- Chưa có receipt giá Azure và token audio của model; các đơn vị này là giả định bảo thủ, đối soát sau lượt.
- Độ dài câu vùng 10 × 300 ký tự là giả định; chưa đối chiếu với giới hạn sản phẩm.
- Refusal của boundary Azure là một exception: cuộc gọi TTS/PA đó thất bại như lỗi speech, scope đã dừng, lượt phải dừng theo mục 6.
- Số liệu runtime nghiệm thu chỉ được xác nhận khi chạy lượt, không phải bằng test offline.
