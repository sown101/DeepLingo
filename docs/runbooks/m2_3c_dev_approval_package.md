# Gói duyệt vận hành: Áp migration M2.3c (Mã lỗi chi phí Content & Ràng buộc an toàn) trên Dev

> **Trạng thái:** Bản chuẩn bị tài liệu — **CHƯA ĐƯỢC CHẠY TRÊN DEV / CHƯA ÁP MIGRATION / CHƯA BẬT ENFORCE**.  
> **Điều kiện tiên quyết:** Chờ Claude hoàn thiện kiểm chứng local nhánh vùng (`test_prefork` / qualification worker) trước khi chốt gói và trình chủ dự án phê duyệt. Tuyệt đối không tự ý áp migration hay bật cờ `enforce` trước khi có lệnh duyệt.  
> **Tài liệu tham chiếu:** [M2_3_COST_CAPS_DESIGN.md](../product/M2_3_COST_CAPS_DESIGN.md) mục 8–9, [m2_3a_dev_approval_package.md](m2_3a_dev_approval_package.md), [STATUS.md](../product/STATUS.md).  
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
- **File migration M2.3c chuẩn bị:**
  - `supabase/migrations/20261021150000_ai_budget_failure_codes_m2_3c.sql` (bản nháp).
- **Phạm vi thay đổi database:**
  1. `v3.video_work_intents`: Drop và tạo lại ràng buộc `video_work_failure_metadata_chk` để bổ sung thêm 2 mã lỗi chi phí: `'budget_exhausted'` (vĩnh viễn) và `'budget_unavailable'` (tạm thời) — nâng tổng số mã lỗi từ 12 lên 14.
  2. `v3.record_content_work_failure`: Cập nhật thân hàm để cho phép ghi nhận 2 mã lỗi mới `'budget_exhausted'` và `'budget_unavailable'` — nâng tổng số mã lỗi RPC từ 10 lên 12. Giữ nguyên chữ ký 6 tham số, `security invoker`, `search_path = ''` và phân quyền chỉ dành riêng cho `service_role`.
  3. Thông báo tải lại schema cache: `notify pgrst, 'reload schema'`.
- **Ranh giới an toàn tuyệt đối:**
  - Giữ cờ `AI_COST_LEDGER_MODE=off`, không gọi bất kỳ mô hình AI nào.
  - Không tự ý bật chế độ `enforce` của transport.
  - Không để lại bất kỳ dữ liệu test rác nào trên DB dev sau khi thử nghiệm (tồn dư = 0).

---

## 2. Đối chiếu chi tiết RPC và Constraint (Hiện trạng Dev vs M2.3c)

### 2.1. Ràng buộc `video_work_failure_metadata_chk` trên `v3.video_work_intents`

| Đặc điểm | Hiện trạng trên Dev (từ `20261001115831`) | Sau khi áp Migration M2.3c (`20261021150000`) |
|---|---|---|
| **Điều kiện NULL** | `(failure_class IS NULL AND failure_code IS NULL AND last_error_at IS NULL)` | **Giữ nguyên** |
| **Các failure_class cho phép** | `'transient'`, `'permanent'`, `'unknown'` | **Giữ nguyên** |
| **Các failure_code cho phép** | **12 mã:**<br>• `transient_timeout`, `transient_network`<br>• `provider_rate_limit`, `provider_temporary`<br>• `database_temporary`, `content_unavailable`<br>• `validation_failed`, `invariant_violation`<br>• `configuration_error`, `unknown_failure`<br>• `lease_lost`, `retry_exhausted` | **14 mã** (bổ sung 2 mã chi phí):<br>• *12 mã cũ giữ nguyên*<br>• **`budget_exhausted`** (vĩnh viễn: vượt trần chi phí vùng/video)<br>• **`budget_unavailable`** (tạm thời: không thể giữ chỗ chi phí) |
| **Điều kiện `last_error_at`** | `last_error_at IS NOT NULL` khi có lỗi | **Giữ nguyên** |
| **Đánh giá rủi ro tương thích** | — | **An toàn tuyệt đối (Widens constraint):** Chỉ mở rộng tập giá trị hợp lệ, mọi bản ghi hiện có trên dev đều thỏa mãn ràng buộc mới 100%. Không khóa bảng lâu. |

### 2.2. Hàm RPC `v3.record_content_work_failure`

