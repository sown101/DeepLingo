# Gói duyệt vận hành: Áp migration và kiểm chứng PostgreSQL Sổ cái Chi phí AI (M2.3a → M2.3b) trên Dev

> **Trạng thái:** Bản chuẩn bị trình duyệt (cập nhật cho chuỗi M2.3a → M2.3b) — **CHƯA ĐƯỢC CHẠY TRÊN DEV** (chưa chạy theo gói cũ). Cần chủ dự án phê duyệt toàn bộ gói trước khi thực thi.  
> **Tài liệu tham chiếu:** [M2_3_COST_CAPS_DESIGN.md](../product/M2_3_COST_CAPS_DESIGN.md), [ai-cost-ledger-pg-verification.md](ai-cost-ledger-pg-verification.md).  
> **Thư mục làm việc thống nhất:** `backend/`

---

## 1. Thông tin định danh & Phạm vi

- **Môi trường đích:** Supabase Hosted Development (`ENVIRONMENT=development`).
- **Project Reference bắt buộc:** `sqlcckgdfxyrepqawahn` (biến môi trường `DEEPLINGO_IT_PROJECT_REF`).
- **Target DSN:** `DEEPLINGO_LEDGER_PG_DSN` kết nối trực tiếp hoặc Session Pooler (`port 5432`) dưới quyền `postgres`. *(Cấm cổng `6543` Transaction Pooler vì không duy trì được session role).*
- **Định danh phiên áp migration:** `application_name = 'm23a-migration-apply'` (gán qua `PGAPPNAME`).
- **Hai file migration áp dụng theo thứ tự:**
  1. `supabase/migrations/20261021130000_ai_cost_ledger_m2_3a.sql` (ledger `20261021130000`, `ai_cost_ledger_m2_3a`)
  2. `supabase/migrations/20261021140000_ai_cost_ledger_m2_3b.sql` (ledger `20261021140000`, `ai_cost_ledger_m2_3b` — thêm cột/chỉ mục `work_key`, thay chữ ký `v3.reserve_ai_budget` lên 9 tham số kèm xóa chữ ký 8 tham số cũ, tạo view báo cáo `v3.ai_cost_call_charges`)
- **Harness (14 ca):** `scripts/platform/verify_ledger_pg_m2_3a.py`.
- **Runtime công cụ bổ trợ:** `scripts/platform/ledger_pg_runtime_m2_3a.sh`.
- **Bằng chứng cục bộ đã có:** PostgreSQL 16.15 độc lập trên WSL đã chạy 14/14 ca `PASS` (`20261021T105910Z-24d590` và chạy lại trên `766cbc4` tại `20261021T110953Z-910820`), `cleanup clean=True`, `residue=0`.

---

## 2. Thứ tự chuẩn bị công cụ và quy trình 5 bước

Mọi lệnh đều chạy từ thư mục **`backend/`** trên môi trường WSL Ubuntu 24.04.

### Bước 0: Chuẩn bị công cụ runtime (Chạy trước mọi thao tác DB)

Trích xuất PostgreSQL 16 client (`psql`) và thư viện `psycopg2` vào thư mục tạm độc lập (không cần root, không `apt install`):

```bash
cd backend
bash scripts/platform/ledger_pg_runtime_m2_3a.sh start
```
*Lệnh in ra `TASK_DIRECTORY=/tmp/deeplingo-m23a-pg.XXXXXX`.*  
Gán biến môi trường cho phiên làm việc:
```bash
export TASK_DIR="/tmp/deeplingo-m23a-pg.XXXXXX"   # Thay XXXXXX bằng mã thực tế
export PSQL="$TASK_DIR/runtime/usr/lib/postgresql/16/bin/psql"
export DRIVER_PATH="$TASK_DIR/runtime/usr/lib/python3/dist-packages"
export LD_LIBRARY_PATH="$TASK_DIR/runtime/usr/lib/x86_64-linux-gnu"
export DEEPLINGO_IT_PROJECT_REF="sqlcckgdfxyrepqawahn"
export PGAPPNAME="m23a-migration-apply"
```

