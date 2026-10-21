# M2.3 — trần chi phí vùng và phiên được thực thi trên server (thiết kế, chờ duyệt)

Đề xuất 2026-10-21. **Chưa duyệt, chưa code.** Thực hiện mục 4.2 của
[M2_VIDEO_STABLE_SPEC](M2_VIDEO_STABLE_SPEC.md): trần chuẩn bị một vùng và trần chi phí phiên được thực thi trên server,
vượt trần thì từ chối có thông báo, không làm lỗi phiên; báo cáo chi phí theo ngày. Tài liệu này không chọn ngưỡng
tiền, không đổi runtime, không gọi AI, không ghi DB.

## 1. Hiện trạng (đọc từ code ngày 2026-10-21)

- **Đo, không chặn.** Mỗi lời gọi OpenAI-compatible ghi một dòng log `llm_usage ... scope=<kind>:<id> at=<UTC>`
  ([openai_compatible.py](../../backend/app/platform/llm/openai_compatible.py) `_log_usage`). Không lưu DB. Phản hồi
  không có `usage` thì **không ghi gì** (chi phí chưa rõ bị bỏ qua, không bị tính). Không có `total_tokens`.
- **Scope có sẵn** ([usage.py](../../backend/app/platform/llm/usage.py)): `region_preparation:<vùng>` (task chuẩn bị vùng),
  `companion:<Library item>` (chỉ `_model_turn` và `_remember`), `lookup:<Library item>` (tra từ).
- **Giới hạn hiện có đều là đếm, không phải tiền:** `REGION_PREPARATION_LIMIT` 20 vùng mới/người học/24 giờ (DB);
  `NEW_VIDEO_IMPORT_LIMIT` 5 video mới/24 giờ (DB); `SlidingWindowLimiter` trong bộ nhớ từng tiến trình
  (`companion_turn` 200/giờ, `lookup` 120/giờ…; mất khi khởi động lại, không chia giữa các instance); companion tối đa
  `MAX_TURNS` lượt mỗi hội thoại; companion realtime giới hạn theo thời gian (`COMPANION_REALTIME_MAX_SESSION_SECONDS`,
  `..._DAILY_SECONDS`, `..._MAX_CONCURRENT`).
- **Định nghĩa đo đã có** ([pilot-measurement](../runbooks/pilot-measurement.md)): phiên = sự kiện luyện của một người
  học trong một video Thư viện, không nghỉ quá 30 phút, tóm tắt kết thúc phiên; chi phí phiên = lời gọi companion và
  tra từ của video đó; chi phí vùng = mọi lời gọi của một lần chuẩn bị vùng, tính một lần mỗi vùng mới. Mục tiêu pilot
  ≤ 0,03 USD mỗi phiên văn bản (chưa phải trần đã chốt).
- **Trần của harness benchmark** (`scripts/content/benchmark_*.py`) chỉ bảo vệ tiến trình benchmark: sổ là file JSON
  một tiến trình, không bảo vệ runtime sản phẩm.

## 2. Mọi đường gọi AI và trần sẽ áp

