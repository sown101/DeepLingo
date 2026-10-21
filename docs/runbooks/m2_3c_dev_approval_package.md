# Gói duyệt vận hành: Áp migration M2.3c (Mã lỗi chi phí Content & Ràng buộc an toàn) trên Dev

> **Trạng thái:** Bản chuẩn bị trình duyệt (đã cập nhật theo bộ 19 ca kiểm chứng của Claude tại `4dbc45d` và đối chiếu chỉ đọc trên dev) — **CHƯA ÁP MIGRATION / CHƯA BẬT ENFORCE**.
> **Tài liệu tham chiếu:** [M2_3_COST_CAPS_DESIGN.md](../product/M2_3_COST_CAPS_DESIGN.md) mục 8–9, [m23c-failure-codes-pg-local-run.md](../review/m23c-failure-codes-pg-local-run.md), [m2_3a_dev_approval_package.md](m2_3a_dev_approval_package.md), [STATUS.md](../product/STATUS.md).
> **Thư mục làm việc thống nhất:** `backend/`

---

## 1. Thông tin định danh & Phạm vi

- **Môi trường đích:** Supabase Hosted Development (`ENVIRONMENT=development`).
- **Project Reference bắt buộc:** `sqlcckgdfxyrepqawahn` (biến môi trường `DEEPLINGO_IT_PROJECT_REF`).
- **Target DSN:** `DEEPLINGO_LEDGER_PG_DSN` kết nối trực tiếp hoặc Session Pooler (`port 5432`) dưới quyền `postgres`. *(Cấm cổng `6543` Transaction Pooler vì không duy trì được session role).*
- **Định danh phiên áp migration:** `application_name = 'm23c-migration-apply'`.
- **Phụ thuộc migration trước:** Đã áp dụng và kiểm chứng thành công trên dev 2 migration:
  1. `20261021130000_ai_cost_ledger_m2_3a`
  2. `20261021140000_ai_cost_ledger_m2_3b` (14/14 ca PASS, residue = 0 tại commit `8fd7e2f`).
- **File migration M2.3c:**
  - `supabase/migrations/20261021150000_ai_budget_failure_codes_m2_3c.sql` (ledger `20261021150000`, `ai_budget_failure_codes_m2_3c`).
- **Bộ fixture/assertion chuẩn (19 ca):** Import trực tiếp `ALL_CASES`, `COUNTS_SQL`, `COUNT_NAMES` từ `scripts/platform/verify_content_failure_pg_m2_3c.py` (đã đạt 19/19 PASS trên PostgreSQL 16.15 local tại commit `4dbc45d`).
- **Ranh giới an toàn tuyệt đối:**
  - **CẤM chạy trực tiếp CLI `scripts/platform/verify_content_failure_pg_m2_3c.py` (`main()` / `replay()`) trên dev**, vì hàm `replay()` của runner local thực hiện `DROP DATABASE IF EXISTS`, tạo schema `auth` giả và replay lại 73 migration lịch sử. Trên dev chỉ import mảng `ALL_CASES` để chạy các ca kiểm chứng trong giao dịch rollback.
  - Giữ cờ `AI_COST_LEDGER_MODE=off`, không gọi bất kỳ mô hình AI nào.
  - Không bật chế độ `enforce` của transport trong đợt này.
  - Mọi ca kiểm chứng đều phải khôi phục số dòng của 5 bảng (`videos`, `video_work_intents`, `video_region_preparations`, `video_transcripts`, `transcript_segments`) về đúng baseline trước ca (`residue = 0`).

---

## 2. Đối chiếu chi tiết RPC và Constraint (Bản nền Repo vs Dev vs M2.3c)

### 2.1. Ràng buộc `video_work_failure_metadata_chk` trên `v3.video_work_intents`

| Đặc điểm | Bản nền Repo (`20261001115831_..._corrective.sql`) | Sau khi áp Migration M2.3c (`20261021150000`) |
|---|---|---|
| **Điều kiện NULL** | `(failure_class IS NULL AND failure_code IS NULL AND last_error_at IS NULL)` | **Giữ nguyên** |
| **Các `failure_class` cho phép** | `'transient'`, `'permanent'`, `'unknown'` | **Giữ nguyên** |
| **Các `failure_code` cho phép** | **12 mã:**<br>`transient_timeout`, `transient_network`, `provider_rate_limit`, `provider_temporary`, `database_temporary`, `content_unavailable`, `validation_failed`, `invariant_violation`, `configuration_error`, `unknown_failure`, `lease_lost`, `retry_exhausted` | **14 mã** (bổ sung 2 mã chi phí):<br>• *12 mã cũ giữ nguyên*<br>• **`budget_exhausted`** (vĩnh viễn: vượt trần chi phí vùng/video)<br>• **`budget_unavailable`** (tạm thời: không thể giữ chỗ chi phí) |
| **Điều kiện `last_error_at`** | `last_error_at IS NOT NULL` khi có lỗi | **Giữ nguyên** |
| **Đánh giá tương thích** | — | **Chỉ mở rộng tập giá trị (Widens constraint):** Mọi dòng hiện hữu đều thỏa mãn ràng buộc mới 100%. |

