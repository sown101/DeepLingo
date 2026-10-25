# M2.3 — trần chi phí vùng và phiên được thực thi trên server (thiết kế, chờ duyệt)

Đề xuất 2026-10-21, sửa 2026-10-21 theo rà soát Codex (quy tắc phiên, giữ chỗ theo từng HTTP attempt, giao thức
reserve/settle, sổ theo lời gọi, chứng minh chặn trên token). **Chưa duyệt, chưa code, chưa migration.** Thực hiện mục
4.2 của [M2_VIDEO_STABLE_SPEC](../archive/legacy-plans/product/M2_VIDEO_STABLE_SPEC.md): trần chuẩn bị một vùng và trần chi phí phiên được thực thi trên
server, vượt trần thì từ chối có thông báo, không làm lỗi phiên; báo cáo chi phí theo ngày. Tài liệu này không chọn
ngưỡng tiền, không đổi runtime, không gọi AI, không ghi DB. Báo cáo offline và runbook pilot do Antigravity sở hữu; tài
liệu này chỉ nêu dữ liệu bàn giao cho họ (mục 6.3), không sửa các file đó.

## 1. Hiện trạng (đọc từ code ngày 2026-10-21)

- **Đo, không chặn.** Mỗi lời gọi OpenAI-compatible ghi một dòng log `llm_usage ... scope=<kind>:<id> at=<UTC>`
  ([openai_compatible.py](../../backend/app/platform/llm/openai_compatible.py) `_log_usage`). Không lưu DB. Phản hồi
  không có `usage` thì không ghi gì. Không ghi `total_tokens`.
- **Mỗi lời gọi service là một HTTP attempt hôm nay:** client OpenAI được tạo với `max_retries=0` ở cả hai nhánh (khóa
  API và ADC). Retry nằm ở tầng service (trích candidate `max_retries`, claim mới sau khi mất lease, người học bấm lại
  lượt companion sau lỗi provider).
- **Scope có sẵn** ([usage.py](../../backend/app/platform/llm/usage.py)): `region_preparation:<vùng>`,
  `companion:<Library item>` (chỉ `_model_turn` và `_remember`), `lookup:<Library item>`.
- **Giới hạn hiện có đều là đếm, không phải tiền:** 20 vùng mới/người học/24 giờ và 5 video mới/24 giờ (DB);
  `SlidingWindowLimiter` trong bộ nhớ từng tiến trình (mất khi khởi động lại, không chia giữa các instance); companion
  tối đa `MAX_TURNS` lượt; companion realtime giới hạn theo giây.
- **Sự kiện luyện:** sự kiện tra từ (`lookup`) do client gửi bằng một request riêng, không do lời gọi AI tra từ ghi;
  sự kiện `companion_turn` chỉ ghi sau khi lượt thành công. Vì vậy "phiên theo sự kiện luyện" và "phiên theo lời gọi AI"
  có thể khác nhau (mục 3).
- **Định nghĩa đo của pilot:** phiên = sự kiện luyện của một người học trong một video Thư viện, không nghỉ quá 30 phút,
  tóm tắt kết thúc phiên; chi phí phiên = lời gọi companion và tra từ của video đó (gán vào phiên chứa nó hoặc phiên
  gần nhất trong 5 phút); chi phí vùng tính một lần mỗi vùng mới.
- **Trần của harness benchmark** chỉ bảo vệ tiến trình benchmark (sổ file JSON một tiến trình).

## 2. Mọi đường gọi AI và trần sẽ áp

