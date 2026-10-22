# Gói Chạy Thử Nhỏ `AI_COST_LEDGER_MODE=record` Trên Dev (`sqlcckgdfxyrepqawahn`)

> **Trạng thái:** Đã chuẩn bị và kiểm chứng offline (`pytest` + `python -I` dry-run). **Chưa bật cờ trên dev, chưa gọi AI, chưa ghi DB dev.** Chỉ thực thi bước `--execute` sau khi có phê duyệt của Owner.

---

## 1. Thông tin định danh & phạm vi chạy

| Hạng mục | Giá trị cố định |
| :--- | :--- |
| **Môi trường đích** | Development (`sqlcckgdfxyrepqawahn.supabase.co`) |
| **Nhánh / Commit chạy** | `refactor/modular-architecture` (`4f67f96` / bản sửa schema/cleanup mới) |
| **Chế độ sổ cái (chỉ đặt trong tiến trình chạy thử)** | `AI_COST_LEDGER_MODE=record` (M2.3b — ghi nhận qua `SupabaseAICostLedger` / PostgREST, `scope_id IS NULL`, không khóa/chặn theo ngân sách DB) |
| **Harness thực thi** | [`backend/scripts/platform/smoke_ai_cost_record_dev.py`](../../backend/scripts/platform/smoke_ai_cost_record_dev.py) (tái sử dụng `EgressGate`, `BudgetLedger`, `Pricing`, `recording_classifier`, `log_to_file` từ [`benchmark_phase_b.py`](../../backend/scripts/content/benchmark_phase_b.py) và [`benchmark_long_video.py`](../../backend/scripts/content/benchmark_long_video.py)) |
| **Kênh gọi Ledger** | PostgREST RPC (`v3.reserve_ai_budget`, `v3.settle_ai_budget`), bảng `v3.ai_cost_calls` và view `v3.ai_cost_call_charges` qua `SupabaseAICostLedger(supabase_service)` |
| **Kênh gọi AI** | `OpenAICompatibleLLMProvider` $\rightarrow$ `RecordingHttpxClient` (`BudgetedTransport`) $\rightarrow$ `BoundedEgressGate` $\rightarrow$ `https://generativelanguage.googleapis.com/v1beta/openai/chat/completions` |

---

## 2. Model và bảng giá đã xác minh

- **Provider:** `gemini` (`AI_PROVIDER=gemini`, `AI_PROVIDER_MODE=openai_compatible`, `AI_STRUCTURED_OUTPUT_MODE=json_schema`)
- **Model chuẩn bị nội dung:** `gemini-3.5-flash-lite` (`AI_EXTRACTION_MODEL=gemini-3.5-flash-lite`)
- **Phiên bản bảng giá (`price_version`):** `gemini-2026-10-20`
- **Chuỗi cấu hình `AI_COST_PRICES` (được kiểm tra qua `parse_price_table` trước khi chạy):**

```json
{
  "price_version": "gemini-2026-10-20",
  "models": {
    "gemini-3.5-flash-lite": {
      "input_usd_per_million": 0.30,
      "output_usd_per_million": 2.50,
      "max_input_tokens": 32000,
      "max_output_tokens": 65536
    }
  }
}
```

- **Đơn giá & mức giữ chỗ (`reservation_usd`):**
  - Input: `$0.30 / 1,000,000` tokens (`max_input_tokens = 32,000` $\rightarrow$ trần input `$0.009600` USD/request).
  - Output (gồm cả `reasoning_tokens` tính qua `total_tokens - prompt_tokens`): `$2.50 / 1,000,000` tokens (`max_output_tokens = 65,536`).
  - **Giữ chỗ trên PostgREST (`BudgetedTransport.reservation_usd`):**
    - Bước Extraction & Grammar Selection (`max_tokens = 2000`):
      $$\text{reserved\_usd} = \frac{32000 \times 0.30 + 2000 \times 2.50}{10^6} = \$0.014600\text{ USD}$$
    - Bước Enrichment & Region Questions (`max_tokens = 1600`):
      $$\text{reserved\_usd} = \frac{32000 \times 0.30 + 1600 \times 2.50}{10^6} = \$0.013600\text{ USD}$$
  - **Giữ chỗ tại cổng `BoundedEgressGate` local (`Pricing.worst_case_usd` theo trần 65,536 output tokens):**
    $$\text{worst\_case\_usd} = \frac{32000 \times 0.30 + 65536 \times 2.50}{10^6} = \$0.173440\text{ USD/request}$$