---

### Bước 1: Kiểm tra trước khi chạy & Ghi nhận Baseline (Pre-run checks)

#### 1.1. Kiểm tra biến môi trường và project guard
```bash
python3 -c "
import os, re, sys
dsn = os.environ.get('DEEPLINGO_LEDGER_PG_DSN', '')
ref = os.environ.get('DEEPLINGO_IT_PROJECT_REF', '')
assert ref == 'sqlcckgdfxyrepqawahn', f'Sai project ref: {ref}'
assert ref in dsn, 'DSN không chứa project ref sqlcckgdfxyrepqawahn'
assert ':6543' not in dsn and 'port=6543' not in dsn, 'Cấm dùng transaction pooler (port 6543)'
print('GUARD_CHECK_PASSED')
"
```

#### 1.2. Kiểm tra định danh kết nối (`application_name`), quyền role và schema nền tảng
```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 -Atc "
SET application_name = 'm23a-migration-apply';
SELECT current_setting('application_name') AS app_name;
SELECT rolname, rolbypassrls FROM pg_roles WHERE rolname IN ('anon', 'authenticated', 'service_role') ORDER BY rolname;
SELECT schema_name FROM information_schema.schemata WHERE schema_name IN ('v3', 'extensions');
"
```
*Yêu cầu:*
- `app_name` sau lệnh `SET` phải đúng bằng `'m23a-migration-apply'` (Supavisor Session Pooler khởi tạo kết nối upstream với `application_name = 'Supavisor'` và bỏ qua `PGAPPNAME`; do đó ở Bước 3 bắt buộc phải chạy `SET application_name = 'm23a-migration-apply';` rồi kiểm tra lại ngay trong **cùng phiên `psql`** sẽ chạy migration, trước `BEGIN`).
- Đủ 3 role (`service_role` có `rolbypassrls = t`), đủ 2 schema.

#### 1.3. Ghi nhận Baseline đối tượng và lịch sử migration (Bộ 11 mục kiểm tra an toàn)
Truy vấn trạng thái hiện tại trên DB dev (2 bảng + cột `work_key` + view `ai_cost_call_charges` + 5 hàm RPC theo chữ ký M2.3b + 2 bản ghi lịch sử migration):
```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 -Atc "
SELECT
  (to_regclass('v3.ai_budget_scopes') IS NOT NULL) AS scopes_exists,
  (to_regclass('v3.ai_cost_calls') IS NOT NULL) AS calls_exists,
  EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'v3' AND table_name = 'ai_cost_calls' AND column_name = 'work_key'
  ) AS work_key_exists,
  (to_regclass('v3.ai_cost_call_charges') IS NOT NULL) AS charges_view_exists,
  (to_regprocedure('v3.ensure_ai_budget_scope(text, uuid, numeric)') IS NOT NULL) AS f1_exists,
  (to_regprocedure('v3.reserve_ai_budget(uuid, uuid, text, text, text, text, numeric, integer, uuid)') IS NOT NULL) AS f2_exists,
  (to_regprocedure('v3.settle_ai_budget(uuid, numeric, integer, bigint, bigint, bigint)') IS NOT NULL) AS f3_exists,
  (to_regprocedure('v3.release_ai_budget(uuid)') IS NOT NULL) AS f4_exists,
  (to_regprocedure('v3.expire_ai_budget(integer)') IS NOT NULL) AS f5_exists,
  EXISTS (SELECT 1 FROM supabase_migrations.schema_migrations WHERE version = '20261021130000') AS ledger_m23a_exists,
  EXISTS (SELECT 1 FROM supabase_migrations.schema_migrations WHERE version = '20261021140000') AS ledger_m23b_exists;
"
```