| Đường gọi | Nơi gọi | Đơn vị | Scope hôm nay | Trần |
|---|---|---|---|---|
| Trích candidate + chọn ngữ pháp, enrichment, câu hỏi của vùng | task `prepare_video_region` | token LLM | `region_preparation` | **vùng** |
| Cùng các service cho cả video (20 đoạn đầu) | task `prepare_video_learning_content` | token LLM | **không có** | **chuẩn bị video** (cùng cơ chế) |
| Lượt companion văn bản (gồm `lookup_word` của agent) | `CompanionService._model_turn` | token LLM | `companion` | **phiên** |
| Nghe lời người học trong companion | `CompanionService.turn` → model audio OpenAI-compatible | token LLM audio | **không có** (ngoài `_spent_on_video`) | **phiên** |
| Ghi nhớ cuối hội thoại | `CompanionService._remember` | token LLM | `companion` | **phiên** |
| Tra từ (chọn sense, ADR-017) | `WordLookupService` | token LLM | `lookup` | **phiên** |
| Giọng đọc companion | Azure TTS | ký tự | không đo | quyết định của chủ dự án (mục 10) |
| Companion realtime | Gemini Live (websocket) | giây audio | không đo token | giữ trần thời gian hiện có |
| Câu ví dụ, shadowing/jam, sinh bài, chấm tự luận | các service khác | token LLM | không có | ngoài M2.3; sổ vẫn ghi lời gọi (mục 6), không chặn |
| Chép lời Gemini khi nhập | `GeminiYouTubeTranscriber` (httpx native) | token video | không có | ngoài M2.3 (đã có ngân sách số video) |

## 3. Phiên: một quy tắc server thực thi được và đối chiếu được

**Quy tắc đề xuất — "phiên học" (activity session):** một chuỗi hoạt động liên tục của một người học trong một video
Thư viện (`library_item_id`, hoặc "không video" cho companion mở từ Home), trong đó **hoạt động** là (a) mọi sự kiện
luyện được ghi (server hay client) và (b) mọi lần **giữ chỗ ngân sách** của đường có trần phiên. Hai hoạt động liên tiếp
cách nhau không quá 30 phút; sự kiện `session_summarized` kết thúc phiên; hoạt động kế tiếp mở phiên mới.

Thực thi: bảng `v3.learner_activity_sessions` (một dòng mỗi phiên: người học, video, `started_at`, `last_activity_at`,
`summarized_at`). Một RPC duy nhất `touch_activity_session(user, item, kind, at)` khóa phiên mở mới nhất của
`(user, item)`, nối nếu `at - last_activity_at ≤ 30 phút` và chưa tóm tắt, ngược lại mở phiên mới; trả `session_id`.
Được gọi (1) trong cùng transaction ghi sự kiện luyện và (2) trong `reserve_ai_budget` của đường có trần phiên. Mỗi sự
kiện luyện và mỗi lời gọi AI lưu `session_id` mà nó thuộc về.

**Đối chiếu với định nghĩa đo hiện tại:** phiên học ⊇ phiên pilot: thêm lời gọi AI vào hoạt động chỉ có thể nối hoặc
kéo dài phiên (ví dụ lượt companion lỗi không ghi sự kiện nhưng có giữ chỗ), không thể chia nhỏ một phiên pilot. Vì mỗi
lời gọi lưu `session_id`, báo cáo có thể gán chính xác thay cho luật "phiên gần nhất trong 5 phút". Đến khi người sở hữu
báo cáo chuyển sang `session_id`, hai cách có thể lệch ở các trường hợp: lượt companion lỗi bắc cầu qua khoảng nghỉ > 30
phút giữa hai nhóm sự kiện; tra từ mà client không gửi sự kiện. Báo cáo đối chiếu nên đếm số phiên pilot bị gộp.

## 4. Giữ chỗ cho từng HTTP attempt

Bọc ở mức service chỉ chắc chắn khi một lời gọi service đúng bằng một request. Để không phụ thuộc giả định đó, giữ chỗ
đặt ở **tầng transport httpx** của client AI (như cổng egress của harness, nhưng là thành phần runtime):

- `create_openai_compatible_client` nhận một `httpx.Client` có transport `BudgetedTransport` (cả nhánh khóa API và ADC;
  với ADC, request lấy token tới host OAuth đi thẳng, không tính).
- Mỗi request tới host AI đã khai báo (`generativelanguage.googleapis.com` hoặc base URL cấu hình) đi qua
  `reserve → gửi → settle`. Mọi retry của SDK (nếu sau này bật), của service, hay của người học đều là request mới nên
  có giữ chỗ mới.