### 2.2. Hàm RPC `v3.record_content_work_failure`

| Đặc điểm | Bản nền Repo (`20261019120000_region_preparation_m1s2.sql`) | Sau khi áp Migration M2.3c (`20261021150000`) |
|---|---|---|
| **Chữ ký hàm** | `(p_intent_id uuid, p_claim_token uuid, p_claim_epoch bigint, p_failure_class text, p_failure_code text, p_explicit_retry boolean) RETURNS text` | **Giữ nguyên chữ ký** |
| **Thuộc tính an toàn** | `LANGUAGE plpgsql SECURITY INVOKER SET search_path = ''` | **Giữ nguyên** |
| **Phân quyền thực thi** | Chỉ `service_role` được cấp quyền `EXECUTE`; thu hồi khỏi `public, anon, authenticated` (`CREATE OR REPLACE` bảo toàn ACL hiện có) | **Giữ nguyên** |
| **Tập `p_failure_code` cho phép** | **10 mã** (không gồm `lease_lost` và `retry_exhausted` vì do hàm thu hồi lease ghi nội bộ):<br>`transient_timeout`, `transient_network`, `provider_rate_limit`, `provider_temporary`, `database_temporary`, `content_unavailable`, `validation_failed`, `invariant_violation`, `configuration_error`, `unknown_failure` | **12 mã** (bổ sung 2 mã):<br>• *10 mã cũ giữ nguyên*<br>• **`budget_exhausted`**<br>• **`budget_unavailable`** |
| **Quy tắc `p_explicit_retry`** | `p_explicit_retry IS NOT NULL AND NOT (p_failure_class = 'permanent' AND p_explicit_retry)` (nếu vi phạm văng lỗi `22023`) | **Giữ nguyên** (`budget_exhausted` là permanent nên bắt buộc `p_explicit_retry = false`) |
| **Nhánh xử lý theo `stage`** | • `transcript`: cập nhật `v3.videos.processing_*`<br>• `learning_preparation`: cập nhật `v3.videos.learning_*`<br>• `region_preparation` (`else`): cập nhật `v3.video_region_preparations` (`status`, `failure_code`, `retryable`, `completed_at`) | **Giữ nguyên hoàn toàn cả 3 nhánh:**<br>• `budget_exhausted` (`permanent`): Video/Region và Intent chuyển `failed` ngay, không lên lịch retry.<br>• `budget_unavailable` (`transient`): Intent chuyển `pending` kèm `next_retry_at` (khi `claim_epoch < 3`), Video chuyển `not_started` / Region chuyển `pending` (`retryable = false`); khi `claim_epoch = 3` (hết lượt) thì chuyển `failed` (`retryable = p_explicit_retry`). |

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
export PGAPPNAME="m23c-migration-apply"
```

---

### Bước 1: Đối chiếu chỉ đọc RPC/Constraint trên Dev với bản nền (Read-only Preflight)

Kiểm tra biến môi trường, lịch sử migration, và **so khớp nguyên văn thân hàm RPC `v3.record_content_work_failure` cùng ràng buộc `video_work_failure_metadata_chk` đang sống trên dev với bản nền trong repository**:

```bash
python3 -I -c "
import hashlib, os, re, sys
from pathlib import Path
sys.path.insert(0, os.environ['DRIVER_PATH'])
import psycopg2

dsn = os.environ.get('DEEPLINGO_LEDGER_PG_DSN', '')
ref = os.environ.get('DEEPLINGO_IT_PROJECT_REF', '')
assert ref == 'sqlcckgdfxyrepqawahn', f'Sai project ref: {ref}'
assert ref in dsn, 'DSN không chứa project ref sqlcckgdfxyrepqawahn'
assert ':6543' not in dsn and 'port=6543' not in dsn, 'Cấm dùng transaction pooler (port 6543)'

