# Gói duyệt vận hành: Áp migration M2.3c (Mã lỗi chi phí Content & Ràng buộc an toàn) trên Dev

> **Trạng thái:** Đã thực thi và kiểm chứng thành công trên Dev `sqlcckgdfxyrepqawahn` ngày 2026-10-22 (gói `a764a62`: preflight `BASE` đạt, diễn tập rollback 19/19 PASS, áp migration `20261021150000`, post-apply 19/19 PASS, `fixture_residue = 0`) — **GIỮ `AI_COST_LEDGER_MODE=off` / CHƯA BẬT ENFORCE**.
> **Tài liệu tham chiếu:** [M2_3_COST_CAPS_DESIGN.md](../product/M2_3_COST_CAPS_DESIGN.md) mục 8–9, [m23c-failure-codes-pg-local-run.md](../archive/legacy-plans/review/m23c-failure-codes-pg-local-run.md), [m2_3a_dev_approval_package.md](m2_3a_dev_approval_package.md), [STATUS.md](../product/STATUS.md).
> **Thư mục làm việc thống nhất:** `backend/`

---

## 1. Thông tin định danh & Phạm vi

- **Môi trường đích:** Supabase Hosted Development (`ENVIRONMENT=development`).
- **Project Reference bắt buộc:** `sqlcckgdfxyrepqawahn` (biến môi trường `DEEPLINGO_IT_PROJECT_REF` và cờ `--target dev --confirm-dev`).
- **Target DSN:** `DEEPLINGO_LEDGER_PG_DSN` kết nối trực tiếp hoặc Session Pooler (`port 5432`) dưới quyền `postgres`. *(Cấm cổng `6543` Transaction Pooler vì không duy trì được session role).*
- **Định danh phiên áp migration:** `application_name = 'm23c-migration-apply'`.
- **Phụ thuộc migration trước (bắt buộc có trong `supabase_migrations.schema_migrations`):**
  1. `region_preparation_m1s2` (version `20261018204617` trên dev hoặc `20261019120000` trên local)
  2. `20261021130000` (`ai_cost_ledger_m2_3a`)
  3. `20261021140000` (`ai_cost_ledger_m2_3b`, 14/14 ca PASS, residue = 0 tại commit `8fd7e2f`)
- **File migration M2.3c:**
  - `supabase/migrations/20261021150000_ai_budget_failure_codes_m2_3c.sql` (ledger `20261021150000`, `ai_budget_failure_codes_m2_3c`).
- **Trình thực thi kiểm chứng & đối soát thống nhất:**
  - `scripts/platform/verify_m2_3c_dev_package.py` (import trực tiếp `ALL_CASES`, `COUNTS_SQL`, `COUNT_NAMES` từ `scripts/platform/verify_content_failure_pg_m2_3c.py` của Claude tại `4dbc45d`).
- **Ranh giới an toàn tuyệt đối:**
  - **CẤM chạy trực tiếp CLI `scripts/platform/verify_content_failure_pg_m2_3c.py` (`main()` / `replay()`) trên dev**, vì hàm `replay()` của runner local thực hiện `DROP DATABASE IF EXISTS`, tạo schema `auth` giả và replay lại 73 migration lịch sử. Trên dev chỉ chạy qua `scripts/platform/verify_m2_3c_dev_package.py`.
  - Giữ cờ `AI_COST_LEDGER_MODE=off`, không gọi bất kỳ mô hình AI nào.
  - Không bật chế độ `enforce` của transport trong đợt này.
  - Mọi kiểm chứng tồn dư (`fixture_residue`) đều đối chiếu theo **UUID fixture đã ghi trước vào manifest (`it-m23c-manifest.json`) kết hợp marker riêng của fixture** (`external_video_id = 'm23c'`, `preparation_version = 'm23c-check'`, `claim_token = '11111111-1111-4111-8111-111111111111'`). Số dòng toàn bảng (`supplementary_table_counts`) chỉ mang tính thông tin bổ sung vì dữ liệu khác trên dev có thể thay đổi đồng thời.

---

## 2. Đối chiếu chi tiết RPC, Constraint & Bộ kiểm tra thống nhất (`inspect_state`)

### 2.1. Ràng buộc `video_work_failure_metadata_chk` trên `v3.video_work_intents`

| Đặc điểm | Bản nền (`BASE` — `20261001115831_..._corrective.sql`) | Bản đích (`M23C` — `20261021150000`) |
|---|---|---|
| **Biểu thức `pg_get_constraintdef(c.oid)` chuẩn hóa** | So khớp **toàn bộ chuỗi định nghĩa ràng buộc** với `EXPECTED_BASE_CONSTRAINT_DEF` (12 mã `failure_code`, không chỉ tìm chuỗi con) | So khớp **toàn bộ chuỗi định nghĩa ràng buộc** với `EXPECTED_M23C_CONSTRAINT_DEF` (14 mã `failure_code`) |
| **Điều kiện NULL** | `(failure_class IS NULL AND failure_code IS NULL AND last_error_at IS NULL)` | **Giữ nguyên** |
| **Các `failure_class` cho phép** | `'transient'`, `'permanent'`, `'unknown'` | **Giữ nguyên** |
| **Các `failure_code` cho phép** | **12 mã:**<br>`transient_timeout`, `transient_network`, `provider_rate_limit`, `provider_temporary`, `database_temporary`, `content_unavailable`, `validation_failed`, `invariant_violation`, `configuration_error`, `unknown_failure`, `lease_lost`, `retry_exhausted` | **14 mã** (bổ sung 2 mã chi phí):<br>• *12 mã cũ giữ nguyên*<br>• **`budget_exhausted`** (vĩnh viễn: vượt trần chi phí vùng/video)<br>• **`budget_unavailable`** (tạm thời: không thể giữ chỗ chi phí) |
| **Điều kiện `last_error_at`** | `last_error_at IS NOT NULL` khi có lỗi | **Giữ nguyên** |