- **Trường hợp A (Baseline sạch - Chuẩn, do chưa chạy gói cũ trên dev):** Kết quả là `f|f|f|f|f|f|f|f|f|f|f` (11 trường `f`: chưa có bảng, cột, view, hàm, chưa có bản ghi ledger nào). $\rightarrow$ Chuyển sang Bước 1.4.
- **Trường hợp B (Bất thường / Lệch pha, kể cả chỉ mới có M2.3a):** Một số trường là `t` và một số là `f`, hoặc bảng đã có dòng dữ liệu $> 0$. $\rightarrow$ **DỪNG NGAY ĐỂ ĐỐI SOÁT**, không chạy tiếp.
- **Trường hợp C (Đã áp dụng đồng bộ cả M2.3a và M2.3b từ trước):** Kết quả là `t|t|t|t|t|t|t|t|t|t|t` (11 trường `t`), chữ ký 8 tham số cũ không tồn tại và 2 bảng đều có 0 dòng. $\rightarrow$ Bỏ qua Bước 2 và phần thực thi DDL/INSERT của Bước 3, nhưng **BẮT BUỘC CHẠY BỘ KIỂM TRA SAU ÁP DỤNG CỦA BƯỚC 3** (RLS, `security_invoker`, chữ ký hàm, count=0, phân quyền). Chỉ khi bộ kiểm tra sau áp dụng đạt đầy đủ mới chuyển sang Bước 4 (chạy 14 ca).

#### 1.4. Kiểm tra chỉ đọc cấu trúc bảng `supabase_migrations.schema_migrations`
Trước khi ghi lịch sử migration, xác nhận cấu trúc bảng hỗ trợ câu lệnh `INSERT INTO supabase_migrations.schema_migrations (version, name)` đã chuẩn bị:
```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 -Atc "
SELECT column_name, data_type, is_nullable, column_default
FROM information_schema.columns
WHERE table_schema = 'supabase_migrations' AND table_name = 'schema_migrations'
ORDER BY ordinal_position;
"
```
*Điều kiện kiểm tra:*
1. Bảng `supabase_migrations.schema_migrations` tồn tại.
2. Có cột `version` (kiểu chuỗi, khóa chính/duy nhất).
3. Có cột `name` (kiểu chuỗi).
4. Mọi cột khác trong bảng (nếu có) phải là có giá trị mặc định (`column_default IS NOT NULL`) hoặc cho phép null (`is_nullable = 'YES'`).

> [!CRITICAL]
> Nếu cấu trúc bảng khác dự kiến (thiếu cột `name`, có cột bắt buộc `NOT NULL` khác mà không có default, v.v.):  
> **DỪNG NGAY LẬP TỨC. TUYỆT ĐỐI KHÔNG TỰ SỬA BẢNG LỊCH SỬ MIGRATION.** Báo cáo cấu trúc thực tế cho Codex và chủ dự án để thống nhất câu lệnh ghi nhận.

---

### Bước 2: Kiểm tra chuỗi migration M2.3a → M2.3b trong rollback (Rollback test)

Chạy tuần tự hai file migration và kiểm thử tính toàn vẹn bên trong một transaction duy nhất rồi `ROLLBACK`:

```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 << 'EOF'
BEGIN;

-- 1. Chạy tuần tự DDL migration M2.3a -> M2.3b trong transaction tạm
\i supabase/migrations/20261021130000_ai_cost_ledger_m2_3a.sql
\i supabase/migrations/20261021140000_ai_cost_ledger_m2_3b.sql

-- 2. Kiểm tra đối tượng, cột work_key, view, 5 hàm RPC (9 tham số) và xác nhận hàm 8 tham số cũ đã được xóa
SELECT
  to_regclass('v3.ai_budget_scopes') IS NOT NULL AS scopes_ok,
  to_regclass('v3.ai_cost_calls') IS NOT NULL AS calls_ok,
  EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'v3' AND table_name = 'ai_cost_calls' AND column_name = 'work_key'
  ) AS work_key_ok,
  to_regclass('v3.ai_cost_call_charges') IS NOT NULL AS charges_view_ok,
  to_regprocedure('v3.ensure_ai_budget_scope(text, uuid, numeric)') IS NOT NULL AS f1_ok,
  to_regprocedure('v3.reserve_ai_budget(uuid, uuid, text, text, text, text, numeric, integer, uuid)') IS NOT NULL AS f2_9arg_ok,
  to_regprocedure('v3.reserve_ai_budget(uuid, uuid, text, text, text, text, numeric, integer)') IS NULL AS f2_8arg_dropped,
  to_regprocedure('v3.settle_ai_budget(uuid, numeric, integer, bigint, bigint, bigint)') IS NOT NULL AS f3_ok,
  to_regprocedure('v3.release_ai_budget(uuid)') IS NOT NULL AS f4_ok,
  to_regprocedure('v3.expire_ai_budget(integer)') IS NOT NULL AS f5_ok;

-- 3. Hủy bỏ toàn bộ transaction
ROLLBACK;
EOF
```
*Yêu cầu trong transaction:* Tất cả 10 cột kiểm tra ở mục 2 đều trả về `t`.

#### Xác nhận sau rollback khôi phục đúng Baseline:
Chạy lại truy vấn Baseline 11 mục từ mục 1.3:
```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 -Atc "
SELECT
  (to_regclass('v3.ai_budget_scopes') IS NOT NULL),
  (to_regclass('v3.ai_cost_calls') IS NOT NULL),
  EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'v3' AND table_name = 'ai_cost_calls' AND column_name = 'work_key'
  ),
  (to_regclass('v3.ai_cost_call_charges') IS NOT NULL),
  (to_regprocedure('v3.ensure_ai_budget_scope(text, uuid, numeric)') IS NOT NULL),
  (to_regprocedure('v3.reserve_ai_budget(uuid, uuid, text, text, text, text, numeric, integer, uuid)') IS NOT NULL),
  (to_regprocedure('v3.settle_ai_budget(uuid, numeric, integer, bigint, bigint, bigint)') IS NOT NULL),
  (to_regprocedure('v3.release_ai_budget(uuid)') IS NOT NULL),
  (to_regprocedure('v3.expire_ai_budget(integer)') IS NOT NULL),
  EXISTS (SELECT 1 FROM supabase_migrations.schema_migrations WHERE version = '20261021130000'),
  EXISTS (SELECT 1 FROM supabase_migrations.schema_migrations WHERE version = '20261021140000');
"
```
*Điều kiện tiếp tục:* Kết quả trả về phải khớp **chính xác 100% với Baseline ghi nhận ở mục 1.3** (`f|f|f|f|f|f|f|f|f|f|f`).

---

### Bước 3: Áp hai migration chính thức và ghi Supabase Migration Ledger

Áp dụng tuần tự hai file migration (`M2.3a` rồi `M2.3b`) và ghi nhận cả hai bản ghi lịch sử vào bảng `supabase_migrations.schema_migrations` trong cùng một transaction nguyên tử (với `PGAPPNAME="m23a-migration-apply"`):

> [!WARNING]
> Tuyệt đối KHÔNG dùng `supabase db push` vì repository có các migration lịch sử (001–029) chưa được đồng bộ vào ledger, lệnh push hàng loạt sẽ cố chạy lại migration cũ và gây lỗi.