m1s2_sql = Path('supabase/migrations/20261019120000_region_preparation_m1s2.sql').read_text(encoding='utf-8')
m23c_sql = Path('supabase/migrations/20261021150000_ai_budget_failure_codes_m2_3c.sql').read_text(encoding='utf-8')

def extract_prosrc(sql_text: str) -> str:
    marker = 'create or replace function v3.record_content_work_failure('
    start = sql_text.index(marker)
    body_start = sql_text.index('as \$\$', start) + len('as \$\$')
    body_end = sql_text.index('end \$\$;', body_start) + len('end')
    return sql_text[body_start:body_end].strip()

expected_base_prosrc = extract_prosrc(m1s2_sql)
expected_m23c_prosrc = extract_prosrc(m23c_sql)

conn = psycopg2.connect(dsn, application_name='m23c-readonly-preflight')
conn.set_session(readonly=True, autocommit=True)
with conn.cursor() as cur:
    cur.execute('''
        SELECT version, name FROM supabase_migrations.schema_migrations
        WHERE version IN ('20261001041627', '20261001115831', '20261019120000',
                          '20261021130000', '20261021140000', '20261021150000')
        ORDER BY version
    ''')
    migrations = cur.fetchall()

    cur.execute('''
        SELECT pg_get_constraintdef(c.oid)
        FROM pg_constraint c
        JOIN pg_class t ON c.conrelid = t.oid
        JOIN pg_namespace n ON t.relnamespace = n.oid
        WHERE n.nspname = 'v3' AND t.relname = 'video_work_intents'
          AND c.conname = 'video_work_failure_metadata_chk'
    ''')
    constraint_def = cur.fetchone()[0]

    cur.execute('''
        SELECT p.prosrc, p.prosecdef, p.proconfig,
               pg_get_function_identity_arguments(p.oid) AS args,
               pg_get_function_result(p.oid) AS result_type
        FROM pg_proc p
        JOIN pg_namespace n ON p.pronamespace = n.oid
        WHERE n.nspname = 'v3' AND p.proname = 'record_content_work_failure'
    ''')
    rows = cur.fetchall()
    assert len(rows) == 1, f'Expected 1 overload of record_content_work_failure, found {len(rows)}'
    live_prosrc, prosecdef, proconfig, args, result_type = rows[0]

    cur.execute('''
        SELECT has_function_privilege('anon', 'v3.record_content_work_failure(uuid,uuid,bigint,text,text,boolean)', 'execute'),
               has_function_privilege('authenticated', 'v3.record_content_work_failure(uuid,uuid,bigint,text,text,boolean)', 'execute'),
               has_function_privilege('service_role', 'v3.record_content_work_failure(uuid,uuid,bigint,text,text,boolean)', 'execute')
    ''')
    grants = cur.fetchone()
conn.close()