### 2.2. Hàm RPC `v3.record_content_work_failure` & Lịch sử Migration

Hàm `inspect_state(conn, tracked_ids)` trong `scripts/platform/verify_m2_3c_dev_package.py` thực thi **cùng một bộ kiểm tra đầy đủ** cho cả 4 chế độ (`preflight`, `rollback-rehearsal`, `reconcile`, `post-apply`), chặn mọi sai lệch (`exit code 2`):

1. **Phiên đang chạy (`pg_stat_activity`):** Không có kết nối nào khác mang `application_name = 'm23c-migration-apply'`. Nếu còn phiên đang mở $\rightarrow$ trạng thái `ACTIVE_APPLY_SESSION` (dừng ngay).
2. **Lịch sử migration (`supabase_migrations.schema_migrations`):**
   - Bắt buộc có đủ 3 tiền điều kiện: `m1s2` (`20261018204617` hoặc `20261019120000`), `m23a` (`20261021130000`), `m23b` (`20261021140000`).
   - Kiểm tra sự hiện diện của dòng `20261021150000` (`ai_budget_failure_codes_m2_3c`): bắt buộc `False` khi ở trạng thái `BASE` và `True` khi ở trạng thái `M23C_APPLIED`.
3. **Định nghĩa Constraint đầy đủ (`pg_get_constraintdef`):**
   - Phải khớp chính xác 100% với `EXPECTED_BASE_CONSTRAINT_DEF` (trạng thái `BASE`) hoặc `EXPECTED_M23C_CONSTRAINT_DEF` (trạng thái `M23C`). Mọi biểu thức khác đều bị gắn nhãn `DRIFT` và chặn.
4. **Siêu dữ liệu & Thân hàm RPC (`pg_proc`):**
   - Đúng 1 overload `v3.record_content_work_failure`.
   - Chữ ký đối số (`pg_get_function_identity_arguments`): `p_intent_id uuid, p_claim_token uuid, p_claim_epoch bigint, p_failure_class text, p_failure_code text, p_explicit_retry boolean`.
   - Kiểu trả về (`pg_get_function_result`): `text`.
   - Ngôn ngữ (`lanname`): `plpgsql`.
   - Thuộc tính bảo mật (`prosecdef`): `False` (`SECURITY INVOKER`).
   - Cấu hình đường dẫn tìm kiếm (`proconfig`): `['search_path=""']`.
   - Có ACL tường minh (`proacl IS NOT NULL`).
   - Thân hàm (`prosrc` chuẩn hóa dòng): khớp chính xác 100% với bản nền `20261019120000_region_preparation_m1s2.sql` (MD5 `289402119f7b57e998b505fe62e15449`, trạng thái `BASE`) hoặc bản đích `20261021150000_ai_budget_failure_codes_m2_3c.sql` (MD5 `124960a6a27475835138b75792fe37a8`, trạng thái `M23C`).
5. **Phân quyền thực thi (`has_function_privilege`):**
   - `public = False`, `anon = False`, `authenticated = False`, `service_role = True`.
6. **Tồn dư dữ liệu test (`fixture_residue`):**
   - Bằng `0` trên cả 5 bảng (`videos`, `video_work_intents`, `video_region_preparations`, `video_transcripts`, `transcript_segments`) theo danh sách UUID trong manifest + marker của fixture.
7. **Phân loại trạng thái tổng hợp (`overall`):**
   - `BASE`: Không có `problems`, `ledger_m23c = False`, `constraint_state = "BASE"`, `rpc_state = "BASE"`.
   - `M23C_APPLIED`: Không có `problems`, `ledger_m23c = True`, `constraint_state = "M23C"`, `rpc_state = "M23C"`.
   - `ACTIVE_APPLY_SESSION`: Có phiên `m23c-migration-apply` đang hoạt động.
   - `DRIFT`: Bất kỳ sai lệch nào khác (ví dụ: thiếu migration tiền điều kiện, lệch `prosecdef`/`proconfig`/kiểu trả về/quyền, hoặc có DDL M2.3c nhưng thiếu dòng ledger `20261021150000` và ngược lại).

---

## 3. Quy trình 5 bước kiểm tra & thực thi trên Dev

Mọi thao tác dòng lệnh đều thực thi từ thư mục **`backend/`** trên WSL Ubuntu 24.04.

### Bước 0: Chuẩn bị runtime công cụ

