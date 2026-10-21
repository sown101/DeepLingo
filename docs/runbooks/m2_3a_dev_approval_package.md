# Gói duyệt vận hành: Áp migration và kiểm chứng PostgreSQL Sổ cái Chi phí AI (M2.3a) trên Dev

> **Trạng thái:** Bản chuẩn bị trình duyệt — CHƯA ĐƯỢC CHẠY. Cần chủ dự án phê duyệt toàn bộ gói trước khi thực thi.  
> **Tài liệu tham chiếu:** [M2_3_COST_CAPS_DESIGN.md](../product/M2_3_COST_CAPS_DESIGN.md), [ai-cost-ledger-pg-verification.md](ai-cost-ledger-pg-verification.md).  
> **Thư mục làm việc thống nhất:** `backend/`

---

## 1. Thông tin định danh & Phạm vi

- **Môi trường đích:** Supabase Hosted Development (`ENVIRONMENT=development`).
- **Project Reference bắt buộc:** `sqlcckgdfxyrepqawahn` (biến môi trường `DEEPLINGO_IT_PROJECT_REF`).
- **Target DSN:** `DEEPLINGO_LEDGER_PG_DSN` kết nối trực tiếp hoặc Session Pooler (`port 5432`) dưới quyền `postgres`. *(Cấm cổng `6543` Transaction Pooler vì không duy trì được session role).*
- **File migration duy nhất:** `supabase/migrations/20261021130000_ai_cost_ledger_m2_3a.sql`.
- **Harness:** `scripts/platform/verify_ledger_pg_m2_3a.py`.
- **Runtime công cụ bổ trợ:** `scripts/platform/ledger_pg_runtime_m2_3a.sh`.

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
export DEEPLINGO_IT_PROJECT_REF="sqlcckgdfxyrepqawahn"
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

#### 1.2. Kiểm tra quyền role và schema nền tảng
```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 -Atc "
SELECT rolname, rolbypassrls FROM pg_roles WHERE rolname IN ('anon', 'authenticated', 'service_role') ORDER BY rolname;
SELECT schema_name FROM information_schema.schemata WHERE schema_name IN ('v3', 'extensions');
"
```
*Yêu cầu:* Đủ 3 role (`service_role` có `rolbypassrls = t`), đủ 2 schema.

#### 1.3. Ghi nhận Baseline đối tượng và lịch sử migration
Truy vấn trạng thái hiện tại trên DB dev:
```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 -Atc "
SELECT
  (to_regclass('v3.ai_budget_scopes') IS NOT NULL) AS scopes_exists,
  (to_regclass('v3.ai_cost_calls') IS NOT NULL) AS calls_exists,
  (to_regprocedure('v3.ensure_ai_budget_scope(text, uuid, numeric)') IS NOT NULL) AS f1_exists,
  (to_regprocedure('v3.reserve_ai_budget(uuid, uuid, text, text, text, text, numeric, integer)') IS NOT NULL) AS f2_exists,
  (to_regprocedure('v3.settle_ai_budget(uuid, numeric, integer, bigint, bigint, bigint)') IS NOT NULL) AS f3_exists,
  (to_regprocedure('v3.release_ai_budget(uuid)') IS NOT NULL) AS f4_exists,
  (to_regprocedure('v3.expire_ai_budget(integer)') IS NOT NULL) AS f5_exists,
  EXISTS (SELECT 1 FROM supabase_migrations.schema_migrations WHERE version = '20261021130000') AS ledger_exists;
"
```

- **Trường hợp A (Baseline sạch - Chuẩn):** Kết quả là `f|f|f|f|f|f|f|f` (chưa có bảng, hàm, chưa có bản ghi ledger). $\rightarrow$ Chuyển sang Bước 2.
- **Trường hợp B (Bất thường / Lệch pha):** Một số trường là `t` và một số là `f`, hoặc bảng đã có dòng dữ liệu $> 0$. $\rightarrow$ **DỪNG NGAY ĐỂ ĐỐI SOÁT**, không chạy tiếp.
- **Trường hợp C (Đã áp dụng đồng bộ từ trước):** Kết quả là `t|t|t|t|t|t|t|t` và 2 bảng đều có 0 dòng. $\rightarrow$ Bỏ qua Bước 2 & 3, chuyển thẳng sang Bước 4 (chạy 13 ca).

---

### Bước 2: Kiểm tra migration trong rollback (Rollback test)

Chạy migration và kiểm thử tính toàn vẹn bên trong một transaction duy nhất rồi `ROLLBACK`:

```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 << 'EOF'
BEGIN;

-- 1. Chạy DDL migration trong transaction tạm
\i supabase/migrations/20261021130000_ai_cost_ledger_m2_3a.sql

-- 2. Kiểm tra đối tượng và quyền tồn tại ngay trong transaction
SELECT
  to_regclass('v3.ai_budget_scopes') IS NOT NULL AS scopes_ok,
  to_regclass('v3.ai_cost_calls') IS NOT NULL AS calls_ok,
  to_regprocedure('v3.ensure_ai_budget_scope(text, uuid, numeric)') IS NOT NULL AS f1_ok,
  to_regprocedure('v3.reserve_ai_budget(uuid, uuid, text, text, text, text, numeric, integer)') IS NOT NULL AS f2_ok,
  to_regprocedure('v3.settle_ai_budget(uuid, numeric, integer, bigint, bigint, bigint)') IS NOT NULL AS f3_ok,
  to_regprocedure('v3.release_ai_budget(uuid)') IS NOT NULL AS f4_ok,
  to_regprocedure('v3.expire_ai_budget(integer)') IS NOT NULL AS f5_ok;

-- 3. Hủy bỏ toàn bộ transaction
ROLLBACK;
EOF
```

#### Xác nhận sau rollback khôi phục đúng Baseline:
Chạy lại truy vấn Baseline từ mục 1.3:
```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 -Atc "
SELECT
  (to_regclass('v3.ai_budget_scopes') IS NOT NULL),
  (to_regclass('v3.ai_cost_calls') IS NOT NULL),
  (to_regprocedure('v3.ensure_ai_budget_scope(text, uuid, numeric)') IS NOT NULL),
  (to_regprocedure('v3.reserve_ai_budget(uuid, uuid, text, text, text, text, numeric, integer)') IS NOT NULL),
  (to_regprocedure('v3.settle_ai_budget(uuid, numeric, integer, bigint, bigint, bigint)') IS NOT NULL),
  (to_regprocedure('v3.release_ai_budget(uuid)') IS NOT NULL),
  (to_regprocedure('v3.expire_ai_budget(integer)') IS NOT NULL),
  EXISTS (SELECT 1 FROM supabase_migrations.schema_migrations WHERE version = '20261021130000');
"
```
*Điều kiện tiếp tục:* Kết quả trả về phải khớp **chính xác 100% với Baseline ghi nhận ở mục 1.3** (`f|f|f|f|f|f|f|f`).

---

### Bước 3: Áp migration chính thức và ghi Supabase Migration Ledger

Áp dụng đúng file migration này và ghi nhận lịch sử vào bảng `supabase_migrations.schema_migrations` trong cùng một transaction nguyên tử:

> [!WARNING]
> Tuyệt đối KHÔNG dùng `supabase db push` vì repository có các migration lịch sử (001–029) chưa được đồng bộ vào ledger, lệnh push hàng loạt sẽ cố chạy lại migration cũ và gây lỗi.

```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 << 'EOF'
BEGIN;

-- 1. Thực thi DDL
\i supabase/migrations/20261021130000_ai_cost_ledger_m2_3a.sql

-- 2. Ghi nhận vào ledger migration của Supabase
INSERT INTO supabase_migrations.schema_migrations (version, name)
VALUES ('20261021130000', 'ai_cost_ledger_m2_3a');

COMMIT;
EOF
```

#### Đối chiếu xác nhận ngay sau khi áp dụng:
```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 -Atc "
SELECT version, name FROM supabase_migrations.schema_migrations WHERE version = '20261021130000';
SELECT relname, relrowsecurity FROM pg_class WHERE relname IN ('ai_budget_scopes', 'ai_cost_calls') AND relnamespace = 'v3'::regnamespace;
SELECT (SELECT count(*) FROM v3.ai_budget_scopes) AS scopes_count, (SELECT count(*) FROM v3.ai_cost_calls) AS calls_count;
"
```
*Yêu cầu kết quả:*
- `version = '20261021130000'`, `name = 'ai_cost_ledger_m2_3a'`.
- `relrowsecurity = t` trên cả 2 bảng.
- `scopes_count = 0` và `calls_count = 0`.

---

### Bước 4: Chạy 13 ca kiểm chứng trên Dev

Kích hoạt harness kiểm chứng bằng Python cô lập (`-I`) và cờ xác nhận chủ dự án phê duyệt:

```bash
python3 -I scripts/platform/verify_ledger_pg_m2_3a.py \
  --target dev \
  --confirm-dev \
  --driver-path "$DRIVER_PATH"
```