```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 << 'EOF'
-- 0. Đặt và xác nhận định danh kết nối ngay trong cùng phiên psql sẽ chạy migration, trước BEGIN
SET application_name = 'm23a-migration-apply';
DO $$
BEGIN
  IF current_setting('application_name') <> 'm23a-migration-apply' THEN
    RAISE EXCEPTION 'Sai application_name: %, yêu cầu m23a-migration-apply', current_setting('application_name');
  END IF;
END $$;

BEGIN;

-- 1. Thực thi tuần tự DDL M2.3a -> M2.3b
\i supabase/migrations/20261021130000_ai_cost_ledger_m2_3a.sql
\i supabase/migrations/20261021140000_ai_cost_ledger_m2_3b.sql

-- 2. Ghi nhận cả 2 migration vào ledger của Supabase
INSERT INTO supabase_migrations.schema_migrations (version, name)
VALUES
  ('20261021130000', 'ai_cost_ledger_m2_3a'),
  ('20261021140000', 'ai_cost_ledger_m2_3b');

COMMIT;
EOF
```

#### Bộ kiểm tra sau áp dụng bắt buộc (Post-apply verification):
Chạy đầy đủ 5 truy vấn xác nhận sau áp dụng trước khi chạy harness:
```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 -Atc "
-- 1. Xác nhận 2 bản ghi lịch sử migration
SELECT version, name FROM supabase_migrations.schema_migrations
WHERE version IN ('20261021130000', '20261021140000') ORDER BY version;

-- 2. Xác nhận RLS đã bật trên 2 bảng và view bật security_invoker
SELECT relname, relrowsecurity, reloptions
FROM pg_class
WHERE relname IN ('ai_budget_scopes', 'ai_cost_calls', 'ai_cost_call_charges')
  AND relnamespace = 'v3'::regnamespace
ORDER BY relname;

-- 3. Xác nhận chữ ký 9 tham số tồn tại và chữ ký 8 tham số cũ đã được xóa
SELECT
  to_regprocedure('v3.reserve_ai_budget(uuid, uuid, text, text, text, text, numeric, integer, uuid)') IS NOT NULL AS reserve_9arg_ok,
  to_regprocedure('v3.reserve_ai_budget(uuid, uuid, text, text, text, text, numeric, integer)') IS NULL AS reserve_8arg_dropped;

-- 4. Xác nhận số dòng khởi tạo là 0 trên cả 2 bảng và view
SELECT (SELECT count(*) FROM v3.ai_budget_scopes) AS scopes_count,
       (SELECT count(*) FROM v3.ai_cost_calls) AS calls_count,
       (SELECT count(*) FROM v3.ai_cost_call_charges) AS charges_view_count;

-- 5. Xác nhận phân quyền: anon/authenticated bị thu hồi, service_role được cấp quyền trên bảng, view và hàm 9 tham số
SELECT has_table_privilege('anon', 'v3.ai_cost_calls', 'select') AS anon_table_access,
       has_table_privilege('service_role', 'v3.ai_cost_calls', 'select') AS service_table_access,
       has_table_privilege('anon', 'v3.ai_cost_call_charges', 'select') AS anon_view_access,
       has_table_privilege('authenticated', 'v3.ai_cost_call_charges', 'select') AS auth_view_access,
       has_table_privilege('service_role', 'v3.ai_cost_call_charges', 'select') AS service_view_access,
       has_function_privilege('anon', 'v3.reserve_ai_budget(uuid, uuid, text, text, text, text, numeric, integer, uuid)', 'execute') AS anon_func_access,
       has_function_privilege('service_role', 'v3.reserve_ai_budget(uuid, uuid, text, text, text, text, numeric, integer, uuid)', 'execute') AS service_func_access;
"
```
*Yêu cầu kết quả:*
- Lịch sử migration có đủ 2 dòng: `20261021130000|ai_cost_ledger_m2_3a` và `20261021140000|ai_cost_ledger_m2_3b`.
- `relrowsecurity = t` trên cả 2 bảng (`ai_budget_scopes`, `ai_cost_calls`); `ai_cost_call_charges` có `reloptions = {security_invoker=true}`.
- Chữ ký hàm: `reserve_9arg_ok = t`, `reserve_8arg_dropped = t` (`t|t`).
- Số dòng: `scopes_count = 0`, `calls_count = 0`, `charges_view_count = 0` (`0|0|0`).
- Quyền: `f|t|f|f|t|f|t` (`anon`/`authenticated` không có quyền bảng, view, hàm; `service_role` có đủ quyền).