| Đặc điểm | Hiện trạng trên Dev (từ `20261019120000`) | Sau khi áp Migration M2.3c (`20261021150000`) |
|---|---|---|
| **Chữ ký hàm** | `(p_intent_id uuid, p_claim_token uuid, p_claim_epoch bigint, p_failure_class text, p_failure_code text, p_explicit_retry boolean) RETURNS text` | **Giữ nguyên chữ ký** |
| **Thuộc tính an toàn** | `LANGUAGE plpgsql SECURITY INVOKER SET search_path = ''` | **Giữ nguyên** |
| **Phân quyền thực thi** | Chỉ `service_role` được cấp quyền; thu hồi khỏi `public, anon, authenticated` | **Giữ nguyên** |
| **Tập `p_failure_code` cho phép** | **10 mã** (không gồm `lease_lost` và `retry_exhausted` vì do scheduler xử lý nội bộ):<br>`transient_timeout`, `transient_network`, `provider_rate_limit`, `provider_temporary`, `database_temporary`, `content_unavailable`, `validation_failed`, `invariant_violation`, `configuration_error`, `unknown_failure` | **12 mã** (bổ sung 2 mã):<br>• *10 mã cũ giữ nguyên*<br>• **`budget_exhausted`**<br>• **`budget_unavailable`** |
| **Quy tắc `p_explicit_retry`** | `p_explicit_retry IS NOT NULL AND NOT (p_failure_class = 'permanent' AND p_explicit_retry)` (nếu vi phạm văng lỗi `22023`) | **Giữ nguyên** (`budget_exhausted` là permanent nên bắt buộc `p_explicit_retry = false`) |
| **Chuyển trạng thái khi gặp lỗi** | • `transient`: tính exponential backoff `60 * 2^(epoch - 1)` nếu dưới ngưỡng epoch; chuyển intent sang `pending` với `next_retry_at`.<br>• `permanent`: không có delay; cập nhật Video/Region sang `failed`, intent sang `failed`. | **Giữ nguyên luồng xử lý:**<br>• `budget_exhausted` (`permanent`): Region/Video và Intent chuyển `failed` ngay, không retry tự động.<br>• `budget_unavailable` (`transient`): Intent chuyển `pending` để Beat retry sau 60s/120s. |

---

## 3. Thứ tự quy trình 5 bước kiểm tra & thực thi

Mọi thao tác dòng lệnh đều thực thi từ thư mục **`backend/`** trên WSL Ubuntu 24.04.

### Bước 0: Chuẩn bị runtime công cụ

Khởi tạo công cụ client tách biệt:
```bash
cd backend
bash scripts/platform/ledger_pg_runtime_m2_3a.sh start
```
Gán biến môi trường phiên làm việc:
```bash
export TASK_DIR="/tmp/deeplingo-m23a-pg.XXXXXX"   # Thay XXXXXX bằng mã thực tế
export PSQL="$TASK_DIR/runtime/usr/lib/postgresql/16/bin/psql"
export DRIVER_PATH="$TASK_DIR/runtime/usr/lib/python3/dist-packages"
export LD_LIBRARY_PATH="$TASK_DIR/runtime/usr/lib/x86_64-linux-gnu"
export DEEPLINGO_IT_PROJECT_REF="sqlcckgdfxyrepqawahn"
export PGAPPNAME="m23c-migration-apply"
```

---

### Bước 1: Kiểm tra trước (Preflight baseline) & 6 mục kiểm tra catalog

#### 1.1. Kiểm tra biến môi trường và project guard
```bash
python3 -c "
import os, sys
dsn = os.environ.get('DEEPLINGO_LEDGER_PG_DSN', '')
ref = os.environ.get('DEEPLINGO_IT_PROJECT_REF', '')
assert ref == 'sqlcckgdfxyrepqawahn', f'Sai project ref: {ref}'
assert ref in dsn, 'DSN không chứa project ref sqlcckgdfxyrepqawahn'
assert ':6543' not in dsn and 'port=6543' not in dsn, 'Cấm dùng transaction pooler (port 6543)'
print('GUARD_CHECK_PASSED')
"
```