Khởi tạo công cụ client (`psql` và `psycopg2`) tách biệt:
```bash
cd backend
bash scripts/platform/ledger_pg_runtime_m2_3a.sh start
```
Gán biến môi trường phiên làm việc (không in DSN ra màn hình hay log):
```bash
export TASK_DIR="/tmp/deeplingo-m23a-pg.XXXXXX"   # Thay XXXXXX bằng mã thực tế
export PSQL="$TASK_DIR/runtime/usr/lib/postgresql/16/bin/psql"
export DRIVER_PATH="$TASK_DIR/runtime/usr/lib/python3/dist-packages"
export LD_LIBRARY_PATH="$TASK_DIR/runtime/usr/lib/x86_64-linux-gnu"
export DEEPLINGO_IT_PROJECT_REF="sqlcckgdfxyrepqawahn"
```

---

### Bước 1: Đối chiếu chỉ đọc RPC/Constraint trên Dev với bản nền (`--mode preflight`)

Chạy bộ kiểm tra đầy đủ ở chế độ chỉ đọc (`readonly=True`), yêu cầu trạng thái tổng hợp `overall == "BASE"` và `problems == []`:

```bash
python3 -I scripts/platform/verify_m2_3c_dev_package.py \
  --target dev \
  --confirm-dev \
  --mode preflight
```

*Kết quả đã chạy đối chiếu chỉ đọc trên Dev (`sqlcckgdfxyrepqawahn`, 2026-10-21):*
- Exit code: `0`
- `overall`: `"BASE"`, `problems`: `[]`
- `active_apply_sessions`: `[]`
- `prerequisites`: `{"m1s2": true, "m23a": true, "m23b": true}`, `ledger_m23c`: `false`
- `constraint_state`: `"BASE"` (khớp nguyên văn `EXPECTED_BASE_CONSTRAINT_DEF` của `20261001115831_content_retry_policy_v6b2e_corrective.sql`)
- `rpc_state`: `"BASE"`, `rpc_meta`: `{"args": "p_intent_id uuid, p_claim_token uuid, p_claim_epoch bigint, p_failure_class text, p_failure_code text, p_explicit_retry boolean", "result_type": "text", "language": "plpgsql", "security_definer": false, "proconfig": ["search_path=\"\""], "has_explicit_acl": true, "norm_prosrc_md5": "289402119f7b57e998b505fe62e15449"}`
- `grants`: `{"public": false, "anon": false, "authenticated": false, "service_role": true}`
- `fixture_residue`: `{"videos": 0, "video_work_intents": 0, "video_region_preparations": 0, "video_transcripts": 0, "transcript_segments": 0}`
- **Nếu khi chạy lại ở thời điểm thực thi mà `overall != "BASE"` hoặc `problems` khác rỗng (exit code `2`): DỪNG NGAY LẬP TỨC và báo cáo.**

---

### Bước 2: Thử migration M2.3c và chạy 19 ca của Claude trong một transaction ROLLBACK (`--mode rollback-rehearsal`)

Trình thực thi `verify_m2_3c_dev_package.py --mode rollback-rehearsal` thực hiện tuần tự:
1. Kiểm tra `inspect_state` trước khi chạy phải đạt `overall == "BASE"`.
2. Bọc các hàm tạo fixture (`_video`, `_learning_intent`, `_region_intent`) để ghi nhận ngay lập tức mọi UUID sinh ra vào file manifest `it-m23c-manifest.json` trước khi chạy từng ca.
3. Thực thi DDL của `20261021150000_ai_budget_failure_codes_m2_3c.sql` trong transaction chưa commit, kiểm tra `constraint_state == "M23C"`, `rpc_state == "M23C"` và `problems == []`.
4. Chạy toàn bộ **19 ca kiểm chứng (`ALL_CASES`)**, mỗi ca bọc trong `SAVEPOINT`, rollback savepoint sau mỗi ca và kiểm tra `query_fixture_residue == 0` theo UUID manifest + marker fixture.
5. `ROLLBACK` toàn bộ transaction bao ngoài và chạy lại `inspect_state` để xác nhận database trở về đúng trạng thái `overall == "BASE"`, `fixture_residue == 0`.

```bash
python3 -I scripts/platform/verify_m2_3c_dev_package.py \
  --target dev \
  --confirm-dev \
  --mode rollback-rehearsal \
  --manifest it-m23c-manifest.json
```

*Yêu cầu bắt buộc ở Bước 2:*
- Exit code `0`, `passed: 19`, `failed: 0`.
- `post_rollback_state.overall == "BASE"`, `post_rollback_state.problems == []`, `post_rollback_state.fixture_residue` bằng `0` trên cả 5 bảng.

---

### Bước 3: Áp migration M2.3c chính thức & Ghi Supabase Migration Ledger

*(Chỉ thực thi khi được chủ dự án phê duyệt và Bước 1 + Bước 2 đã đạt 100%)*