---

## 3. Tác vụ chuẩn bị vùng cụ thể (1-segment study region)

Để chứng minh đường ghi chi phí thật từ đầu đến cuối với chi phí tối thiểu, gói chạy thử **không import video mới**, **không chạy transcription (`process_prepared_video_v3`)** và **không chạy chuẩn bị toàn video (`prepare_video_learning_content` 25 câu)**.

1. **Video mục tiêu (đã có sẵn transcript trong catalog dev):**
   - YouTube URL: `https://www.youtube.com/watch?v=B-yFC4n6nfA` (`external_video_id = B-yFC4n6nfA`, `video_id = 15416843-c22f-4951-a193-f12506e26522`).
   - Tài khoản test learner: `883f936e-d302-479e-a0f1-38613b0a1b23`.
2. **Cách chọn vùng 1 câu (`choose_single_uncovered_segment`):**
   - Đọc danh sách `v3.transcript_segments` của transcript gốc, các vùng đã có trong `v3.video_region_preparations` (cùng `transcript_id`, `support_language_code`, `preparation_version`), và danh sách `transcript_segment_id` đã có trong `v3.learning_objects`.
   - Chọn **1 segment duy nhất (`start_segment_id == end_segment_id`)** đầu tiên có độ dài văn bản $\ge 20$ ký tự thỏa mãn đồng thời:
     1. Không nằm trong `covered_sequences` của bất kỳ vùng `ready`/`no_content` hoàn chỉnh nào (đảm bảo `RegionPreparationService` thực sự gọi AI trích xuất ứng viên trên câu này),
     2. Chưa có `LearningObject` nào gắn với `segment_id` đó (đảm bảo bước enrichment chỉ làm giàu đúng các ứng viên vừa trích xuất trong lượt chạy này),
     3. Chưa có dòng `v3.video_region_preparations` nào có `(start_segment_id, end_segment_id) == (segment_id, segment_id)`.
3. **Chuỗi gọi trong tiến trình:**
   - Đảm bảo test learner có `learner_videos` cho video `B-yFC4n6nfA` (tái sử dụng nếu đã có; nếu chưa có thì gắn vào Library và xác nhận `0` work intent được sinh ra).
   - Gọi `VideoWorkspaceService.save_region(CurrentUser(id=learner_id), library_item_id, StudyRegionRequest(start_segment_id=seg_id, end_segment_id=seg_id))` với `dispatch._publish` được chặn trong bộ nhớ để thu `intent_id` của stage `region_preparation`, đồng thời ghi nhận `practice_event_ids` (`region_opened`) vào manifest.
   - Gọi trực tiếp `tasks.prepare_video_region.run(str(intent.id))` (đi qua đúng `with usage_scope("region_preparation", claim.region_preparation_id), ledger_scope("region_preparation", claim.region_preparation_id):`).

---

## 4. Chi phí dự kiến & cách giới hạn số lần gọi

### 4.1. Phân rã số lần gọi AI cho 1 câu (`AI_PREPARATION_MAX_CANDIDATES_PER_SEGMENT=1`, `AI_EXTRACTION_MAX_RETRIES=0`)

| Bước trong `RegionPreparationService.prepare_claimed` | Số lần gọi HTTP tới Gemini | `max_tokens` | Giữ chỗ PostgREST (`reserved_usd`) | Chi phí thực tế ước tính (`actual_usd`) |
| :--- | :---: | :---: | :---: | :---: |
| 1. Trích xuất từ vựng (`CandidateExtractionService`) | 1 | `2000` | `$0.014600` | `$0.0005 – $0.0025` |
| 2. Chọn điểm ngữ pháp (`GrammarSelectionService`) | 0 – 1 | `2000` | `$0.0000 – $0.014600` | `$0.0000 – $0.0025` |
| 3. Làm giàu `LearningObject` (`LearningObjectEnrichmentService`, tối đa 1 từ vựng + 0..3 ngữ pháp) | 1 – 4 | `1600` | `$0.013600 – $0.054400` | `$0.0006 – $0.0080` |
| 4. Sinh câu hỏi đọc hiểu vùng (`RegionQuestionGenerationService`) | 1 | `1600` | `$0.013600` | `$0.0005 – $0.0020` |
| **Tổng cộng 1 lượt chạy thử** | **2 – 7 cuộc gọi** (thường **3 – 5**) | — | **`$0.028200 – $0.097200` USD** | **`$0.0015 – $0.0150` USD** |

