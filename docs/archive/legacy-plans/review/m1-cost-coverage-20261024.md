# M1 cost coverage: đối chiếu đường gọi AI/speech với cơ chế bảo vệ hiện có — 2026-10-24

Phạm vi: đối chiếu [bảng dependency của handoff](m1-content-quality-handoff.md) (commit `9a762d8`) với code đang có.
Không gọi AI, không đổi cấu hình live, không đổi code sản phẩm, không mở framework ngân sách mới.
Nguồn: đọc code và handoff tại HEAD `9a762d8` (working tree sạch cho các file đã đọc). Không có số USD nào trong file này là đã xác nhận bằng
receipt runtime.

## Kết luận

1. **Chỉ một đường được ghi chi phí thật, và chỉ trong worker chuẩn bị nội dung.** Đó là LLM của worker video/vùng khi
   `AI_COST_LEDGER_MODE=enforce`, qua `ledger_scope` và transport ghi chi phí. Trần USD là
   `AI_BUDGET_REGION_CAP_USD` và `AI_BUDGET_VIDEO_CAP_USD` (mặc định 0,10 mỗi scope).
2. **Các đường còn lại không có trần USD:** Companion (text, STT, TTS), Shadowing (Azure pronunciation), Jam/Coach, và
   API gọi LLM ngoài worker. Với các request ngoài `ledger_scope`, transport đi thẳng tới provider, kể cả khi `enforce`.
   Đây là chính sách có chủ ý và được test khóa lại (`tests/platform/test_ai_cost_enforcement.py:171`), không phải lỗi
   tình cờ.
3. **Hai đường nằm trong worker chuẩn bị nhưng không đi qua transport ghi chi phí:** phiên âm YouTube
   (`GeminiYouTubeTranscriber`) và Azure. Phiên âm dùng `httpx.Client` riêng.
4. **Gate của harness enforce không phải limiter của API/worker/speech**, như bạn đã nêu; nó chỉ chạy trong harness.
5. Vì vậy **chưa có lượt EN/ZH nào đủ điều kiện chạy** mà không có phê duyệt riêng cho các mục ở phần "Phê duyệt cần
   thiết" bên dưới. Phần còn lại độc lập được ghi ở phần "Đã đối chiếu, không cần đổi".

## Ma trận đường

| Đường | Wiring (file:dòng) | Cơ chế ngân sách hiện có | Giới hạn cụ thể | Trạng thái |
|---|---|---|---|---|
| Worker video (import, transcript) | `app/modules/content/worker/tasks.py:133` (`ledger_scope("video_preparation")`) | scope có trần, nhưng phiên âm không đi qua transport ghi chi phí | scope chỉ áp cho request đi qua client đã ghi; phiên âm thì không | **Thiếu** (xem mục 3a) |
| Worker vùng (LLM câu hỏi/enrichment) | `tasks.py:173`; `app/platform/llm/openai_compatible.py:114-131` | `build_recording_client` → `BudgetedTransport` trong scope | trần `AI_BUDGET_REGION_CAP_USD` (mặc định 0,10); reservation theo `max_tokens`; `max_retries=0` | **Bảo vệ** khi `enforce`; chỉ ghi nhận khi `record` |
| Companion text (model turn, lookup) | `app/bootstrap/wiring/speaking.py:348`; `companion.py` (`MODEL_ATTEMPTS = 2`) | LLM qua `OpenAICompatibleLLMProvider`, nhưng ngoài scope | retry bound 2 attempt mỗi phase; không có trần USD | **Thiếu trần USD** (mục 3b) |
| Companion/Jam STT | `speaking.py:348`, `speaking.py:213` (`audio_model` = LLM provider); `companion.py:242` | cùng đường LLM ngoài scope | không có trần USD | **Thiếu trần USD** (mục 3b) |
| Companion TTS | `app/modules/learning/infrastructure/speech/azure_tts.py:32` (client httpx do wiring cung cấp) | không có | không có giới hạn duration/số request | **Thiếu** (mục 3c) |
| Shadowing (Azure PA) | `azure_pronunciation.py:98` (`httpx.Client(timeout=20)`) | không có | timeout 20s, không có trần số lần/duration | **Thiếu** (mục 3c) |
| Memory | `companion.py` `_remember`: chỉ ghi khi `memory.status(...) == "on"` | consent gate | khi consent tắt không có ghi; không thấy lời gọi LLM riêng cho memory trong đường đã đọc | **Không kích hoạt** khi entry không bật consent; cần xác nhận lại khi consent bật |
| Cấu hình ledger | `app/platform/config.py:93, 203` (`AI_COST_LEDGER_MODE` mặc định `off`) | — | `off` thì không có bảo vệ nào | mặc định là không bảo vệ |

## Mục 3: thiếu và phạm vi hoàn thiện