```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 << 'EOF'
-- Đặt và xác nhận định danh kết nối ngay trong cùng phiên psql sẽ chạy migration, trước BEGIN
SET application_name = 'm23c-migration-apply';
DO $$
BEGIN
  IF current_setting('application_name') <> 'm23c-migration-apply' THEN
    RAISE EXCEPTION 'Sai application_name: %, yêu cầu m23c-migration-apply', current_setting('application_name');
  END IF;
END $$;

BEGIN;

-- 1. Thực thi DDL migration M2.3c
\i supabase/migrations/20261021150000_ai_budget_failure_codes_m2_3c.sql

-- 2. Ghi nhận vào ledger Supabase
INSERT INTO supabase_migrations.schema_migrations (version, name)
VALUES ('20261021150000', 'ai_budget_failure_codes_m2_3c');

COMMIT;
EOF
```

---

### Bước 4: Kiểm tra sau áp dụng & Chạy lại 19 ca kiểm chứng trên hàm đã commit (`--mode post-apply`)

Chế độ `--mode post-apply` sử dụng **cùng bộ kiểm tra đầy đủ `inspect_state`** để xác nhận `overall == "M23C_APPLIED"` (có dòng ledger `20261021150000`, định nghĩa constraint khớp 100% `EXPECTED_M23C_CONSTRAINT_DEF`, thân hàm và siêu dữ liệu RPC khớp 100% `M23C`, quyền `public/anon/authenticated = False, service_role = True`, không còn phiên `m23c-migration-apply`), sau đó chạy lại đủ **19 ca kiểm chứng (`ALL_CASES`)** trên hàm đã commit (mỗi ca tự `BEGIN ... ROLLBACK`), kiểm tra `fixture_residue == 0` theo UUID manifest + marker sau từng ca và ghi báo cáo ra `it-m23c-dev-results.json`:

```bash
python3 -I scripts/platform/verify_m2_3c_dev_package.py \
  --target dev \
  --confirm-dev \
  --mode post-apply \
  --manifest it-m23c-manifest.json \
  --report it-m23c-dev-results.json
```

*Tiêu chuẩn nghiệm thu Bước 4:*
1. Exit code `0`.
2. `pre_case_state.overall == "M23C_APPLIED"` và `final_state.overall == "M23C_APPLIED"`.
3. `passed == 19`, `failed == 0`.
4. `final_state.fixture_residue` bằng `0` trên cả 5 bảng (`videos`, `video_work_intents`, `video_region_preparations`, `video_transcripts`, `transcript_segments`).

---

### Bước 5: Kiểm tra tồn dư theo Fixture, Đối soát `COMMIT` chưa rõ & Gỡ bỏ runtime công cụ

#### 5.1. Xác nhận tồn dư dữ liệu test bằng 0 (`--mode verify-cleanup`)

Không đếm toàn bảng theo `failure_code` (vì dữ liệu vận hành khác có thể thay đổi đồng thời). Chế độ `--mode verify-cleanup` đọc danh sách UUID đã ghi trong `it-m23c-manifest.json` kết hợp với các marker cố định của bộ fixture (`external_video_id = 'm23c'`, `preparation_version = 'm23c-check'`, `claim_token = '11111111-1111-4111-8111-111111111111'`) để truy vấn tồn dư trên cả 5 bảng; số dòng toàn bảng chỉ được in trong `supplementary_table_counts` để tham khảo:

```bash
python3 -I scripts/platform/verify_m2_3c_dev_package.py \
  --target dev \
  --confirm-dev \
  --mode verify-cleanup \
  --manifest it-m23c-manifest.json
```

*Yêu cầu:* Exit code `0`, `clean: true`, và `fixture_residue` bằng `0` ở cả 5 bảng.

#### 5.2. Gỡ bỏ runtime tạm
```bash
bash scripts/platform/ledger_pg_runtime_m2_3a.sh stop "$TASK_DIR"
```

#### 5.3. Đối soát khi mất kết nối / phản hồi `COMMIT` chưa rõ ở Bước 3 (`--mode reconcile`)

Nếu phiên `psql` ở Bước 3 mất kết nối ngay lúc `COMMIT` và không rõ kết quả, chạy lệnh đối soát chỉ đọc dùng **cùng bộ kiểm tra đầy đủ `inspect_state`**:

```bash
python3 -I scripts/platform/verify_m2_3c_dev_package.py \
  --target dev \
  --confirm-dev \
  --mode reconcile \
  --manifest it-m23c-manifest.json
```

Quy tắc quyết định tự động của `reconcile_uncertain_commit(state)`:
- **`HALT_ACTIVE_SESSION_PRESENT` (Exit code `2`):** Còn phiên `application_name = 'm23c-migration-apply'` trong `pg_stat_activity` $\rightarrow$ **DỪNG**, chờ phiên kết thúc rồi mới đối soát lại, tuyệt đối không chạy chồng lệnh áp migration.
- **`SAFE_TO_RETRY_APPLY` (Exit code `0`):** Phiên cũ đã kết thúc (`active_apply_sessions == []`), dòng ledger `20261021150000` **chưa có** (`ledger_m23c == False`), và toàn bộ định nghĩa RPC + constraint + quyền + tiền điều kiện vẫn khớp 100% bản nền (`overall == "BASE"`) $\rightarrow$ Transaction trước đã rollback hoàn toàn, **được phép chạy lại Bước 3**.
- **`COMMIT_CONFIRMED_PROCEED_TO_POST_APPLY` (Exit code `0`):** Phiên cũ đã kết thúc (`active_apply_sessions == []`), dòng ledger `20261021150000` **đã có** (`ledger_m23c == True`), và toàn bộ định nghĩa RPC + constraint + quyền + tiền điều kiện khớp 100% bản đích (`overall == "M23C_APPLIED"`) $\rightarrow$ Transaction trước đã commit thành công, **không chạy lại Bước 3, chuyển thẳng sang Bước 4**.
- **`HALT_INCONSISTENT_OR_DRIFTED_STATE` (Exit code `2`):** Mọi trạng thái khác (ví dụ: có DDL M2.3c nhưng thiếu dòng ledger, hoặc có dòng ledger nhưng thân hàm/constraint lệch, hoặc thiếu quyền) $\rightarrow$ **DỪNG NGAY LẬP TỨC** và báo cáo chủ dự án.