### 4.2. Cơ chế khóa cứng số lần gọi và ngân sách

1. **Giới hạn cấu hình ứng dụng trong tiến trình (`_apply_record_trial_environment`):**
   - `AI_PREPARATION_MAX_CANDIDATES_PER_SEGMENT=1` (tối đa 1 ứng viên từ vựng trên segment).
   - `AI_EXTRACTION_MAX_RETRIES=0` (không retry cấp ứng dụng; `claim is not None` cũng khóa `max_retries=0`, và `OpenAI(..., max_retries=0)` khóa retry cấp SDK).
2. **Giới hạn cứng tại transport (`BoundedEgressGate` trong `smoke_ai_cost_record_dev.py`):**
   - Gắn trực tiếp lên `httpx.HTTPTransport.handle_request` và chặn toàn bộ `requests.adapters.HTTPAdapter.send`.
   - Chỉ cho phép:
     - `sqlcckgdfxyrepqawahn.supabase.co` (PostgREST — đi qua không tốn ngân sách AI và không tăng bộ đếm `ai_requests`).
     - `generativelanguage.googleapis.com` tại `/v1beta/openai/chat/completions` với đúng model `gemini-3.5-flash-lite`.
   - **Trần số lần gọi cứng (`--max-ai-requests 7`):** Trước khi gửi bất kỳ request nào tới `generativelanguage.googleapis.com`, nếu `gate.ai_requests >= 7`, cổng chặn ngay lập tức (không gửi qua mạng) và ném `BudgetExhausted`.
   - **Trần giữ chỗ an toàn local (`--cap-usd 1.25`):** Mỗi request tới Gemini phải giữ chỗ `$0.173440` USD trong `BudgetLedger` local trước khi gửi ($7 \times \$0.173440 = \$1.214080 \le \$1.25$).
   - > [!IMPORTANT]
     > **Lưu ý về trần ngân sách:** `--cap-usd 1.25` là **trần giữ chỗ an toàn cục bộ (local worst-case reservation cap)** của cổng `BoundedEgressGate` trong tiến trình harness để bảo đảm tiến trình không bao giờ gửi quá 7 request với kịch bản token tối đa. Đây **không phải là cam kết từ nhà cung cấp Google** rằng hóa đơn chắc chắn không vượt $1.25 dưới mọi điều kiện; hóa đơn thanh toán thực tế của nhà cung cấp được xác định dựa trên lượng token thực tế tiêu thụ trong phản hồi (dự kiến chỉ từ `$0.0015` đến `$0.0150` USD).
3. **Cô lập tiến trình (`dispatch._publish` + preflight isolation):**
   - `dispatch._publish` chỉ ghi nhận intent vào mảng trong bộ nhớ, không đẩy lên Redis/Celery.

---

## 5. Điều kiện dừng (Stop Conditions)

Bất kỳ điều kiện nào dưới đây xảy ra đều làm tiến trình dừng ngay lập tức và đánh dấu thất bại (`passed = false` hoặc `SystemExit` trước khi ghi):

1. **Dừng ở Preflight (chưa ghi DB, chưa gọi AI):**
   - `ENVIRONMENT != "development"` hoặc `database_host != "sqlcckgdfxyrepqawahn.supabase.co"` hoặc `AI_COST_LEDGER_MODE != "record"`.
   - Thiếu `--confirm-isolated` hoặc `--execute`.
   - `v3.video_work_intents` có bất kỳ dòng nào đang mở (`state NOT IN ('completed', 'failed')`).
   - `v3.video_work_intents` có bất kỳ dòng nào có `updated_at` trong vòng 60 phút gần nhất (dấu hiệu có worker/Beat đang hoạt động).
   - View `v3.ai_cost_call_charges` không đọc được qua PostgREST.
   - Video `B-yFC4n6nfA` không tồn tại hoặc `processing_status` không thuộc `{'transcript_ready', 'learning_objects_ready'}`.
   - Không tìm được segment đơn lẻ chưa được phủ và chưa có `LearningObject`.