---

### Bước 4: Chạy 14 ca kiểm chứng trên Dev

Kích hoạt harness kiểm chứng bằng Python cô lập (`-I`) và cờ xác nhận chủ dự án phê duyệt:

```bash
python3 -I scripts/platform/verify_ledger_pg_m2_3a.py \
  --target dev \
  --confirm-dev \
  --driver-path "$DRIVER_PATH"
```

#### Danh sách 14 ca kiểm chứng và hành vi của Harness:
1. **Preflight:** Kiểm tra kết nối 3 role (`service_role`, `anon`, `authenticated`), xác nhận đủ 5 hàm RPC (với `reserve_ai_budget` 9 tham số) và 2 bảng đang có đúng 0 dòng. Nếu vi phạm, harness dừng ngay từ preflight và trả exit code `2`.
2. **Thực thi 14 ca test:**
   - **1 ca `no-write`:** `grants` (xác nhận `42501` với `anon`/`authenticated` trên cả 5 hàm, 2 bảng và view `v3.ai_cost_call_charges`; kiểm tra catalog quyền và RLS).
   - **7 ca `rollback`:** `overdue_paths`, `replay_after_expiry`, `late_overrun_locks`, `definite_error`, `expiry_between`, `non_finite`, và ca mới của M2.3b **`work_key_and_read_rule`** (lưu `work_key` không kèm scope, replay khác `work_key` bị chặn `DL102`, giữ chỗ quá hạn chưa settle được đọc qua view `v3.ai_cost_call_charges` với `charge_basis = 'overdue_reserved'` và tính đủ `charged_usd = reserved_usd` mà không tự chuyển trạng thái dòng gốc).
   - **6 ca `commit`:** `scope_serializes`, `same_id_scoped`, `same_id_unscoped`, `ensure_twins`, `settle_vs_reserve`, `sweep_vs_settle`.
   - Nếu một ca gặp lỗi (`FAIL`), harness ghi nhận lỗi và **tiếp tục chạy các ca còn lại** để thu thập đầy đủ chẩn đoán trước khi vào bước dọn dẹp.
3. **Dọn dẹp tự động:** Khối `finally:` của harness luôn chạy để dọn dẹp các dòng dữ liệu test đã cam kết theo manifest ghi trước `it-m23a-<run_id>.json`.
4. **Mã thoát (Exit code):** Trả về `0` khi và chỉ khi **14/14 ca đạt (`PASS`)** VÀ tồn dư `residue` đều bằng `0`. Trả về `1` nếu có ca thất bại hoặc tồn dư khác `0`.

---

### Bước 5: Kiểm tra tồn dư, phục hồi sự cố & gỡ bỏ runtime công cụ

#### 5.1. Xác nhận dọn dẹp dữ liệu
Báo cáo harness in ra dòng cuối: `14/14 passed; cleanup clean=True residue={'calls': 0, 'scopes': 0, 'ledger_calls_total': 0, 'ledger_scopes_total': 0}`.  
Kiểm tra trực tiếp lại trên database (cả 2 bảng và view):
```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 -Atc "
SELECT (SELECT count(*) FROM v3.ai_cost_calls) AS calls_left,
       (SELECT count(*) FROM v3.ai_budget_scopes) AS scopes_left,
       (SELECT count(*) FROM v3.ai_cost_call_charges) AS charges_view_left;
"
```
*Yêu cầu:* `0|0|0`.

#### 5.2. Lệnh phục hồi sự cố (Nếu harness bị kill/ngắt kết nối giữa chừng)
Nếu tiến trình Python bị ngắt trước khối `finally:`, chạy lệnh dọn dẹp cưỡng bức qua manifest:
```bash
python3 -I scripts/platform/verify_ledger_pg_m2_3a.py \
  --target dev \
  --confirm-dev \
  --driver-path "$DRIVER_PATH" \
  --cleanup it-m23a-<run_id>.json
```