#### 1.2. Ghi nhận Baseline đối tượng và trạng thái constraint/RPC hiện tại
Truy vấn trạng thái trên DB dev trước khi thao tác:
```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 -Atc "
SELECT
  -- 1. Hai migration tiền đề M2.3a và M2.3b phải đã có trong ledger
  EXISTS (SELECT 1 FROM supabase_migrations.schema_migrations WHERE version = '20261021130000') AS m23a_in_ledger,
  EXISTS (SELECT 1 FROM supabase_migrations.schema_migrations WHERE version = '20261021140000') AS m23b_in_ledger,
  -- 2. Migration M2.3c chưa được áp dụng
  EXISTS (SELECT 1 FROM supabase_migrations.schema_migrations WHERE version = '20261021150000') AS m23c_in_ledger,
  -- 3. Ràng buộc hiện tại CHƯA chứa 2 mã mới
  EXISTS (
    SELECT 1 FROM pg_constraint c
    JOIN pg_class t ON c.conrelid = t.oid
    WHERE t.relname = 'video_work_intents' AND c.conname = 'video_work_failure_metadata_chk'
      AND pg_get_constraintdef(c.oid) LIKE '%budget_exhausted%'
  ) AS constraint_has_budget_codes,
  -- 4. Hàm hiện tại CHƯA chứa 2 mã mới trong prosrc
  EXISTS (
    SELECT 1 FROM pg_proc p
    JOIN pg_namespace n ON p.pronamespace = n.oid
    WHERE n.nspname = 'v3' AND p.proname = 'record_content_work_failure'
      AND p.prosrc LIKE '%budget_exhausted%'
  ) AS rpc_has_budget_codes,
  -- 5. Hàm record_content_work_failure tồn tại và đúng chữ ký
  (to_regprocedure('v3.record_content_work_failure(uuid, uuid, bigint, text, text, boolean)') IS NOT NULL) AS rpc_exists;
"
```
*Kết quả Baseline chuẩn mong đợi:*
`t|t|f|f|f|t`
- Đã có M2.3a và M2.3b (`t|t`).
- Chưa có M2.3c (`f`).
- Constraint và RPC chưa có mã budget (`f|f`).
- Hàm RPC hiện diện trên dev (`t`).

> [!WARNING]
> Nếu kết quả khác `t|t|f|f|f|t` (ví dụ M2.3c đã có trong ledger, hoặc mã lỗi đã xuất hiện), **DỪNG LẠI NGAY** để đối soát với chủ dự án.

---

### Bước 2: Kịch bản thử migration trong Rollback (Rollback dry-run verification)

Chạy thử nghiệm toàn bộ DDL của migration `20261021150000_ai_budget_failure_codes_m2_3c.sql`, kèm theo các ca kiểm tra ràng buộc và hàm trong một transaction duy nhất rồi hủy bằng `ROLLBACK;`:

```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 << 'EOF'
BEGIN;

-- 1. Áp DDL M2.3c tạm thời trong transaction
\i supabase/migrations/20261021150000_ai_budget_failure_codes_m2_3c.sql

-- 2. Kiểm tra catalog sau DDL
SELECT
  EXISTS (
    SELECT 1 FROM pg_constraint c
    JOIN pg_class t ON c.conrelid = t.oid
    WHERE t.relname = 'video_work_intents' AND c.conname = 'video_work_failure_metadata_chk'
      AND pg_get_constraintdef(c.oid) LIKE '%budget_exhausted%'
      AND pg_get_constraintdef(c.oid) LIKE '%budget_unavailable%'
  ) AS constraint_updated,
  EXISTS (
    SELECT 1 FROM pg_proc p
    JOIN pg_namespace n ON p.pronamespace = n.oid
    WHERE n.nspname = 'v3' AND p.proname = 'record_content_work_failure'
      AND p.prosrc LIKE '%budget_exhausted%'
      AND p.prosrc LIKE '%budget_unavailable%'
  ) AS rpc_updated;

-- 3. Tạo dữ liệu mẫu tạm thời để thử nghiệm
DO $$
DECLARE
  v_video_id uuid := extensions.gen_random_uuid();
  v_intent_id uuid := extensions.gen_random_uuid();
  v_intent_id2 uuid := extensions.gen_random_uuid();
  v_claim_token uuid := extensions.gen_random_uuid();
  v_claim_token2 uuid := extensions.gen_random_uuid();
  v_res text;
  v_caught boolean := false;
BEGIN
  -- Tạo video mẫu
  INSERT INTO v3.videos (id, youtube_video_id, title, channel_title, duration_seconds, processing_status, learning_status)
  VALUES (v_video_id, 'it_m23c_test', 'IT M23c Title', 'IT Channel', 120, 'pending', 'not_started');

  -- Thử nghiệm 3.1: Chèn intent với budget_exhausted (permanent) -> HỢP LỆ
  INSERT INTO v3.video_work_intents (
    id, video_id, stage, generation, state, failure_class, failure_code, last_error_at
  ) VALUES (
    v_intent_id, v_video_id, 'learning_preparation', 1, 'failed', 'permanent', 'budget_exhausted', clock_timestamp()
  );

  -- Thử nghiệm 3.2: Chèn intent với budget_unavailable (transient) -> HỢP LỆ
  INSERT INTO v3.video_work_intents (
    id, video_id, stage, generation, state, failure_class, failure_code, last_error_at
  ) VALUES (
    v_intent_id2, v_video_id, 'learning_preparation', 2, 'pending', 'transient', 'budget_unavailable', clock_timestamp()
  );

  -- Thử nghiệm 3.3: Chèn intent với mã lỗi lạ -> BỊ CHẶN BỞI CONSTRAINT (23514 check_violation)
  v_caught := false;
  BEGIN
    INSERT INTO v3.video_work_intents (
      video_id, stage, generation, state, failure_class, failure_code, last_error_at
    ) VALUES (
      v_video_id, 'learning_preparation', 3, 'failed', 'permanent', 'bogus_code', clock_timestamp()
    );
  EXCEPTION WHEN check_violation THEN
    v_caught := true;
  END;
  IF NOT v_caught THEN
    RAISE EXCEPTION 'Constraint không chặn được mã lỗi lạ!';
  END IF;

  -- Thiết lập intent chạy hợp lệ để gọi RPC
  UPDATE v3.video_work_intents
  SET state = 'running', failure_class = null, failure_code = null, last_error_at = null,
      claim_token = v_claim_token, claim_epoch = 1, lease_expires_at = clock_timestamp() + interval '1 hour'
  WHERE id = v_intent_id;

  -- Thử nghiệm 3.4: Gọi RPC với budget_exhausted (permanent, retry=false) -> THÀNH CÔNG, trả về 'failed'
  v_res := v3.record_content_work_failure(v_intent_id, v_claim_token, 1, 'permanent', 'budget_exhausted', false);
  IF v_res <> 'failed' THEN
    RAISE EXCEPTION 'RPC không trả về failed cho budget_exhausted, nhận: %', v_res;
  END IF;

  -- Thiết lập intent 2 chạy hợp lệ để gọi RPC
  UPDATE v3.video_work_intents
  SET state = 'running', failure_class = null, failure_code = null, last_error_at = null,
      claim_token = v_claim_token2, claim_epoch = 1, lease_expires_at = clock_timestamp() + interval '1 hour'
  WHERE id = v_intent_id2;

  -- Thử nghiệm 3.5: Gọi RPC với budget_unavailable (transient, retry=true) -> THÀNH CÔNG, trả về 'pending' (retry delay 60s)
  v_res := v3.record_content_work_failure(v_intent_id2, v_claim_token2, 1, 'transient', 'budget_unavailable', true);
  IF v_res <> 'pending' THEN
    RAISE EXCEPTION 'RPC không trả về pending cho budget_unavailable, nhận: %', v_res;
  END IF;

  -- Thử nghiệm 3.6: Gọi RPC permanent với explicit_retry = true -> BỊ TỪ CHỐI (lỗi 22023)
  v_caught := false;
  BEGIN
    PERFORM v3.record_content_work_failure(v_intent_id, v_claim_token, 1, 'permanent', 'budget_exhausted', true);
  EXCEPTION WHEN sqlstate '22023' THEN
    v_caught := true;
  END;
  IF NOT v_caught THEN
    RAISE EXCEPTION 'RPC không từ chối permanent kèm explicit_retry=true!';
  END IF;

  -- Thử nghiệm 3.7: Gọi RPC với mã lỗi lạ -> BỊ TỪ CHỐI (lỗi 22023)
  v_caught := false;
  BEGIN
    PERFORM v3.record_content_work_failure(v_intent_id, v_claim_token, 1, 'permanent', 'bogus_code', false);
  EXCEPTION WHEN sqlstate '22023' THEN
    v_caught := true;
  END;
  IF NOT v_caught THEN
    RAISE EXCEPTION 'RPC không từ chối mã lỗi lạ!';
  END IF;

  RAISE NOTICE 'ROLLBACK_VERIFICATION_TESTS_PASSED';
END $$;

-- 4. HỦY BỎ TOÀN BỘ TRANSACTION
ROLLBACK;
EOF
```

#### Xác nhận sau Rollback: DB trở về đúng Baseline mục 1.2
```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 -Atc "
SELECT
  EXISTS (SELECT 1 FROM supabase_migrations.schema_migrations WHERE version = '20261021150000') AS m23c_in_ledger,
  EXISTS (
    SELECT 1 FROM pg_constraint c
    JOIN pg_class t ON c.conrelid = t.oid
    WHERE t.relname = 'video_work_intents' AND c.conname = 'video_work_failure_metadata_chk'
      AND pg_get_constraintdef(c.oid) LIKE '%budget_exhausted%'
  ) AS constraint_has_budget_codes,
  EXISTS (
    SELECT 1 FROM pg_proc p
    JOIN pg_namespace n ON p.pronamespace = n.oid
    WHERE n.nspname = 'v3' AND p.proname = 'record_content_work_failure'
      AND p.prosrc LIKE '%budget_exhausted%'
  ) AS rpc_has_budget_codes;
"
```
*Yêu cầu bắt buộc:* Kết quả phải trả về `f|f|f`.