2. **Dừng trong khi thực thi (`run_record_trial`):**
   - Bước `ensure_library_item` phát sinh bất kỳ work intent nào.
   - Bước `region_admission` không sinh đúng 1 intent `region_preparation`.
   - Bước `region_preparation` trả `status` là `not_claimed` hoặc `stale_claim` (mất cô lập worker) hoặc `failed` / `retry_scheduled`.
   - Số request AI vượt `max_ai_requests` (`7`) hoặc vượt `cap_usd` (`$1.25` USD) hoặc gọi sang host/model ngoài danh sách cho phép (`EgressRefused`).
   - Cuối lượt chạy còn bất kỳ intent nào mở trên video (`cost_cap_holds = false`).
3. **Dừng ở bước Đối soát (`reconcile_ledger`):**
   - Xuất hiện bất kỳ dòng cảnh báo nào trong `backend.log`:
     - `ai_cost_unrecorded`
     - `ai_cost_ledger_unavailable`
     - `ai_cost_ledger_busy`
     - `ai_cost_record_reserve_unconfirmed`
     - `ai_cost_settle_unconfirmed`
     - `ai_cost_reserve_failed` / `ai_cost_reserve_unconfirmed`
   - Bất kỳ dòng `ai_cost_recorded` nào có `outcome != 200`, `reserve != reserved`, `settle != settled`, `bound_violation != False`, hoặc `actual_usd <= 0`.
   - Tập `call_id` trong log `ai_cost_recorded` không khớp 1–1 với tập `id` trong `v3.ai_cost_call_charges` và `v3.ai_cost_calls` của `work_key = region_preparation_id`.
   - Bất kỳ dòng nào trong view `v3.ai_cost_call_charges` có `scope_id IS NOT NULL`, `charge_basis != 'settled'`, `bound_violation = true`, `actual_usd IS NULL`, hoặc `charged_usd != actual_usd`.
   - Bất kỳ dòng nào trong bảng `v3.ai_cost_calls` có `state != 'settled'`, `http_status != 200`, `settle_conflict = true`, hoặc token counts không hợp lệ.
   - Tổng token (`prompt_tokens`, `output_tokens`) trong bảng `v3.ai_cost_calls` không khớp với tổng token trong các dòng log `llm_usage` có `scope=region_preparation:<region_preparation_id>`.
   - Tổng `charged_usd` trên `v3.ai_cost_call_charges` lệch quá `1e-6` USD so với `BudgetLedger.charged_usd` local.

---

## 6. Quy trình thực thi, đối soát Log ↔ Ledger và Cleanup

### Bước 6.1. Kiểm tra Dry-Run (Offline, 0 DB, 0 AI)

```powershell
Set-Location d:\DeepLingo\backend
python -I scripts/platform/smoke_ai_cost_record_dev.py run `
  --out "$env:TEMP\m23b_record_trial"
```

Kết quả mong đợi: in đơn giá giữ chỗ (`0.17344 USD/request` local, `0.01360-0.01460 USD/request` PostgREST), `dry run: nothing written, no request sent`, mã thoát `0`, không tạo thư mục `--out`.

### Bước 6.2. Chạy thử thật trên Dev (Chỉ chạy khi có phê duyệt của Owner)

```powershell
Set-Location d:\DeepLingo\backend
$OutDir = "$env:TEMP\m23b_record_trial_$(Get-Date -Format 'yyyyMMddTHHmmssZ')"
python scripts/platform/smoke_ai_cost_record_dev.py run `
  --out $OutDir `
  --video-url "https://www.youtube.com/watch?v=B-yFC4n6nfA" `
  --learner-id "883f936e-d302-479e-a0f1-38613b0a1b23" `
  --expected-database-host "sqlcckgdfxyrepqawahn.supabase.co" `
  --cap-usd 1.25 `
  --max-ai-requests 7 `
  --confirm-isolated `
  --execute