- Ngữ cảnh ngân sách (scope, trần, `session_id`) đọc từ một `ContextVar` do task/service đặt; request tới host AI mà
  không có ngữ cảnh: ghi sổ không trần (mục 6), không chặn.
- Model lấy từ body request (OpenAI-compatible) hoặc path (native); model không có giá thì từ chối trước khi gửi.

Lớp ứng dụng (`BudgetedLLMProvider` ở bản trước) chỉ còn đặt ngữ cảnh và chuyển lỗi `AIBudgetExhausted` thành kết quả có
kiểu; nó không phải nơi giữ chỗ.

## 5. Giao thức reserve/settle

Mỗi lời gọi là một dòng `v3.ai_cost_calls` với `id` do client sinh (UUID) trước khi gọi RPC; mọi RPC idempotent theo id.
Trạng thái chỉ đi một chiều, đổi bằng compare-and-swap:

```
reserved ──settle──▶ settled
   │ └──release (chưa gửi AI)──▶ released
   └──hết hạn (TTL)──▶ expired ──settle muộn──▶ expired (chỉ ghi số thật để báo cáo)
```

| Tình huống | Xử lý |
|---|---|
| Reserve bị từ chối (vượt trần) | không gửi AI; `AIBudgetExhausted` |
| Reserve **mất phản hồi** | gọi lại reserve cùng `id` (idempotent) để biết kết quả. Vẫn không biết → **không gửi AI**; gọi `release(id)` (idempotent); release cũng không biết → dòng (nếu có) hết hạn và bị tính đủ (bảo thủ, có thể tính dư, không tính thiếu); lỗi có kiểu `budget_unavailable` (tạm thời, khác hết ngân sách) |
| Gửi AI xong, settle **mất phản hồi** | gọi lại settle cùng `id` cho tới hạn; settle lặp cùng số trả lại kết quả cũ; settle lặp khác số giữ số đầu tiên và ghi cờ xung đột |
| Settle tới sau khi đã `expired` | dòng giữ trạng thái `expired`, phần tính vào trần vẫn là số đã giữ; số thật được lưu ở `late_actual_usd` cho báo cáo. Không trừ ngược trần, không tính hai lần |
| Tiến trình chết sau reserve | dòng hết hạn theo TTL (TTL > timeout request + biên) → tính đủ |
| Không có usage / usage không nhất quán | settle với `actual_usd = null` → tính đủ phần đã giữ; đếm "chi phí chưa rõ" |
| Chi phí thật > phần giữ | settle tính số thật, đặt cờ `bound_violation`; scope bị khóa (không giữ thêm) cho tới khi vận hành xem xét; cảnh báo |

**Không tính hai lần:** tổng của scope là tổng theo dòng (`charged_usd` của từng dòng, mỗi dòng đổi trạng thái đúng một
lần), không phải một bộ đếm cộng dồn độc lập. Giữ chỗ khóa dòng scope rồi so `tổng đã tính + tổng đang giữ còn hạn +
số mới ≤ trần`.

## 6. Sổ theo từng lời gọi và báo cáo ngày

### 6.1 Một dòng mỗi lời gọi (`v3.ai_cost_calls`)

`id`, `scope_id` (null nếu không có trần), `session_id` (nếu là đường phiên), `kind`, `provider`, `model`,
`price_version`, `requested_at`, `reserved_usd`, `expires_at`, `state`, `settled_at`, `http_status`,
`prompt_tokens`, `output_tokens` (= total − prompt), `total_tokens`, `actual_usd` (null = chưa rõ), `charged_usd`
(số tính vào trần: thật nếu biết, ngược lại số đã giữ), `late_actual_usd`, `bound_violation`. Không lưu prompt, câu
trả lời, nội dung người học hay khóa.

### 6.2 Giá có phiên bản