| Đường gọi | Nơi gọi | Đơn vị chi phí | Scope hôm nay | Trần đề xuất |
|---|---|---|---|---|
| Trích candidate + chọn ngữ pháp (vùng) | task `prepare_video_region` → `CandidateExtractionService`, `GrammarSelectionService` | token LLM | `region_preparation` | **vùng** |
| Enrichment occurrence (vùng) | `LearningObjectEnrichmentService` | token LLM | `region_preparation` | **vùng** |
| Câu hỏi của vùng | `RegionQuestionGenerationService` | token LLM | `region_preparation` | **vùng** |
| Chuẩn bị cả video (20 đoạn đầu) | task `prepare_video_learning_content`, cùng 3 service trên | token LLM | **không có** (`none`) | trần riêng `video_preparation:<video>` cùng cơ chế (đề xuất) |
| Lượt companion văn bản | `CompanionService._model_turn` (gồm `lookup_word` của agent) | token LLM | `companion` | **phiên** |
| Nghe lời người học trong companion | `CompanionService.turn` → `transcriber.transcribe` (model audio OpenAI-compatible) | token LLM audio | **không có**: nằm ngoài `_spent_on_video` | **phiên** (sửa scope) |
| Ghi nhớ cuối hội thoại | `CompanionService._remember` | token LLM | `companion` | **phiên** (nếu hết trần: bỏ qua ghi nhớ, không lỗi) |
| Giọng đọc companion | `AzureSpeechSynthesizer` | ký tự | không đo | ngoài trần token; đề xuất đếm ký tự, chủ dự án quyết định có tính vào phiên không |
| Tra từ (chọn sense, ADR-017) | `WordLookupService` | token LLM | `lookup` | **phiên** |
| Companion realtime (Gemini Live) | `GeminiLiveVoice` | giây audio | không đo token | đã có trần thời gian; đề xuất giữ, quy đổi sau |
| Câu ví dụ / luyện ví dụ | `ExampleSentenceService` | token LLM | không có | ngoài phạm vi M2.3 (ghi nhận) |
| Shadowing / jam (speaking) | `_language_model(SPEAKING_*)`, Azure pronunciation | token LLM / giây | không có | ngoài phạm vi M2.3 (ADR-014; ghi nhận) |
| Sinh bài, chấm tự luận | `learning.py:104`, `assessment.py:44` | token LLM | không có | ngoài phạm vi M2.3 (Ôn nhanh không gọi model) |
| Chép lời Gemini khi nhập video | `GeminiYouTubeTranscriber` (httpx native) | token video | không | đã có ngân sách import theo số video; trần tiền là việc riêng |

## 3. Thiết kế đề xuất

### 3.1 Sổ ngân sách bền trong PostgreSQL (migration mới, cần duyệt)

Sổ của harness là một file của một tiến trình; runtime có nhiều tiến trình API và worker, nên sổ phải ở DB và giữ chỗ
phải là một lệnh nguyên tử.

- `v3.ai_budget_scopes`: `id`, `kind` (`region_preparation` / `video_preparation` / `session`), `scope_key` (id vùng,
  id video, hoặc id phiên ngân sách), `user_id` (chỉ với `session`), `cap_usd` (chụp lúc tạo, không đổi theo cấu hình
  sau đó), `charged_usd`, `reserved_usd`, `exhausted_at`, `created_at`, `updated_at`. Duy nhất theo `(kind, scope_key)`.
- `v3.ai_budget_reservations`: `id`, `scope_id`, `amount_usd`, `created_at`, `expires_at`, `settled_at`,
  `actual_usd` (null = chưa rõ), `outcome`.
- RPC chỉ `service_role`, `security invoker`, `search_path ''`:
  - `reserve_ai_budget(kind, scope_key, user_id, cap_usd, amount_usd, ttl_seconds)` → id giữ chỗ hoặc từ chối
    (`ai_budget_exhausted`); khóa dòng scope, từ chối nếu `charged + reserved + amount > cap`; số tiền phải hữu hạn,
    dương.
  - `settle_ai_budget(reservation_id, actual_usd)` → idempotent; `actual_usd` null hoặc không hợp lệ thì tính **cả
    phần đã giữ**; `actual > amount` thì tính `actual` và ghi cờ để báo (giới hạn khai báo sai).
  - Phần giữ chỗ quá `expires_at` (tiến trình chết, lease mất) được chuyển thành **đã tính** khi có lời gọi tiếp theo
    trên scope hoặc trong một hàm dọn định kỳ, không bao giờ thành 0.
- RLS bật, không policy cho client; dòng `session` là dữ liệu của người học (xóa theo người học, theo chính sách giữ dữ
  liệu); dòng vùng/video là nội dung dùng chung.

### 3.2 Chi phí xấu nhất của một lời gọi

- Đầu vào: chặn trên từ số byte UTF-8 của prompt và system prompt (token ≤ byte), cộng số token audio theo thời lượng
  âm thanh cho lời gọi audio (Gemini 32 token/giây, theo tài liệu Google đã dẫn trong kế hoạch benchmark).
- Đầu ra: `max_tokens` mà chính lời gọi đặt (enrichment 1600, câu hỏi vùng 1600, mặc định 2000). Cần xác nhận
  (bằng tài liệu nhà cung cấp, trước khi chốt) rằng với endpoint OpenAI-compatible của Gemini, `max_tokens` chặn cả
  token suy nghĩ; nếu không, dùng giới hạn output của model như harness.