```

Tập tin sinh ra ngoài repo tại `$OutDir`:
- `manifest.json`: lưu `video_id`, `transcript_id`, `segment_id`, `library_item_id`, `created_library_item`, `previous_workspace`, `pre_existing_region_preparation_ids`, `region_preparation_ids`, `work_intent_ids`, `practice_event_ids`, và `call_ids`.
- `backend.log`: toàn bộ log `Content claim`, `llm_usage`, `ai_cost_recorded`, `Region preparation outcome` (không ghi log URL của `httpx`).
- `ledger.json`: sổ cái `BudgetLedger` local của cổng `BoundedEgressGate`.
- `result.json`: `passed` chỉ là `true` khi hạn mức được giữ, đối soát khớp, mọi stage đúng thời hạn, **và** không có `reconciliation_required` (nếu có, `result.json` ghi lý do và mã thoát khác 0). Kết quả từng stage (`ensure_library_item`, `region_admission`, `region_preparation`, `ledger_reconciliation`), số cuộc gọi AI, tổng chi phí và báo cáo đối soát 1–1.

### Bước 6.3. Truy vấn SQL đối soát độc lập (Ghép View `v3.ai_cost_call_charges` và Bảng `v3.ai_cost_calls`)

Có thể kiểm tra trực tiếp các dòng ledger vừa ghi cho `region_preparation_id` trong `$OutDir\manifest.json`:

```sql
SELECT
    v.id,
    v.kind,
    v.work_key,
    v.scope_id,
    v.provider,
    v.model,
    v.price_version,
    t.state,
    v.charge_basis,
    v.reserved_usd,
    v.actual_usd,
    v.charged_usd,
    v.bound_violation,
    t.settle_conflict,
    t.http_status,
    t.prompt_tokens,
    t.output_tokens,
    t.total_tokens,
    (v.requested_at AT TIME ZONE 'UTC') AS requested_at_utc,
    (t.closed_at AT TIME ZONE 'UTC') AS closed_at_utc
FROM v3.ai_cost_call_charges v
JOIN v3.ai_cost_calls t ON t.id = v.id
WHERE v.kind = 'region_preparation'
  AND v.work_key = '<region_preparation_id>'::uuid
ORDER BY v.requested_at;
```

Kỳ vọng:
- Số dòng bằng đúng `call_count` trong `result.json` (2..7 dòng).
- View `v`: `scope_id IS NULL`, `charge_basis = 'settled'`, `actual_usd IS NOT NULL`, `charged_usd = actual_usd <= reserved_usd`, `bound_violation = false`.
- Bảng `t`: `state = 'settled'`, `settle_conflict = false`, `http_status = 200`, `total_tokens = prompt_tokens + output_tokens`.

### Bước 6.4. Dọn dẹp (`cleanup`) và xác nhận tồn dư bằng 0

```powershell
Set-Location d:\DeepLingo\backend
python scripts/platform/smoke_ai_cost_record_dev.py cleanup `
  --out $OutDir `
  --learner-id "883f936e-d302-479e-a0f1-38613b0a1b23"