---

## 4. Bằng chứng kiểm chứng mã thực thi mới trên PostgreSQL 16.15 Local & Offline

Trước khi trình duyệt lại, `scripts/platform/verify_m2_3c_dev_package.py` đã được kiểm chứng qua 2 tầng:

1. **Unit test offline (`backend/tests/platform/test_m2_3c_dev_package.py`):**
   - Kiểm tra phân loại `inspect_state`, máy trạng thái `reconcile_uncertain_commit`, `verify_cleanup` tách biệt dữ liệu ngoài fixture, và test subprocess chạy `python -I scripts/platform/verify_m2_3c_dev_package.py` từ thư mục ngoài `backend/` để xác nhận nạp module fixture từ `__file__` không phụ thuộc `cwd`.
2. **Thực thi trực tiếp chính các lệnh CLI (`python3 -I scripts/platform/verify_m2_3c_dev_package.py --target local ...`) trên PostgreSQL 16.15 local tạm (`ledger_pg_runtime_m2_3a.sh`):**
   - **Check 1 (`preflight` trên bản nền sạch):** `overall == "BASE"`, `rc = 0`.
   - **Check 2a–2e (5 trường hợp lệch bản nền đều bị chặn với `rc = 2`):**
     - `2a`: Thiếu migration tiền điều kiện `20261021140000` $\rightarrow$ chặn (`missing_prerequisite:m23b`).
     - `2b`: Hàm bị đổi thành `SECURITY DEFINER` (`prosecdef = True`) $\rightarrow$ chặn (`unexpected_security_definer:True`).
     - `2c`: Hàm bị đổi `search_path = 'v3'` $\rightarrow$ chặn (`unexpected_proconfig:['search_path=v3']`).
     - `2d`: Role `authenticated` được cấp quyền `EXECUTE` $\rightarrow$ chặn (`unexpected_grants`).
     - `2e`: Constraint chưa có mã budget nhưng bị lệch biểu thức chuẩn (thiếu `'retry_exhausted'`) $\rightarrow$ chặn (`constraint_drift`).
   - **Check 3 (`rollback-rehearsal`):** Áp DDL + chạy 19/19 ca PASS trong savepoint + ghi UUID vào `it-m23c-manifest.json` + rollback sạch về `overall == "BASE"`, `fixture_residue == 0` (`rc = 0`).
   - **Check 4a–4d (4 kịch bản `reconcile` khi `COMMIT` chưa rõ):**
     - `4a`: Còn kết nối `m23c-migration-apply` đang mở $\rightarrow$ `HALT_ACTIVE_SESSION_PRESENT` (`rc = 2`).
     - `4b`: Kết nối đã đóng, chưa có ledger và định nghĩa vẫn ở `BASE` $\rightarrow$ `SAFE_TO_RETRY_APPLY` (`rc = 0`).
     - `4c`: Có DDL M2.3c nhưng thiếu dòng ledger `20261021150000` $\rightarrow$ `HALT_INCONSISTENT_OR_DRIFTED_STATE` (`rc = 2`).
     - `4d`: Có đủ DDL M2.3c + dòng ledger `20261021150000` $\rightarrow$ `COMMIT_CONFIRMED_PROCEED_TO_POST_APPLY` (`rc = 0`).
   - **Check 5 (`post-apply`):** Xác nhận `overall == "M23C_APPLIED"` và chạy 19/19 ca PASS, `fixture_residue == 0` (`rc = 0`).
   - **Check 6a–6b (`verify-cleanup` theo fixture):**
     - `6a`: Chèn một dòng video/intent ngoài fixture mang `failure_code = 'budget_exhausted'` $\rightarrow$ `verify-cleanup` báo `clean = True`, `fixture_residue == 0` (`rc = 0`), chỉ ghi nhận dòng đó ở `supplementary_table_counts`.
     - `6b`: Chèn một dòng có UUID nằm trong manifest/marker của fixture $\rightarrow$ `verify-cleanup` phát hiện tồn dư và chặn ngay với `rc = 2`.

---

## 5. Bảng kiểm vận hành (Operational Checklist): Bật và giám sát `record` $\rightarrow$ `enforce` (dựa trên kết quả M2.3a/b/c của Claude)