- Bảng giá theo model trong cấu hình backend (input/output USD mỗi triệu token); model không có giá thì **từ chối gọi**
  (fail closed), giống cổng egress của harness.
- Chi phí thật: `prompt_tokens`, `completion_tokens`, `total_tokens` đều là số nguyên không âm và nhất quán; output =
  total − prompt (gồm suy nghĩ). Thiếu hoặc không nhất quán thì giữ nguyên phần đã giữ (quy tắc đã test ở harness).

### 3.3 Điểm chặn

Một lớp bọc `BudgetedLLMProvider` trong `app/platform/llm` cài đặt cùng port `LLMProvider`, được wiring bọc quanh mọi
provider của các đường có trần. Nó đọc **ngữ cảnh ngân sách** từ một `ContextVar` (cùng kiểu `usage_scope`):

1. Không có ngữ cảnh ngân sách → gọi như cũ (đường ngoài phạm vi), vẫn ghi `llm_usage`.
2. Có ngữ cảnh → `reserve_ai_budget` với chi phí xấu nhất → gọi → `settle_ai_budget` với chi phí thật → trả kết quả.
3. Bị từ chối → ném `AIBudgetExhausted` (lỗi có kiểu, **không** để rơi vào `unknown_failure`: bài học A26).
4. Lỗi mạng/hết giờ sau khi đã giữ → settle với chi phí chưa rõ (tính cả phần giữ) rồi ném lại lỗi như cũ.

Đặt ngữ cảnh: task vùng (đã có `usage_scope`) và task chuẩn bị video đặt `budget_scope(kind, key, cap)`;
`CompanionService.turn`, `finish` và `WordLookupService` đặt ngữ cảnh phiên **bao cả lời gọi nghe lời người học** (sửa luôn
lỗ hổng scope ở mục 2).

### 3.4 Khóa của "phiên" khi thực thi

Phiên đo hiện được dựng lại từ nhật ký luyện sau sự việc. Để chặn lúc chạy, server mở hoặc nối một **phiên ngân sách**
theo `(user_id, library_item_id)`: dùng lại phiên đang mở nếu lần dùng AI cuối cách dưới 30 phút và chưa có tóm tắt
phiên, ngược lại mở phiên mới (RPC `open_or_continue_ai_session`). Quy tắc 30 phút khớp định nghĩa đo, nên báo cáo
và thực thi nói về cùng một phiên. Companion không gắn video (`library_item_id` null) dùng khóa `(user_id, none)`.

### 3.5 Hành vi khi hết ngân sách (không làm lỗi phiên)

| Đường | Hành vi đề xuất |
|---|---|
| Chuẩn bị vùng | dừng gọi thêm; nếu đã có occurrence dùng được → vùng `ready` một phần (`partial_preparation` như hiện có); nếu chưa có → vùng `failed` với mã có kiểu `budget_exhausted`, **không retry tự động** (không đốt thêm claim); web hiện "Phần này dài quá để chuẩn bị, hãy chọn phần ngắn hơn". Cần ánh xạ mới trong `classify_content_failure`. |
| Chuẩn bị cả video | như trên ở mức video (`learning_status` failed/partial với mã có kiểu). |
| Lượt companion | không gọi model; trả lượt kết thúc hợp lệ do server soạn sẵn ("Hôm nay mình dừng ở đây nhé…"), `finished = true`, không 5xx; bỏ qua ghi nhớ cuối hội thoại. |
| Tra từ | trả mã có kiểu (`session_ai_budget_exhausted`, HTTP 429) kèm thông báo. Đề xuất thêm: trả các sense từ điển mà không chọn bằng AI (ADR-017) — **chưa kiểm tra** đường tra từ có hỗ trợ được không; xác minh khi code. |

### 3.6 Đồng thời, retry, thiếu token

- **Đồng thời:** hai tab hay hai worker cùng scope bị tuần tự hóa bởi khóa dòng trong `reserve_ai_budget`; phần
  đang giữ của request khác được tính trước khi cho thêm (như sổ harness, nhưng ở DB).
- **Retry:** mỗi lần gửi HTTP (kể cả retry của service, lượt companion người học bấm lại sau lỗi provider, claim mới sau
  khi mất lease) giữ chỗ riêng. Phần giữ của lần chết được tính đủ khi hết hạn, nên retry không làm sổ thấp hơn thực tế.