---

### Bước 3: Áp migration chính thức & Ghi Supabase Migration Ledger

*(Chỉ thực thi khi chủ dự án đã phê duyệt lệnh áp dụng chính thức sau khi Claude hoàn thành kiểm chứng local)*

```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 << 'EOF'
-- Đặt định danh kết nối trong cùng phiên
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

### Bước 4: Bộ kiểm tra sau áp dụng bắt buộc (Post-apply verification)

Sau khi migration đã commit, thực hiện bộ kiểm tra độc lập 4 điểm để nghiệm thu cấu trúc:

```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 -Atc "
-- 1. Bản ghi ledger M2.3c đã tồn tại
SELECT version, name FROM supabase_migrations.schema_migrations
WHERE version = '20261021150000';

-- 2. Ràng buộc video_work_failure_metadata_chk có đủ 14 mã lỗi
SELECT pg_get_constraintdef(c.oid)
FROM pg_constraint c
JOIN pg_class t ON c.conrelid = t.oid
WHERE t.relname = 'video_work_intents' AND c.conname = 'video_work_failure_metadata_chk';

-- 3. Hàm v3.record_content_work_failure có security_invoker = true và prosrc chứa đủ 2 mã mới
SELECT
  p.prosecdef AS is_security_definer,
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
*Tiêu chuẩn nghiệm thu:*
1. Dòng ledger: `20261021150000|ai_budget_failure_codes_m2_3c`.
2. Định nghĩa constraint: Phải chứa đầy đủ chuỗi `'budget_exhausted', 'budget_unavailable'`.
3. Hàm: `is_security_definer = f` (tức `security invoker`), `prosrc_has_new_codes = t`.
4. Quyền thực thi: `f|f|t`.

---

### Bước 5: Kiểm tra tồn dư, Dọn dẹp & Phục hồi sự cố

#### 5.1. Xác nhận tồn dư bằng 0
Kiểm tra đảm bảo không có bản ghi intent rác nào được tạo trong bảng:
```bash
"$PSQL" "$DEEPLINGO_LEDGER_PG_DSN" -v ON_ERROR_STOP=1 -Atc "
SELECT count(*) FROM v3.video_work_intents
WHERE failure_code IN ('budget_exhausted', 'budget_unavailable');
"
```
*Yêu cầu:* Số đếm trả về phải bằng `0`.

#### 5.2. Đối soát khi mất kết nối / phản hồi chưa rõ
- Nếu lệnh `COMMIT` ở Bước 3 bị ngắt kết nối giữa chừng (mạng chập chờn hoặc pooler drop socket):
  1. Kiểm tra qua `psql` với `application_name = 'm23c-migration-audit'`:
  ```sql
  SELECT version, name FROM supabase_migrations.schema_migrations WHERE version = '20261021150000';
  ```
  2. Nếu dòng `20261021150000` đã có: Transaction đã commit thành công. Chuyển sang Bước 4 để kiểm tra sau áp dụng.
  3. Nếu dòng `20261021150000` chưa có: Transaction đã rollback an toàn. Chờ kết nối ổn định và thực hiện lại Bước 3.

---

## 4. Trạng thái chờ và Phân công phối hợp

1. **Antigravity (đã hoàn thành):**
   - Soạn thảo và hoàn thiện đầy đủ tài liệu gói duyệt vận hành M2.3c tại [`docs/runbooks/m2_3c_dev_approval_package.md`](file:///d:/DeepLingo/docs/runbooks/m2_3c_dev_approval_package.md).
   - Xác định rõ baseline, các ca thử nghiệm rollback và điều kiện kiểm tra sau áp dụng.
2. **Claude (đang tiến hành):**
   - Hoàn thiện kiểm chứng local nhánh vùng với các kịch bản worker, `test_prefork` và transport budget failure codes.
3. **Chủ dự án (Gate phê duyệt):**
   - Xem xét báo cáo local của Claude và gói tài liệu này trước khi ban hành lệnh duyệt chạy dev.
4. **Quy định cấm trước khi duyệt:**
   - **CẤM** tự ý áp migration `20261021150000_ai_budget_failure_codes_m2_3c.sql` lên dev.
   - **CẤM** bật `AI_COST_LEDGER_MODE=enforce` trên bất kỳ môi trường nào.
   - Giữ nguyên `AI_COST_LEDGER_MODE=off` và không gọi mô hình AI.