Bảng giá theo model trong cấu hình backend có `price_version` (ví dụ `gemini-2026-10-20`) và ngày hiệu lực; mỗi dòng ghi
phiên bản dùng lúc giữ chỗ, nên báo cáo tính lại được khi giá đổi (ví dụ hết giá khuyến mại 2027-01-01).

### 6.3 Báo cáo ngày (bàn giao cho người sở hữu báo cáo)

Theo ngày UTC, model, kind: số lời gọi, **chi phí thật đã biết** (tổng `actual_usd`), **khoản bảo thủ** (phần đã tính mà
chưa rõ chi phí thật), số lời gọi chưa rõ, số `bound_violation`, số lời gọi bị từ chối vì hết trần. Đối chiếu ±10% với
số liệu nhà cung cấp theo spec. Phiên lấy từ `session_id` (mục 3).

## 7. Chặn trên token: đã chứng minh gì

| Phần | Bằng chứng | Kết luận |
|---|---|---|
| Output gồm thinking, API native | tài liệu Thinking của Google: `maxOutputTokens` "sets the maximum number of tokens a response can generate, including thought tokens"; trang model ghi output tối đa 65 536 | chứng minh cho API native |
| Output gồm thinking, endpoint OpenAI-compatible (đường đang dùng) | trang [OpenAI compatibility](https://ai.google.dev/gemini-api/docs/openai) **không** nói `max_tokens` ánh xạ thế nào, có chặn thinking không; thinking của Gemini 3 không tắt được | **chưa chứng minh** |
| Usage của endpoint OpenAI-compatible | trang đó không định nghĩa `prompt_tokens`/`completion_tokens`/`total_tokens`; pha B quan sát `total ≥ prompt + completion` | dùng total − prompt; thiếu hoặc không nhất quán thì giữ cả phần đã giữ |
| Input | token ≤ byte của payload thật chỉ là ước lượng; nhà cung cấp còn thêm token khuôn chat không công bố | **chưa chứng minh** |

**Gọi tên đúng:** cho tới khi cả hai chặn trên được chứng minh, cơ chế là **trần có giữ chỗ và phát hiện vượt
(reservation cap)**, không phải trần tiền cứng: nó từ chối gửi khi phần giữ vượt trần, và khi một lời gọi tốn hơn phần
giữ thì khóa scope và báo. Hai cách để có trần cứng (chủ dự án chọn, mục 10):

- **(H1) Dùng API native cho các đường có trần:** đặt `maxOutputTokens` cho mỗi lời gọi (đã chứng minh gồm thinking) và
  dùng `countTokens` (miễn phí) trên đúng payload để có số token input trước khi gửi; đổi adapter, cần qualify lại
  schema/prompt (quy tắc prompt có phiên bản và test hợp đồng).
- **(H2) Giữ OpenAI-compatible, giữ chỗ theo giới hạn output của model** (65 536 cho các model đang dùng, mỗi lời gọi
  ~0,17 USD với flash-lite) và input theo `countTokens`/hệ số đã đo; vẫn phụ thuộc giả định "giới hạn output của model
  bao gồm thinking trên endpoint này" cho tới khi Google xác nhận.

## 8. Hành vi và câu chữ khi hết ngân sách

Không có trần ngày nên câu chữ nói về **phần học** (vùng) và **phiên học**, không nói "hôm nay". Bản tiếng Anh cho web
(giao diện web hiện bằng tiếng Anh), bản tiếng Việt tham khảo cho ứng dụng; companion nói câu cuối bằng ngôn ngữ đang
học như mọi lượt.

| Đường | Hành vi | Câu chữ đề xuất |
|---|---|---|
| Chuẩn bị vùng | dừng gọi thêm; có occurrence dùng được → vùng `ready` một phần (`partial_preparation`); chưa có → vùng `failed` mã `budget_exhausted`, không retry tự động; cần ánh xạ có kiểu trong `classify_content_failure` (không rơi vào `unknown_failure`) | EN: "This part is too long to prepare. Choose a shorter part of the video." · VI: "Phần này quá dài để chuẩn bị. Hãy chọn một đoạn ngắn hơn." |
| Chuẩn bị cả video | như trên ở mức video | EN: "We couldn't finish preparing this video. You can still choose a part to study." |
| Lượt companion | không gọi model; server trả lượt kết thúc hợp lệ, `finished = true`, không 5xx; bỏ qua ghi nhớ cuối hội thoại | EN: "Let's stop this conversation here: this study session has reached its limit. Keep practising with the video, or talk again in your next session." · VI: "Mình dừng cuộc trò chuyện ở đây nhé: phiên học này đã tới giới hạn. Bạn có thể luyện tiếp với video, hoặc trò chuyện lại ở phiên sau." |
| Tra từ | mã có kiểu `session_ai_budget_exhausted` (HTTP 429) | EN: "Word help has reached the limit for this study session. A new session starts after you finish or take a 30-minute break." |
| Không giữ chỗ được (`budget_unavailable`) | lỗi tạm thời, thử lại được; không phải hết ngân sách | EN: "This is unavailable right now. Please try again." |

Có thể trả về tra từ các sense từ điển mà không chọn bằng AI — **chưa kiểm tra** đường tra từ có hỗ trợ không.

## 9. Lát triển khai và migration dự kiến

| Lát | Nội dung | Migration | Ghi chú |
|---|---|---|---|
| **M2.3a** sổ | **viết offline 2026-10-21, chưa áp, chưa nối:** bảng `ai_cost_calls`, `ai_budget_scopes` (kind `region_preparation`, `video_preparation`); RPC `ensure_ai_budget_scope`, `reserve_ai_budget`, `settle_ai_budget`, `release_ai_budget`, `expire_ai_budget`; `app/platform/llm/pricing.py`, `cost_ledger.py` (port, repository, `reserve_confirmed`, `settle_reliably`); test offline `tests/platform/test_ai_cost_ledger.py`. Không có phần phiên học (chưa chốt quy tắc) | 1 (`20261021130000_ai_cost_ledger_m2_3a`, bản nháp) | kiểm chứng rollback trên dev rồi mới áp; các ca chỉ DB chứng minh được ở cuối mục này |
| **M2.3b** đo, không chặn | **viết 2026-10-21, chưa bật ở đâu; sửa theo rà soát Codex của `8ffb108`:** giữ proxy môi trường (bộ ghi chỉ bọc transport mà httpx đã chọn cho host AI, không gắn transport mới); mỗi lần sổ gọi chạy trên luồng riêng, chờ tối đa 2 s; chỉ thời gian **chờ sổ** của một HTTP attempt được tính, tối đa 4 s (thời gian AI không bị tính); tối đa 4 RPC sổ đang chạy cùng lúc trên toàn tiến trình, lời gọi không có chỗ bị bỏ có cảnh báo `ai_cost_ledger_busy` và request AI vẫn đi tiếp; RPC đã hết giờ giữ chỗ tới khi thực sự trả về (không tạo thread vô hạn); hết giờ là kết quả chưa rõ (không đổi timeout DB chung); reservation chưa đối soát đọc qua `v3.ai_cost_call_charges` (tính đủ khi quá hạn, không tự đổi trạng thái); lời gọi lưu `work_key` (vùng/video) để trả lời "vùng này tốn bao nhiêu" từ DB, vẫn không có scope và không có trần. Migration nháp `20261021140000_ai_cost_ledger_m2_3b` (chưa áp, sau M2.3a). Trước đó: `BudgetedTransport` (`app/platform/llm/cost_recording.py`) gắn vào host AI của client OpenAI-compatible (cả nhánh khóa API và ADC), mỗi HTTP attempt là một lời gọi reserve → gửi → settle; chỉ ghi trong `ledger_scope` `BudgetedTransport` (`app/platform/llm/cost_recording.py`) gắn vào host AI của client OpenAI-compatible (cả nhánh khóa API và ADC), mỗi HTTP attempt là một lời gọi reserve → gửi → settle; chỉ ghi trong `ledger_scope` của task chuẩn bị vùng và chuẩn bị video (`cost_context.py`, tách khỏi scope log `llm_usage` mà báo cáo pilot đọc). Ghi **không có dòng scope** (`scope_id` null, `kind` = loại việc; khóa vùng/video nằm trong log `ai_cost_recorded`): một scope đo đạc phải có trần, và `ensure_ai_budget_scope` giữ trần đầu tiên nên M2.3c không hạ được. Không bao giờ chặn: lỗi sổ vẫn gửi request, không release. Lỗi mạng, usage thiếu hoặc không nhất quán, thân phản hồi đọc hỏng → chi phí chưa rõ, tính đủ phần giữ. Cờ `AI_COST_LEDGER_MODE=off\|record` (mặc định off) và bảng giá `AI_COST_PRICES` (bắt buộc khi record). Sửa scope nghe lời người học của companion **hoãn** cùng phần phiên (M2.3s) | 0 | cần migration M2.3a đã áp trước khi bật; cho số liệu `bound_violation` thật trước khi chặn |
| **M2.3s** phiên học | `learner_activity_sessions`, `touch_activity_session`; RPC ghi sự kiện luyện gọi `touch_activity_session` trong cùng transaction (hôm nay sự kiện ghi bằng insert bảng, `practice_events.py`); cột `session_id` cho sổ và sự kiện; kind `session` cho scope | 1 | **chỉ bắt đầu sau khi chủ dự án chốt quy tắc phiên** (mục 10.4) và người sở hữu báo cáo đồng ý |
| **M2.3c** trần vùng và chuẩn bị video | **code xong 2026-10-21, chưa bật:** `AI_COST_LEDGER_MODE=enforce` giữ chỗ theo từng scope vùng/video trước mỗi HTTP attempt; không gửi khi bị từ chối (DL101/DL103, không kết nối, không cấu hình giá/trần); bị từ chối thì các request sau của task bị từ chối tại chỗ, không RPC; kết quả có kiểu `budget_exhausted` (vĩnh viễn) và `budget_unavailable` (tạm thời), ánh xạ trong phân loại lỗi content; trần 0,10 USD mỗi vùng và mỗi video (`AI_BUDGET_REGION_CAP_USD`, `AI_BUDGET_VIDEO_CAP_USD`); giữ phần đã có khi vượt trần: vùng hoặc video có ít nhất một mục dùng được là `ready` một phần (vùng: `partial_preparation`), không gọi thêm; không có mục nào thì `failed` với mã theo nguyên nhân (`budget_exhausted`, `budget_unavailable`, hoặc `configuration_error` cho scope lỗi và request không định giá được). Giữ chỗ theo `max_tokens` của request (không theo trần bảng giá). Migration nháp `20261021150000_ai_budget_failure_codes_m2_3c` thêm hai mã vào ràng buộc và RPC: **cần duyệt và kiểm chứng trên dev trước khi áp.** Web chưa có câu chữ mới (lát web riêng) | 1 (nháp) | cần duyệt migration; phiên học vẫn M2.3s |
| **M2.3d** trần phiên (sau M2.3s) | companion và tra từ; lượt kết thúc do server soạn; 429 có kiểu; câu chữ web (Flutter theo D1) | 0 | cần ngưỡng và phạm vi phiên |
| **M2.3e** báo cáo ngày | truy vấn chỉ đọc trên sổ; bàn giao cho người sở hữu báo cáo | 0 | không sửa file của Antigravity |

Mỗi lát: test offline trước, cổng backend/web đầy đủ, migration xin duyệt riêng và kiểm chứng trong transaction rollback
trên dev như A26.

**Ca chỉ chạy trên DB mới chứng minh được (M2.3a)** — cách chạy và kết quả mong đợi: [runbook](../runbooks/ai-cost-ledger-pg-verification.md). mọi ca chạy với **đúng vai trò ứng dụng** (`set local role
service_role`), không dùng `postgres`: superuser bỏ qua grant và RLS nên sẽ che lỗi thiếu quyền (rà soát Codex của
`61bdc9e`). Thêm các ca: settle, release và `expire_ai_budget` trên giữ chỗ quá hạn chạy được với `service_role`; giữ
lại cùng id sau khi quá hạn trả `expired`, tính một lần, không bao giờ `reserved`; settle muộn vượt phần giữ đặt
`bound_violation`, khóa scope, giữ chỗ tiếp theo DL103; lỗi xác định (22023) không để lại dòng dở. Test offline dùng một mô hình trong bộ nhớ của các quy tắc SQL để kiểm phía client (mất phản hồi, retry, release); nó không chứng minh khóa hay đồng thời của PostgreSQL, và SQL chưa từng chạy: hai phiên giữ chỗ cùng scope cùng lúc (khóa dòng tuần tự hóa, trần giữ); hai phiên giữ cùng id (một dòng, phiên sau nhận cùng kết quả hoặc DL102); hai giữ chỗ không scope cùng id (insert on conflict rồi so); `ensure_ai_budget_scope` đồng thời (một dòng, trần đầu tiên); settle đua với reserve cùng scope (không deadlock nhờ thứ tự khóa scope rồi call); `expire_ai_budget` đua với settle cùng call (một lần chuyển trạng thái); hết hạn giữa reserve và settle (chỉ ghi `late_actual_usd`); NaN/Infinity bị từ chối ở mọi hàm; quyền: anon và authenticated không gọi hàm, không đọc bảng, RLS bật.

## 10. Quyết định cần chủ dự án chốt

**Đã chốt 2026-10-21 (chủ dự án):** cơ chế trần có giữ chỗ (không H1/H2); ngưỡng 0,10 USD cho một vùng và 0,10 USD cho một video; video vượt trần giữ phần đã có, không gọi thêm; phạm vi M2.3c chỉ vùng và chuẩn bị video.

**Lưu ý kỹ thuật phát hiện khi triển khai:** giữ chỗ theo giới hạn output của bảng giá (65 536 token) làm một lời gọi vượt 0,10 USD, nên mọi lời gọi bị từ chối. Giữ chỗ được đổi sang output đúng request (`max_tokens`, không vượt bảng giá). Đầu vào vẫn giữ theo `max_input_tokens` của bảng giá (32 000 token mặc định trong cấu hình đã đo): mỗi lời gọi giữ khoảng 0,015 USD, nên khi còn lại dưới mức đó, một lời gọi có chi phí thật thấp hơn vẫn bị từ chối. Đây là cái giá của trần giữ chỗ; hạ giới hạn đầu vào cần đo đầu vào thật.

1. **Trần cứng hay trần có giữ chỗ:** chấp nhận "trần có giữ chỗ và phát hiện vượt" cho M2.3, hay yêu cầu trần cứng
   theo H1 (chuyển đường có trần sang API native) hoặc H2 (giữ chỗ theo giới hạn output của model).
2. **Ngưỡng tiền:** trần một vùng, trần chuẩn bị một video, trần một phiên. Tham khảo đã đo: vùng 2 phút cuối video 58,6
   phút 0,058 USD; chuẩn bị video 0,05 USD; mục tiêu pilot ≤ 0,03 USD/phiên văn bản.
3. **Phạm vi phiên:** giọng đọc Azure và companion realtime có tính vào trần phiên không (nghe lời người học thì có, vì
   là lời gọi LLM).
4. **Quy tắc phiên học** của mục 3 làm định nghĩa chung cho thực thi và báo cáo (cần người sở hữu báo cáo đồng ý).
5. **Duyệt migration** M2.3a (và M2.3b nếu cần) khi tới lát đó.

## 11. Không thuộc bước này

Không chọn ngưỡng, không đổi runtime hay cấu hình, không gọi AI, không ghi DB, không migration, không sửa báo cáo offline
hay runbook pilot. Video dev lỗi ngày 2026-10-15, C-dev và việc triển khai A26 là việc riêng (điều kiện phát hành của
M2.2).