- **Thiếu token:** giữ nguyên phần đã giữ, ghi `actual_usd = null`; báo cáo đếm riêng số lời gọi chưa rõ chi phí.
- **Giới hạn khai báo sai** (chi phí thật > phần giữ): tính đúng số thật, đánh dấu để báo; không chặn ngay (khác harness)
  nhưng cảnh báo vận hành.

### 3.7 Báo cáo chi phí theo ngày

Sổ DB là nguồn cho các đường có trần (tổng `charged_usd` theo ngày, kind, model), thay cho việc dò log; log `llm_usage`
giữ cho đường ngoài phạm vi. Đối chiếu ±10% với số liệu nhà cung cấp theo spec M2.

## 4. Tái sử dụng từ harness và phần mới cho runtime

| Từ harness benchmark (giữ nguyên quy tắc, đã có test) | Mới cho runtime |
|---|---|
| giữ chỗ theo chi phí xấu nhất trước khi gửi; tính cả request đang chạy | sổ ở PostgreSQL, RPC nguyên tử, nhiều tiến trình |
| chi phí thật = total − prompt; usage thiếu/không nhất quán → giữ cả phần đã giữ | chặn trên đầu vào theo byte prompt / thời lượng audio; output theo `max_tokens` của từng lời gọi |
| từ chối số không hữu hạn/không dương; model không có giá → từ chối | bảng giá trong cấu hình backend, không truyền từ client |
| phần giữ của tiến trình chết được tính đủ | hết hạn theo thời gian (TTL), không theo file |
| mô tả lỗi an toàn (loại, mã, vị trí; không nội dung) | lỗi có kiểu `AIBudgetExhausted` và ánh xạ phân loại lỗi content |

Không tái sử dụng: cổng egress `httpx` (công cụ benchmark, không phải runtime); sổ file JSON.

## 5. Test offline (trước khi code, theo thứ tự)

1. Quy tắc giá: chi phí thật, usage thiếu/không nhất quán, NaN/âm, model không có giá.
2. `BudgetedLLMProvider` với sổ giả: giữ trước khi gọi; từ chối thì không gọi; lỗi mạng tính cả phần giữ; không có
   ngữ cảnh thì đi thẳng.
3. Đồng thời: hai luồng cùng scope không vượt trần (sổ giả có khóa); phần đang giữ được tính.
4. Chuẩn bị vùng hết trần: vùng `ready` một phần hoặc `failed` `budget_exhausted`, không retry, không `unknown_failure`.
5. Companion hết trần: lượt kết thúc hợp lệ, không 5xx, không gọi model, bỏ qua ghi nhớ; lời gọi nghe lời người học
   nằm trong scope phiên.
6. Tra từ hết trần: 429 có kiểu, nghĩa từ điển vẫn trả.
7. Phiên ngân sách: nối trong 30 phút, mở mới sau 30 phút hoặc sau tóm tắt.
8. Kiểm tra tĩnh migration: `security invoker`, `search_path ''`, quyền chỉ `service_role`, khóa dòng trước khi so trần.
9. Sau khi duyệt áp migration: kiểm chứng trong transaction rollback trên dev (như A26), rồi mới chạy thật.

## 6. Cần chủ dự án quyết định trước khi code

1. **Ngưỡng tiền:** trần một vùng, trần một phiên (pilot đặt mục tiêu ≤ 0,03 USD/phiên văn bản), có trần chuẩn bị cả
   video riêng không. Số liệu tham khảo đã đo: vùng 2 phút cuối video 58,6 phút 0,058 USD; chuẩn bị video (20 đoạn đầu)
   0,05 USD.
2. **Phạm vi phiên:** có tính giọng đọc Azure (ký tự), companion realtime (giây) và speaking vào trần phiên không.
3. **Trần theo người học theo ngày** (ngoài trần phiên) có cần ở M2.3 không.
4. **Câu chữ** khi hết trần (vùng, companion, tra từ) và có cho người học biết số còn lại không.
5. Duyệt **migration** của mục 3.1 (tên lát, môi trường áp).

## 7. Không thuộc bước này

Không chọn ngưỡng, không đổi runtime hay cấu hình, không gọi AI, không ghi DB, không migration. Video dev lỗi ngày
2026-10-15, C-dev và việc triển khai A26 là việc riêng (điều kiện phát hành của M2.2).