**3a. Phiên âm YouTube (video import).** `GeminiYouTubeTranscriber` (`app/modules/content/infrastructure/gemini_transcription.py:140`)
dựng `httpx.Client(timeout=..., transport=transport)` riêng và không đi qua `build_recording_client`. Nếu bọc vào
`BudgetedTransport`, body Gemini gốc không có trường `model` nên bị đánh dấu `unpriced_model` và bị từ chối khi `enforce`.
Hoàn thiện đúng cần giá và endpoint của phiên âm native, rồi tính reservation tại biên của transcriber. Đây là thay đổi
chính sách giá, cần phê duyệt (xem mục 4).
Giới hạn có sẵn trong code, không phải trần USD: `max_attempts=2` mỗi clip, `max_parallel=4`, `timeout 180s`.

**3b. Companion và Jam (LLM, STT).** Lời gọi ngoài `ledger_scope` đi thẳng. Để có trần, cần một scope mới cho
companion. DB chỉ chấp nhận hai loại `region_preparation` và `video_preparation`
(`supabase/migrations/20261021130000_ai_cost_ledger_m2_3a.sql:22`). Thêm loại cần migration, và đổi
`test_outside_a_preparation_task_enforcement_leaves_the_request_alone` cần quyết định chính sách. Cả hai đều cần phê duyệt.

**3c. Azure TTS và PA.** Không có cơ chế ngân sách nào. Đây không phải việc thêm một lớp mới trong phạm vi này: cần
quyết định trần (số request, duration audio, spend) và cách đối soát unknown của Azure, vì không có ledger nào
ghi nhận. Cần phê duyệt thiết kế.

**Việc có thể hoàn thiện ngay trong phạm vi, nhưng chưa làm:** không có. Mỗi thiếu hụt ở trên đều đòi một quyết định
về chính sách, giá, migration hoặc thiết kế đo. Tôi không tự quyết các mục đó và không thêm framework ngân sách.

## Phê duyệt cần thiết (chính xác)

1. Đổi chính sách `enforce` để request ngoài scope bị từ chối thay vì đi qua (đổi
   `tests/platform/test_ai_cost_enforcement.py:171`). Hệ quả: Companion/Jam không chạy được khi `enforce` cho tới khi có mục 2.
2. Migration thêm loại scope cho companion/speech (sửa ràng buộc `kind` trong `v3.ai_budget_scopes`), kèm giá và trần.
3. Giá và endpoint của phiên âm YouTube native, để bọc reservation tại biên của `GeminiYouTubeTranscriber`.
4. Trần duration và spend cho Azure TTS và Azure PA, kèm cách đối soát unknown của Azure.
5. Model/speech config của runtime (`SPEAKING_COACH_MODEL`, `SPEAKING_TRANSCRIPTION_MODEL`, `AI_TRANSCRIPTION_MODEL`)
   hiện trống trong cấu hình đọc được; giá của chúng chưa có receipt.

## Bản nháp gói EN và ZH (không chạy được cho tới khi có phê duyệt 1–5)

Gói chỉ là khung; số USD để trống vì chưa xác nhận.

| Mục | EN | ZH |
|---|---|---|
| Video | 1 video đã có sẵn, reuse transcript nếu đúng range/version | 1 video đã có sẵn, reuse transcript nếu đúng range/version |
| Vùng | 1 vùng đã chuẩn bị; trần `AI_BUDGET_REGION_CAP_USD` 0,10 | cùng |
| Companion | tối đa 1 open + 1 learner turn: 2 opening text + 1 STT + 3 text + 2 TTS; all-tools thêm 1 PA | cùng |
| Duration | chưa đặt: cần trần duration Azure (mục 4) | cùng |
| Ngân sách USD | **chưa xác định** cho companion/speech/Azure; scope video/vùng là 0,10 mỗi scope | cùng |
| Điều kiện dừng | scope stop của worker (exhausted/locked/configuration); companion và Azure chưa có điều kiện dừng USD | cùng |
| Unknown | reserve/settle/readback của worker; companion/Azure không có đối soát | cùng |
| Cleanup | `quick_review_smoke` cleanup readback (theo handoff); chưa kiểm chứng trên dev | cùng |

Không đặt `AI_COST_LEDGER_MODE` trong cấu hình chung. Lượt chỉ được chạy sau khi có duyệt cho lượt cụ thể.

## Đã đối chiếu, không cần đổi

- Memory không gọi LLM khi consent tắt (`_remember` thoát sớm). Entry không bật consent.
- `max_retries=0` ở SDK OpenAI: không có retry ngầm của SDK trong đường đã bảo vệ.
- `MODEL_ATTEMPTS = 2` và các giới hạn retry của worker là giới hạn application, không phải trần USD.

## Không làm trong nhiệm vụ này

- Không gọi AI, không chạy dev, không đổi cấu hình live hoặc `AI_COST_LEDGER_MODE`.
- Không đổi code sản phẩm, migration hay test chính sách.
- Không tạo file covers để vượt chặn.