norm = lambda s: '\n'.join(line.rstrip() for line in s.strip().splitlines())
base_match = (norm(live_prosrc) == norm(expected_base_prosrc))
print('MIGRATIONS:', migrations)
print('CONSTRAINT_DEF:', constraint_def)
print('RPC_SIGNATURE:', args, '->', result_type)
print('RPC_SECURITY_DEFINER:', prosecdef, 'PROCONFIG:', proconfig, 'GRANTS(anon,auth,service):', grants)
print('LIVE_PROSRC_MD5:', hashlib.md5(norm(live_prosrc).encode()).hexdigest())
print('BASE_M1S2_MD5:  ', hashlib.md5(norm(expected_base_prosrc).encode()).hexdigest())
print('M23C_DRAFT_MD5: ', hashlib.md5(norm(expected_m23c_prosrc).encode()).hexdigest())
print('BASE_EXACT_MATCH:', base_match)
assert base_match, 'DỪNG: Thân hàm record_content_work_failure trên dev KHÁC bản nền 20261019120000!'
assert 'budget_exhausted' not in constraint_def and 'budget_unavailable' not in constraint_def, 'DỪNG: Constraint đã có mã budget!'
assert grants == (False, False, True), f'DỪNG: Quyền thực thi hàm sai: {grants}'
"
```

*Kết quả đã chạy đối chiếu chỉ đọc trên Dev (`sqlcckgdfxyrepqawahn`, 2026-10-21):*
- `GUARD_CHECK_PASSED (dsn_present=True, project_ref_matches=True)`
- `MIGRATIONS`: `[('20261021130000', 'ai_cost_ledger_m2_3a'), ('20261021140000', 'ai_cost_ledger_m2_3b')]` (chưa có `20261021150000`; `region_preparation_m1s2` được ghi ở version `20261018204617`).
- `CONSTRAINT_DEF`: `CHECK ((((failure_class IS NULL) AND (failure_code IS NULL) AND (last_error_at IS NULL)) OR ((failure_class IS NOT NULL) AND (failure_class = ANY (ARRAY['transient'::text, 'permanent'::text, 'unknown'::text])) AND (failure_code IS NOT NULL) AND (failure_code = ANY (ARRAY['transient_timeout'::text, 'transient_network'::text, 'provider_rate_limit'::text, 'provider_temporary'::text, 'database_temporary'::text, 'content_unavailable'::text, 'validation_failed'::text, 'invariant_violation'::text, 'configuration_error'::text, 'unknown_failure'::text, 'lease_lost'::text, 'retry_exhausted'::text])) AND (last_error_at IS NOT NULL))))` — khớp 100% với 12 mã của bản nền `20261001115831_content_retry_policy_v6b2e_corrective.sql`, chưa có `budget_exhausted` và `budget_unavailable`.
- `RPC_SIGNATURE`: `p_intent_id uuid, p_claim_token uuid, p_claim_epoch bigint, p_failure_class text, p_failure_code text, p_explicit_retry boolean -> text`
- `RPC_SECURITY_DEFINER`: `False`, `PROCONFIG`: `['search_path=""']`, `GRANTS(anon,auth,service)`: `(False, False, True)`.
- `LIVE_RAW_PROSRC_MD5`: `5988e8c665208ecec21b3abf503004e1`
- `LIVE_NORM_PROSRC_MD5`: `289402119f7b57e998b505fe62e15449` == `BASE_M1S2_NORM_MD5`: `289402119f7b57e998b505fe62e15449` (`BASE_EXACT_MATCH: True`; bản đích M2.3c sau khi áp sẽ có MD5 chuẩn hóa là `124960a6a27475835138b75792fe37a8`).
- **Nếu khi chạy lại ở thời điểm thực thi mà bất kỳ kiểm tra nào khác kết quả trên: DỪNG NGAY LẬP TỨC và báo cáo.**

---

### Bước 2: Thử migration M2.3c và chạy 19 ca của Claude trong một transaction ROLLBACK

Thực thi DDL của `20261021150000_ai_budget_failure_codes_m2_3c.sql` và chạy toàn bộ **19 ca kiểm chứng (`ALL_CASES`)** từ `scripts/platform/verify_content_failure_pg_m2_3c.py` bên trong **một transaction duy nhất**, mỗi ca bọc trong `SAVEPOINT` để kiểm tra `residue = 0`, sau đó **`ROLLBACK` toàn bộ transaction** để DB dev không thay đổi:

```bash
python3 -I -c "
import os, sys
from pathlib import Path
sys.path.insert(0, os.environ['DRIVER_PATH'])
sys.path.insert(0, str(Path.cwd()))
import psycopg2
from scripts.platform import verify_content_failure_pg_m2_3c as m23c

m23c.psycopg2 = psycopg2
dsn = os.environ['DEEPLINGO_LEDGER_PG_DSN']
sql_ddl = Path('supabase/migrations/20261021150000_ai_budget_failure_codes_m2_3c.sql').read_text(encoding='utf-8')

conn = psycopg2.connect(dsn, application_name='m23c-rollback-rehearsal')
conn.autocommit = False

def get_counts(cur):
    cur.execute(m23c.COUNTS_SQL)
    return dict(zip(m23c.COUNT_NAMES, cur.fetchone()))

try:
    with conn.cursor() as cur:
        baseline = get_counts(cur)
        print('PRE_DDL_BASELINE:', baseline)

        # 1. Áp DDL M2.3c trong transaction tạm
        cur.execute(sql_ddl)

        # 2. Chạy toàn bộ 19 ca kiểm chứng (10 video + 7 region + 2 role denial)
        results = []
        for idx, (name, body) in enumerate(m23c.ALL_CASES, 1):
            sp = f'm23c_case_{idx}'
            cur.execute(f'SAVEPOINT {sp}')
            try:
                observed = body(cur)
                status = 'PASS'
                err = None
            except Exception as exc:
                status = 'FAIL'
                err = f'{type(exc).__name__}: {exc}'
            finally:
                cur.execute(f'ROLLBACK TO SAVEPOINT {sp}')
                cur.execute(f'RELEASE SAVEPOINT {sp}')
                cur.execute('RESET ROLE')
            after = get_counts(cur)
            residue = {k: after[k] - baseline[k] for k in m23c.COUNT_NAMES}
            if any(residue.values()):
                status = 'FAIL'
                err = f'{err or \"\"} | residue={residue}'
            results.append((name, status, observed if status == 'PASS' else err))
            print(f'[{idx:02d}/19] {status} {name}')