Sau khi cả 3 migration (`20261021130000_ai_cost_ledger_m2_3a`, `20261021140000_ai_cost_ledger_m2_3b`, `20261021150000_ai_budget_failure_codes_m2_3c`) đã được áp và kiểm chứng trên dev `sqlcckgdfxyrepqawahn`, việc chuyển cờ `AI_COST_LEDGER_MODE` từ `off` sang `record` (M2.3b) và `enforce` (M2.3c) tuân theo bảng kiểm dưới đây. *(Lưu ý: chỉ thực hiện khi có phê duyệt riêng của chủ dự án cho từng bước chuyển cờ).*

### 5.1. Tóm tắt nền tảng đã kiểm chứng (14 ca Ledger + 19 ca Failure Codes)

| Thành phần | Phạm vi kiểm chứng đã đạt (Local PG 16.15 & Dev PG 17.6) |
|---|---|
| **Sổ chi phí & View (`M2.3a` + `M2.3b`)** | **14/14 ca PASS (`8fd7e2f`):** `ensure_ai_budget_scope`, `reserve_ai_budget` (9 tham số, lưu `work_key`), `settle_ai_budget`, `release_ai_budget`, `expire_ai_budget`, view `v3.ai_cost_call_charges` (`security_invoker = true`, tự tính đủ `reserved_usd` khi quá hạn `expires_at`), khóa dòng chống vượt trần khi đua đồng thời, khóa scope khi `bound_violation`, từ chối `NaN`/`Infinity` và chặn `anon`/`authenticated`. |
| **Mã lỗi & RPC Content (`M2.3c`)** | **19/19 ca PASS (`4dbc45d` local, `aa40329` dev):**<br>• **9 ca RPC nhánh video (`learning_preparation`):** `budget_exhausted` (`permanent` $\rightarrow$ video & intent `failed`, không retry), `budget_unavailable` (`transient` $\rightarrow$ intent `pending` có lịch retry, video `not_started`), hết lượt ở `epoch = 3` (`video_retries_exhausted_fails_the_video` $\rightarrow$ video & intent `failed`), `configuration_error`, từ chối `permanent` kèm `explicit_retry = true` (`22023`), từ chối mã lạ `budget_bogus` (`22023`), từ chối lease hết hạn / sai token / sai epoch (`DL001`).<br>• **1 ca ràng buộc bảng (`v3.video_work_intents`):** chấp nhận `budget_exhausted`, từ chối `budget_bogus` (`23514`).<br>• **6 ca nhánh vùng (`region_preparation`):** `budget_exhausted` (intent `failed`; vùng `failed`, `failure_code = 'preparation_failed'`, `retryable = false`), `budget_unavailable` ở `epoch = 1` (intent `pending` có retry; vùng `pending`, `failure_code = NULL`, `retryable = false`), hết lượt ở `epoch = 3` (intent `failed`; vùng `failed`, `failure_code = 'preparation_failed'`, `retryable = true`), lease hết hạn (`DL001`, vùng giữ `processing`), sai token (`DL001`, vùng giữ `processing`), `permanent` kèm `explicit_retry = true` (`22023`).<br>• **3 ca phân quyền:** kiểm tra catalog (`grants_keep_the_rpc_service_role_only`) và thực thi trực tiếp dưới role `anon` / `authenticated` bị từ chối với `42501`. |

### 5.2. Bảng kiểm trước khi bật (`Pre-enablement Checklist` — Không gọi AI)

- [ ] **1. Xác nhận trạng thái schema & RPC trên DB đích:**
  Chạy lệnh đối soát chỉ đọc và xác nhận trả về `"decision": "COMMIT_CONFIRMED_PROCEED_TO_POST_APPLY"`, `"overall": "M23C_APPLIED"`, `"problems": []`:
  ```bash
  python3 -I scripts/platform/verify_m2_3c_dev_package.py \
    --target dev --confirm-dev --mode reconcile
  ```
- [ ] **2. Kiểm tra tính hợp lệ của bảng giá `AI_COST_PRICES` (offline):**
  - Chuỗi JSON `AI_COST_PRICES` phải chứa đúng 2 khóa cấp cao nhất `"price_version"` và `"models"`.
  - Mọi model dùng trong chuẩn bị video/vùng (`AI_MODEL_NAME` và `AI_EXTRACTION_MODEL` nếu đặt riêng) phải có mặt trong `"models"` với đủ 4 trường: `input_usd_per_million`, `output_usd_per_million`, `max_input_tokens`, `max_output_tokens`.
  - Kiểm tra bằng Python không kết nối mạng:
    ```bash
    python3 -c '
    import os
    from app.platform.llm.pricing import parse_price_table
    table = parse_price_table(os.environ["AI_COST_PRICES"])
    for name, bound in table.items():
        print(name, "version=", bound.price.price_version, "max_res_usd=", round(bound.reservation_usd, 6))
    '
    ```
  - *Lưu ý về mức giữ chỗ (`reservation_usd`):* Theo thiết kế M2.3c (`cost_recording.py`), mỗi HTTP attempt giữ chỗ theo `max_input_tokens` của bảng giá cộng với `max_tokens` của request (với `max_input_tokens = 32000`, phần đầu vào giữ ~`0,015 USD`/lời gọi). Đảm bảo mức giữ chỗ của một lời gọi đơn lẻ nhỏ hơn trần `AI_BUDGET_REGION_CAP_USD` (`0.10`) và `AI_BUDGET_VIDEO_CAP_USD` (`0.10`).