#### 5.3. Gỡ bỏ runtime công cụ tạm (Chỉ thực hiện sau khi dọn dữ liệu xong)
Sau khi xác nhận dữ liệu test đã sạch hoàn toàn (`residue = 0`):
```bash
bash scripts/platform/ledger_pg_runtime_m2_3a.sh stop "$TASK_DIR"
```

---

## 3. Quy tắc xử lý khi mất kết nối lúc commit migration

Nếu kết nối bị rớt hoặc timeout đúng lúc gửi lệnh `COMMIT` ở Bước 3:
> [!CAUTION]
> **CẤM CHẠY LẠI LỆNH NGAY LẬP TỨC.** Mất phản hồi lúc commit có thể do mạng đứt sau khi DB đã commit thành công hoặc DB đang xử lý giao dịch.

### 3.1. Xác nhận giao dịch cũ đã kết thúc chưa qua `application_name`
Kiểm tra xem phiên áp migration cũ (`m23a-migration-apply`) có còn đang chạy hoặc treo trên server hay không:
```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 -Atc "
SELECT pid, state, query, age(clock_timestamp(), query_start) AS age
FROM pg_stat_activity
WHERE application_name = 'm23a-migration-apply'
  AND pid <> pg_backend_pid();
"
```
- **Nếu có dòng trả về (phiên cũ vẫn đang active/idle in transaction):**  
  $\rightarrow$ **DỪNG NGAY**, KHÔNG chạy bất kỳ lệnh nào. Chờ phiên kết thúc hoặc timeout. Nếu phiên bị treo, báo cáo chủ dự án để kill phiên an toàn trước khi xử lý tiếp.
- **Nếu không có dòng nào (xác nhận phiên cũ đã kết thúc hoàn toàn):**  
  $\rightarrow$ Chuyển sang bước 3.2 để đối soát trạng thái 11 mục.

### 3.2. Truy vấn đối soát trạng thái đầy đủ 11 mục (Reconciliation Query)
```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 -Atc "
SELECT
  (to_regclass('v3.ai_budget_scopes') IS NOT NULL) AS scopes_ok,
  (to_regclass('v3.ai_cost_calls') IS NOT NULL) AS calls_ok,
  EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'v3' AND table_name = 'ai_cost_calls' AND column_name = 'work_key'
  ) AS work_key_ok,
  (to_regclass('v3.ai_cost_call_charges') IS NOT NULL) AS charges_view_ok,
  (to_regprocedure('v3.ensure_ai_budget_scope(text, uuid, numeric)') IS NOT NULL) AS f1_ok,
  (to_regprocedure('v3.reserve_ai_budget(uuid, uuid, text, text, text, text, numeric, integer, uuid)') IS NOT NULL) AS f2_ok,
  (to_regprocedure('v3.settle_ai_budget(uuid, numeric, integer, bigint, bigint, bigint)') IS NOT NULL) AS f3_ok,
  (to_regprocedure('v3.release_ai_budget(uuid)') IS NOT NULL) AS f4_ok,
  (to_regprocedure('v3.expire_ai_budget(integer)') IS NOT NULL) AS f5_ok,
  EXISTS (SELECT 1 FROM supabase_migrations.schema_migrations WHERE version = '20261021130000') AS ledger_m23a_ok,
  EXISTS (SELECT 1 FROM supabase_migrations.schema_migrations WHERE version = '20261021140000') AS ledger_m23b_ok;
"
```

- **Kịch bản 1 (Commit thành công trọn vẹn `t|t|t|t|t|t|t|t|t|t|t`):**  
  Giao dịch đã commit thành công cả M2.3a và M2.3b trên server.  
  $\rightarrow$ **BẮT BUỘC CHẠY BỘ KIỂM TRA SAU ÁP DỤNG CỦA BƯỚC 3** (RLS, `security_invoker`, hàm 8 tham số cũ đã xóa, count=0, permissions) để đảm bảo toàn vẹn. Sau khi các kiểm tra này đạt, mới tiếp tục sang Bước 4 (Harness 14 ca).