finally:
    conn.rollback()

with conn.cursor() as cur:
    post_rollback_counts = get_counts(cur)
    cur.execute('''
        SELECT pg_get_constraintdef(c.oid) LIKE '%budget_exhausted%',
               (SELECT p.prosrc LIKE '%budget_exhausted%' FROM pg_proc p
                JOIN pg_namespace n ON p.pronamespace = n.oid
                WHERE n.nspname = 'v3' AND p.proname = 'record_content_work_failure')
        FROM pg_constraint c
        JOIN pg_class t ON c.conrelid = t.oid
        JOIN pg_namespace n ON t.relnamespace = n.oid
        WHERE n.nspname = 'v3' AND t.relname = 'video_work_intents'
          AND c.conname = 'video_work_failure_metadata_chk'
    ''')
    c_has, p_has = cur.fetchone()
conn.rollback()
conn.close()

passed = sum(1 for _, s, _ in results if s == 'PASS')
print(f'SUMMARY: {passed}/19 passed; post_rollback_counts_match={post_rollback_counts == baseline}; leaked_ddl={(c_has, p_has)}')
assert passed == 19, f'DỪNG: Có ca thất bại: {[r for r in results if r[1] != \"PASS\"]}'
assert post_rollback_counts == baseline, f'DỪNG: Số dòng lệch sau rollback: {post_rollback_counts} != {baseline}'
assert (c_has, p_has) == (False, False), 'DỪNG: DDL không được rollback sạch!'
"
```

*Yêu cầu bắt buộc ở Bước 2:*
- Đạt **19/19 ca `PASS`** (10 ca nhánh video, 7 ca nhánh vùng, 2 ca từ chối quyền `anon`/`authenticated` `42501`).
- `post_rollback_counts_match=True` (tồn dư bằng 0 trên cả 5 bảng).
- `leaked_ddl=(False, False)` (ràng buộc và hàm khôi phục nguyên trạng bản nền sau `ROLLBACK`).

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

### Bước 4: Kiểm tra sau áp dụng & Chạy lại 19 ca kiểm chứng trên hàm đã commit

#### 4.1. Kiểm tra catalog, định nghĩa hàm, constraint và phân quyền
```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 -Atc "
-- 1. Bản ghi ledger M2.3c đã tồn tại
SELECT version, name FROM supabase_migrations.schema_migrations
WHERE version = '20261021150000';

-- 2. Ràng buộc video_work_failure_metadata_chk có đủ 14 mã lỗi
SELECT pg_get_constraintdef(c.oid) LIKE '%budget_exhausted%'
   AND pg_get_constraintdef(c.oid) LIKE '%budget_unavailable%' AS constraint_ok
FROM pg_constraint c
JOIN pg_class t ON c.conrelid = t.oid
JOIN pg_namespace n ON t.relnamespace = n.oid
WHERE n.nspname = 'v3' AND t.relname = 'video_work_intents'
  AND c.conname = 'video_work_failure_metadata_chk';

-- 3. Hàm v3.record_content_work_failure có security_invoker (prosecdef=f), search_path='' và chứa đủ 2 mã mới
SELECT
  p.prosecdef AS is_security_definer,
  p.proconfig,
  p.prosrc LIKE '%budget_exhausted%' AND p.prosrc LIKE '%budget_unavailable%' AS prosrc_has_new_codes
FROM pg_proc p
JOIN pg_namespace n ON p.pronamespace = n.oid
WHERE n.nspname = 'v3' AND p.proname = 'record_content_work_failure';

-- 4. Phân quyền: chỉ service_role có quyền execute, anon và authenticated bị thu hồi
SELECT
  has_function_privilege('anon', 'v3.record_content_work_failure(uuid, uuid, bigint, text, text, boolean)', 'execute') AS anon_can_exec,
  has_function_privilege('authenticated', 'v3.record_content_work_failure(uuid, uuid, bigint, text, text, boolean)', 'execute') AS auth_can_exec,
  has_function_privilege('service_role', 'v3.record_content_work_failure(uuid, uuid, bigint, text, text, boolean)', 'execute') AS service_can_exec;