- [ ] **3. Kiểm tra cấu hình trần ngân sách (`AI_BUDGET_REGION_CAP_USD`, `AI_BUDGET_VIDEO_CAP_USD`):**
  - Mặc định `0.10` USD/vùng và `0.10` USD/video.
  - *Lưu ý bất biến:* `v3.ensure_ai_budget_scope` giữ nguyên `cap_usd` của lần tạo scope đầu tiên; việc thay đổi biến môi trường sau đó chỉ áp dụng cho các vùng/video mới tạo scope lần đầu.
- [ ] **4. Đồng bộ cấu hình giữa các tiến trình:**
  - Các biến `AI_COST_LEDGER_MODE`, `AI_COST_PRICES`, `AI_BUDGET_REGION_CAP_USD`, `AI_BUDGET_VIDEO_CAP_USD` phải được nạp trên **công nhân Celery Content (`prepare_video_region`, `prepare_video_learning_content`)** cũng như tiến trình API.

### 5.3. Bảng kiểm Giai đoạn 1: Bật `AI_COST_LEDGER_MODE=record` (Đo đạc không chặn — M2.3b)

- [ ] **1. Đặt `AI_COST_LEDGER_MODE=record`** (kèm `AI_COST_PRICES`) và khởi động lại worker/API.
- [ ] **2. Kiểm tra log sau 1 tác vụ chuẩn bị vùng/video thử nghiệm:**
  - Có dòng log `ai_cost_recorded call=<uuid> kind=<region_preparation|video_preparation> work_key=<uuid> model=<model> outcome=200 reserve=reserved settle=settled actual_usd=... charged_usd=... bound_violation=False`.
  - Không xuất hiện cảnh báo `ai_cost_unrecorded` (`unpriced_model`, `streaming`, `ledger_unavailable`, `invalid_scope`), `ai_cost_ledger_unavailable`, hoặc `ai_cost_ledger_busy`.
- [ ] **3. Đối chiếu trên DB qua view `v3.ai_cost_call_charges`:**
  - Ở chế độ `record`, các dòng trong `v3.ai_cost_call_charges` có `scope_id IS NULL`, `work_key = <region_id hoặc video_id>`, `charge_basis = 'settled'`, `actual_usd IS NOT NULL`, `charged_usd = actual_usd`, `bound_violation = false`.

### 5.4. Bảng kiểm Giai đoạn 2: Bật `AI_COST_LEDGER_MODE=enforce` (Thực thi trần ngân sách — M2.3c)

- [ ] **1. Đặt `AI_COST_LEDGER_MODE=enforce`** (sau khi Giai đoạn 1 xác nhận không có `bound_violation` hay thiếu giá model).
- [ ] **2. Kiểm tra các bất biến hành vi khi vận hành:**
  - **Trường hợp dưới trần (`<= 0.10 USD`):**
    - Tạo dòng trong `v3.ai_budget_scopes` (`kind IN ('region_preparation', 'video_preparation')`, `cap_usd = 0.10`, `locked_at IS NULL`).
    - Mỗi HTTP attempt gắn `scope_id` tương ứng và chuyển `reserved` $\rightarrow$ `settled`.
  - **Trường hợp vượt trần (`DL101` / `AIBudgetExhausted`) hoặc scope bị khóa (`DL103` / `AIBudgetScopeLocked`):**
    - Request vượt trần bị từ chối **trước khi gửi tới nhà cung cấp AI**; các bước AI còn lại trong cùng task dừng ngay tại chỗ (`scope.stopped`), không tạo thêm RPC hay HTTP request.
    - Các nghĩa từ điển/occurrence đã lưu trước thời điểm dừng vẫn được giữ lại (`a7dbe6f`):
      - Nếu đã có ít nhất 1 occurrence dùng được $\rightarrow$ vùng hoàn tất với `status = 'ready'`, `failure_code = 'partial_preparation'` (hoặc video `learning_status = 'ready'`).
      - Nếu chưa có occurrence nào $\rightarrow$ worker phân loại lỗi là `permanent` / `budget_exhausted` (`explicit_retry = false`): intent chuyển sang `failed` (`next_retry_at IS NULL`); vùng chuyển sang `status = 'failed'`, `failure_code = 'preparation_failed'`, `retryable = false` hoặc video `learning_status = 'failed'`.
  - **Trường hợp sổ chi phí tạm thời không xác nhận được giữ chỗ (`AIBudgetUnavailable`):**
    - Fail closed (không gửi request AI); worker phân loại lỗi là `transient` / `budget_unavailable` (`explicit_retry = true`):
      - Khi `claim_epoch < 3`: intent về `pending` (có `next_retry_at`); vùng về `pending` (`failure_code = NULL`, `retryable = false`); video về `not_started`.
      - Khi `claim_epoch = 3` (hết lượt retry): intent và vùng/video chuyển sang `failed` (trên vùng có `retryable = true` để cho phép thử lại thủ công).
  - **Trường hợp lỗi cấu hình (`AIBudgetMisconfigured` — model không có trong `AI_COST_PRICES`, request bật `stream=true`, thiếu ledger/cap hoặc scope sai định dạng):**
    - Fail closed (không gửi request AI); worker phân loại lỗi là `permanent` / `configuration_error`.