#### Hành vi thực tế của Harness:
1. **Preflight:** Kiểm tra kết nối role, xác nhận các hàm tồn tại và 2 bảng đang có đúng 0 dòng. Nếu vi phạm, harness dừng ngay từ preflight và trả exit code 2.
2. **Thực thi ca test:** Harness lặp qua 13 ca test. Nếu một ca gặp lỗi (FAIL):
   - Harness ghi nhận kết quả `FAIL` kèm chuỗi exception và thời gian chạy.
   - **Harness tiếp tục chạy các ca còn lại** để thu thập đầy đủ chẩn đoán của toàn bộ suite, không dừng đột ngột giữa chừng.
3. **Dọn dẹp tự động:** Khối `finally:` của harness luôn chạy để dọn dẹp các dòng dữ liệu test đã cam kết theo manifest ghi trước `it-m23a-<run_id>.json`.
4. **Mã thoát (Exit code):** Trả về `0` khi và chỉ khi 13/13 ca đạt (`PASS`) VÀ tồn dư `residue` đều bằng `0`. Trả về `1` nếu có ca thất bại hoặc tồn dư khác `0`.

---

### Bước 5: Kiểm tra tồn dư, phục hồi sự cố & gỡ bỏ runtime công cụ

#### 5.1. Xác nhận dọn dẹp dữ liệu
Báo cáo harness in ra dòng cuối: `13/13 passed; cleanup clean=True residue={... all 0}`.  
Kiểm tra trực tiếp lại trên database:
```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 -Atc "
SELECT (SELECT count(*) FROM v3.ai_cost_calls) AS calls_left,
       (SELECT count(*) FROM v3.ai_budget_scopes) AS scopes_left;
"
```
*Yêu cầu:* `0|0`.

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
> **CẤM CHẠY LẠI LỆNH NGAY LẬP TỨC.** Mất phản hồi lúc commit có thể do mạng đứt sau khi DB đã commit thành công hoặc DB đã tự động rollback.

Chạy truy vấn đối soát trạng thái (Reconciliation Query):
```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 -Atc "
SELECT
  to_regclass('v3.ai_budget_scopes') IS NOT NULL AS scopes_ok,
  to_regclass('v3.ai_cost_calls') IS NOT NULL AS calls_ok,
  to_regprocedure('v3.reserve_ai_budget(uuid, uuid, text, text, text, text, numeric, integer)') IS NOT NULL AS func_ok,
  EXISTS (SELECT 1 FROM supabase_migrations.schema_migrations WHERE version = '20261021130000') AS ledger_ok;
"
```
- **Kịch bản 1 (`t|t|t|t`):** Giao dịch đã commit thành công trên server. Không áp lại; tiếp tục sang Bước 4.
- **Kịch bản 2 (`f|f|f|f`):** Giao dịch đã rollback trọn vẹn trên server. Kiểm tra lại đường truyền mạng rồi thực hiện lại Bước 3.
- **Kịch bản 3 (Trạng thái hỗn hợp `t/f`):** DB rơi vào trạng thái phân mảnh. **DỪNG TOÀN BỘ TIẾN TRÌNH**, giữ nguyên hiện trường và báo cáo chủ dự án / Codex rà soát thủ công.

---

## 4. Hiện trạng schema tồn tại sau khi hoàn tất

Sau khi hoàn tất toàn bộ quy trình, cơ sở dữ liệu development sẽ có thêm cấu trúc sổ cái nhưng **hoàn toàn không chứa dòng dữ liệu nào**:
1. **Bảng (2 bảng, 0 dòng dữ liệu, RLS enabled):**
   - `v3.ai_budget_scopes`: quản lý ngân sách chuẩn bị video/vùng.
   - `v3.ai_cost_calls`: ghi nhận trạng thái và chi phí từng lời gọi model.
2. **Chỉ mục (2 index):**
   - `ai_cost_calls_open_idx` (partial index `state = 'reserved'`).
   - `ai_cost_calls_requested_at_idx`.
3. **Hàm RPC (5 hàm `SECURITY INVOKER`, `search_path = ''`):**
   - `v3.ensure_ai_budget_scope(text, uuid, numeric) -> jsonb`
   - `v3.reserve_ai_budget(uuid, uuid, text, text, text, text, numeric, integer) -> jsonb`
   - `v3.settle_ai_budget(uuid, numeric, integer, bigint, bigint, bigint) -> jsonb`
   - `v3.release_ai_budget(uuid) -> jsonb`
   - `v3.expire_ai_budget(integer) -> integer`
4. **Phân quyền:**
   - Thu hồi toàn bộ quyền khỏi `public`, `anon`, `authenticated`.
   - Cấp toàn quyền bảng và `EXECUTE` hàm cho `service_role`.
5. **Lịch sử migration:**
   - Bản ghi `20261021130000` | `ai_cost_ledger_m2_3a` trong `supabase_migrations.schema_migrations`.