- **Kịch bản 2 (Xác nhận rollback sạch `f|f|f|f|f|f|f|f|f|f|f` VÀ đã xác nhận phiên cũ kết thúc ở mục 3.1):**  
  Server đã tự động rollback trọn vẹn khi đứt kết nối.  
  $\rightarrow$ Kiểm tra lại đường truyền mạng rồi thực hiện lại Bước 3.  
  *(Lưu ý: Nếu mọi đối tượng đều chưa thấy `f|f|...` nhưng KHÔNG xác nhận được phiên cũ kết thúc ở mục 3.1, phải coi kết quả là chưa rõ và DỪNG LẠI).*
- **Kịch bản 3 (Trạng thái phân mảnh / Lệch pha):**  
  Một số trường `t`, một số trường `f`.  
  $\rightarrow$ **DỪNG TOÀN BỘ TIẾN TRÌNH**, giữ nguyên hiện trường và báo cáo chủ dự án / Codex rà soát thủ công, không tự ý can thiệp.

---

## 4. Hiện trạng schema tồn tại sau khi hoàn tất

Sau khi hoàn tất toàn bộ quy trình, cơ sở dữ liệu development sẽ có thêm cấu trúc sổ cái M2.3a + M2.3b nhưng **hoàn toàn không chứa dòng dữ liệu nào**:
1. **Bảng (2 bảng, 0 dòng dữ liệu, RLS enabled):**
   - `v3.ai_budget_scopes`: quản lý ngân sách chuẩn bị video/vùng.
   - `v3.ai_cost_calls`: ghi nhận trạng thái và chi phí từng lời gọi model (có thêm cột `work_key uuid` của M2.3b).
2. **View báo cáo (1 view, `security_invoker = true`):**
   - `v3.ai_cost_call_charges`: quy tắc đọc báo cáo của M2.3b, tính đủ `reserved_usd` cho các giữ chỗ quá hạn chưa settle (`charge_basis = 'overdue_reserved'`) dưới một mốc `statement_timestamp()` thống nhất mà không tự sửa dòng gốc.
3. **Chỉ mục (3 index):**
   - `ai_cost_calls_open_idx` (partial index `state = 'reserved'`).
   - `ai_cost_calls_requested_at_idx`.
   - `ai_cost_calls_work_key_idx` (partial index `work_key IS NOT NULL`).
4. **Hàm RPC (5 hàm RPC, `SECURITY INVOKER`, `search_path = ''`):**
   - `v3.ensure_ai_budget_scope(text, uuid, numeric) -> jsonb`
   - `v3.reserve_ai_budget(uuid, uuid, text, text, text, text, numeric, integer, uuid) -> jsonb` *(chữ ký 9 tham số có `p_work_key uuid default null`; chữ ký 8 tham số cũ đã được drop)*
   - `v3.settle_ai_budget(uuid, numeric, integer, bigint, bigint, bigint) -> jsonb`
   - `v3.release_ai_budget(uuid) -> jsonb`
   - `v3.expire_ai_budget(integer) -> integer`
5. **Phân quyền:**
   - Thu hồi toàn bộ quyền bảng, view và hàm khỏi `public`, `anon`, `authenticated`.
   - Cấp toàn quyền bảng, quyền `SELECT` trên view `v3.ai_cost_call_charges` và quyền `EXECUTE` các hàm cho `service_role`.
6. **Lịch sử migration (2 bản ghi trong `supabase_migrations.schema_migrations`):**
   - `20261021130000` | `ai_cost_ledger_m2_3a`
   - `20261021140000` | `ai_cost_ledger_m2_3b`