### 5.5. Truy vấn giám sát định kỳ & Quy trình Rollback khẩn cấp

#### Truy vấn kiểm tra sức khỏe sổ chi phí (Chỉ đọc)
```sql
-- 1. Kiểm tra các giữ chỗ đã quá hạn nhưng chưa được thu hồi trạng thái trong bảng (cần chạy v3.expire_ai_budget)
SELECT count(*) AS overdue_unreaped_calls
FROM v3.ai_cost_call_charges
WHERE charge_basis = 'overdue_reserved';

-- 2. Kiểm tra các scope bị khóa, lời gọi vượt mức giữ chỗ (bound_violation), khoản đang mở (open) và khoản chưa rõ chi phí thật
SELECT
  (SELECT count(*) FROM v3.ai_budget_scopes WHERE locked_at IS NOT NULL) AS locked_scopes,
  count(*) FILTER (WHERE bound_violation IS TRUE) AS bound_violation_calls,
  count(*) FILTER (WHERE charge_basis = 'open') AS open_calls,
  count(*) FILTER (
    WHERE charge_basis IN ('overdue_reserved', 'expired')
       OR (charge_basis = 'settled' AND actual_usd IS NULL)
  ) AS unknown_cost_charged_calls
FROM v3.ai_cost_call_charges;

-- 3. Thống kê chi phí theo ngày UTC, kind và model (qua view v3.ai_cost_call_charges)
-- Tách rõ:
--   • open_calls / open_reserved_exposure_usd: đang bay hoặc chưa quá hạn (charged_usd = 0, chưa biết chi phí)
--   • unknown_cost_charged_calls / conservative_unknown_charged_usd: quá hạn (overdue_reserved / expired) hoặc settled nhưng actual_usd IS NULL (tính bảo thủ theo reserved_usd)
--   • known_cost_settled_calls / known_actual_usd: chỉ các lời gọi settled có actual_usd IS NOT NULL
--   • total_charged_usd: tổng thực tính vào ngân sách (= known_actual_usd + conservative_unknown_charged_usd)
SELECT
  (requested_at AT TIME ZONE 'UTC')::date AS day_utc,
  kind,
  model,
  count(*) AS total_calls,
  count(*) FILTER (WHERE charge_basis = 'open') AS open_calls,
  count(*) FILTER (
    WHERE charge_basis IN ('overdue_reserved', 'expired')
       OR (charge_basis = 'settled' AND actual_usd IS NULL)
  ) AS unknown_cost_charged_calls,
  count(*) FILTER (
    WHERE charge_basis = 'settled' AND actual_usd IS NOT NULL
  ) AS known_cost_settled_calls,
  round(
    coalesce(sum(reserved_usd) FILTER (WHERE charge_basis = 'open'), 0),
    6
  ) AS open_reserved_exposure_usd,
  round(
    coalesce(
      sum(actual_usd) FILTER (WHERE charge_basis = 'settled' AND actual_usd IS NOT NULL),
      0
    ),
    6
  ) AS known_actual_usd,
  round(
    coalesce(
      sum(charged_usd) FILTER (
        WHERE charge_basis IN ('overdue_reserved', 'expired')
           OR (charge_basis = 'settled' AND actual_usd IS NULL)
      ),
      0
    ),
    6
  ) AS conservative_unknown_charged_usd,
  round(coalesce(sum(charged_usd), 0), 6) AS total_charged_usd
FROM v3.ai_cost_call_charges
GROUP BY (requested_at AT TIME ZONE 'UTC')::date, kind, model
ORDER BY day_utc DESC, kind, model;

-- 4. Thống kê các intent Content dừng do ngân sách hoặc cấu hình ngân sách
SELECT stage, state, failure_class, failure_code, count(*) AS intent_count
FROM v3.video_work_intents
WHERE failure_code IN ('budget_exhausted', 'budget_unavailable', 'configuration_error')
GROUP BY stage, state, failure_class, failure_code
ORDER BY stage, state, failure_code;
```

#### Thu hồi trạng thái các giữ chỗ quá hạn (Chạy dưới quyền `service_role`)
Mặc dù view `v3.ai_cost_call_charges` và `v3.reserve_ai_budget` đã tự động tính đủ `reserved_usd` cho các dòng quá hạn `expires_at`, vận hành có thể chuyển trạng thái tường minh các dòng đó sang `expired` theo lô:
```sql
BEGIN;
SET LOCAL ROLE service_role;
SELECT v3.expire_ai_budget(100);
COMMIT;
```

#### Rollback khẩn cấp về `record` hoặc `off`
- Nếu cần tắt chặn ngân sách ngay lập tức, đổi `AI_COST_LEDGER_MODE=record` (chỉ ghi, không chặn) hoặc `AI_COST_LEDGER_MODE=off` (tắt hoàn toàn `RecordingHttpxClient`) và khởi động lại worker/API.
- **Không cần và không được rollback các migration `20261021130000`, `20261021140000`, `20261021150000` trên DB**, vì constraint 14 mã và hàm RPC `v3.record_content_work_failure` mới tương thích ngược 100% khi `AI_COST_LEDGER_MODE=off`.