```

Trước mọi lần ghi, lượt chạy chụp **mốc trạng thái trước** (`snapshot` trong `manifest.json`): vùng, yêu cầu của learner, work intent, practice event của Library item, và Library item có sẵn hay không. Mốc này được đọc trước khi có bất kỳ ghi nào.

Lượt chạy ghi thêm `expected_region` ngay sau admission: id vùng và toàn bộ danh tính (`transcript_id`, `start_segment_id`, `end_segment_id`, `support_language_code`, `preparation_version`).

Quy tắc nhận diện (dùng cho cả đối soát cuối lượt và `cleanup`):
- Chỉ dòng **mới so với mốc** mới có thể là của lượt thử.
- Có `expected_region`: chỉ vùng đó được phép là mới; danh tính phải khớp đúng; mọi vùng mới khác (kể cả cùng segment, khác ngôn ngữ hay phiên bản) làm từ chối.
- Không có `expected_region` (mất phản hồi, chưa biết vùng): một vùng mới chỉ được coi là của lượt thử khi **tự chứng minh**: đúng `expected_bounds` đã ghi trước mọi lần ghi **và** có yêu cầu của learner thử nghiệm; và phải đúng một vùng như vậy. Không suy quyền sở hữu từ "chỉ có một vùng mới cùng segment".
- Vùng của intent được admission lấy từ **liên kết trong database** (`video_work_intents.region_preparation_id` đọc qua trạng thái trước/sau), không từ thuộc tính của intent trả về (`VideoWorkIntent` không có trường này). Intent không có vùng liên kết thì dừng lượt, ghi lỗi ngoài stage (`result.error_outside_stage`), và `passed` là `false`. Lỗi ngoài mọi stage không bao giờ bị nuốt im lặng.
- Work intent và yêu cầu mới phải gắn vào vùng của lượt thử; practice event mới phải cùng segment và không vượt số lượt admission.
- Bất kỳ dòng nào không chứng minh được thì **dừng, không xóa, không hủy**, và ghi lý do vào `manifest.reconciliation_required`.
- Danh tính đã chứng minh được (`manifest.verified_identity`) được **lưu vào manifest trước mọi thao tác ghi**; nếu lưu thất bại thì không ghi DB. Khi cleanup chạy lại sau lỗi giữa chừng, nó đối chiếu các dòng hiện có với danh tính đã lưu và không chứng minh lại, vì request đã chứng minh vùng có thể đã bị xóa; dòng mới nằm ngoài danh tính đã lưu làm từ chối.

Hành vi của `cleanup`:
1. **Kiểm tra trước khi ghi:** đọc lại trạng thái, nhận diện theo quy tắc trên. Không có mốc, hoặc không chứng minh được dòng nào, thì dừng ngay với lý do; không xóa hay hủy gì.
2. **Hủy công việc đang mở của lượt thử** (không gọi AI): với mỗi intent đang `pending`/`dispatched`/`running` của lượt thử: đặt `state = failed`, `failure_class = permanent`, `failure_code = configuration_error`, `last_error_at`, xóa claim và lease, `next_retry_at = null`. Bước này phải đổi đúng một dòng; nếu không, dừng và báo id.
3. **Đánh dấu vùng của lượt thử là `failed`** (`failure_code = preparation_failed`, `retryable = false`) khi vùng còn `pending`/`processing`; đúng một dòng, nếu không thì dừng và báo id. Vùng là nội dung dùng chung nên không bị xóa.
4. **Đọc lại:** mọi intent và vùng của lượt thử phải ở trạng thái kết thúc; nếu còn mở thì dừng và báo "DO NOT reconnect worker or Beat!".
5. **Xóa đúng dữ liệu của lượt thử:** practice event `region_opened` và yêu cầu chuẩn bị của learner đối với các vùng đã nhận diện; các dòng `v3.ai_cost_calls` có `work_key` là vùng đã nhận diện. Không xóa gì khác.
6. **Library item:** nếu manifest ghi lượt chạy tạo ra nó **và** mốc xác nhận nó chưa tồn tại trước lượt chạy, xóa `v3.learner_videos` đó; nếu không, khôi phục `v3.learner_video_workspaces` về `previous_workspace`. Nếu manifest nói Library item do lượt chạy tạo ra nhưng mốc cho thấy nó đã có từ trước, cleanup từ chối trước mọi ghi.
7. **Xác minh cuối:** mọi dòng của lượt thử đã mất hoặc kết thúc; **mọi dòng có trong mốc vẫn còn** (intent, vùng, yêu cầu, practice event cũ). Nếu một dòng cũ mất, cleanup báo lỗi.

Cleanup chạy lặp lại an toàn: lần sau không tìm thấy gì mới để xóa và không thay đổi dữ liệu. Nếu một bước giữa chừng lỗi, lỗi được nêu rõ kèm id; chạy lại sẽ hoàn tất phần còn lại.

Giữ nguyên toàn bộ nội dung dùng chung (`videos`, `video_transcripts`, `transcript_segments`, `concepts`, `learning_objects`, `video_region_preparations`, `video_region_questions`) theo đúng hiến pháp dữ liệu, kể cả vùng của lượt thử (chỉ chuyển sang `failed`).