"
```
*Tiêu chuẩn nghiệm thu 4.1:*
1. Dòng ledger: `20261021150000|ai_budget_failure_codes_m2_3c`.
2. `constraint_ok`: `t`.
3. Hàm: `f|{search_path=""}|t`.
4. Quyền thực thi: `f|f|t`.

#### 4.2. Chạy bộ 19 ca kiểm chứng (`ALL_CASES`) trên hàm thật đã commit (mỗi ca tự `BEGIN ... ROLLBACK`)
```bash
python3 -I -c "
import json, os, sys
from datetime import UTC, datetime
from pathlib import Path
sys.path.insert(0, os.environ['DRIVER_PATH'])
sys.path.insert(0, str(Path.cwd()))
import psycopg2
from scripts.platform import verify_content_failure_pg_m2_3c as m23c

m23c.psycopg2 = psycopg2
conn = psycopg2.connect(os.environ['DEEPLINGO_LEDGER_PG_DSN'], application_name='m23c-post-apply-verify')
conn.autocommit = True

baseline = m23c._counts(conn)
results = []
for name, body in m23c.ALL_CASES:
    with conn.cursor() as cur:
        cur.execute('BEGIN')
        try:
            observed = body(cur)
            entry = {'case': name, 'status': 'PASS', 'observed': observed}
        except Exception as exc:
            entry = {'case': name, 'status': 'FAIL', 'error': f'{type(exc).__name__}: {exc}'}
        finally:
            cur.execute('ROLLBACK')
    residue = {k: v - baseline[k] for k, v in m23c._counts(conn).items()}
    entry['residue_after_rollback'] = residue
    if any(residue.values()):
        entry['status'] = 'FAIL'
        entry['error'] = f\"{entry.get('error', '')} | residue: {residue}\".strip(' |')
    results.append(entry)
    print(f\"{entry['status']} {name}\")

final_counts = m23c._counts(conn)
conn.close()

passed = sum(1 for r in results if r['status'] == 'PASS')
report = {
    'verified_utc': datetime.now(UTC).isoformat(),
    'target': 'dev',
    'project_ref': os.environ['DEEPLINGO_IT_PROJECT_REF'],
    'migration': '20261021150000_ai_budget_failure_codes_m2_3c.sql',
    'baseline_counts': baseline,
    'final_counts': final_counts,
    'passed': passed,
    'failed': len(results) - passed,
    'cases': results,
}
out = Path('it-m23c-dev-results.json')
out.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding='utf-8')
print(f'POST_APPLY_CASES: {passed}/{len(results)} passed; final_counts_match={final_counts == baseline}')
assert passed == 19 and final_counts == baseline
"
```

---

### Bước 5: Kiểm tra tồn dư, Phục hồi sự cố & Gỡ bỏ runtime công cụ

#### 5.1. Xác nhận tồn dư bằng 0
```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 -Atc "
SELECT count(*) FROM v3.video_work_intents
WHERE failure_code IN ('budget_exhausted', 'budget_unavailable');
"
```
*Yêu cầu:* Trả về `0`.

#### 5.2. Gỡ bỏ runtime tạm
```bash
bash scripts/platform/ledger_pg_runtime_m2_3a.sh stop "$TASK_DIR"
```

#### 5.3. Đối soát khi mất kết nối / phản hồi chưa rõ ở Bước 3
- Nếu phiên `psql` ở Bước 3 mất kết nối ngay lúc `COMMIT` và không rõ kết quả:
  1. Mở kết nối chỉ đọc kiểm tra `pg_stat_activity` xem còn phiên `application_name = 'm23c-migration-apply'` đang chạy không:
     ```sql
     SELECT pid, state, xact_start, query FROM pg_stat_activity WHERE application_name = 'm23c-migration-apply';
     ```
  2. Kiểm tra bảng lịch sử migration và catalog:
     ```sql
     SELECT version, name FROM supabase_migrations.schema_migrations WHERE version = '20261021150000';
     ```
  3. Vì Bước 3 chạy DDL và `INSERT` trong cùng một `BEGIN ... COMMIT`:
     - Nếu có dòng `20261021150000`: Transaction đã commit thành công $\rightarrow$ chuyển sang Bước 4.
     - Nếu chưa có dòng `20261021150000` và không còn phiên `m23c-migration-apply`: Transaction đã rollback hoàn toàn $\rightarrow$ chạy lại Bước 3.
     - Nếu phát hiện trạng thái lệch pha bất thường: **DỪNG NGAY LẬP TỨC** và báo cáo chủ dự án.
