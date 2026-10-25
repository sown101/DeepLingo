# Thiết kế lượt nghiệm thu M1 EN/ZH, phiên bản 2 — 2026-10-24

Thay thế số liệu của [gói bảo vệ 20261024](../archive/legacy-plans/review/m1-acceptance-protection-package-20261024.md) (bound 8 000 đã bị đo lại là quá nhỏ).
Gói dài hạn vẫn ở [m1-long-term-budget-package-20261024.md](../archive/legacy-plans/review/m1-long-term-budget-package-20261024.md).

Trạng thái: **đã triển khai trong code và kiểm thử offline (commit có chứa thay đổi này); migration chưa được áp dụng vào môi trường nào; chưa chạy live; chưa gọi AI.**

## 1. Quyết định kỹ thuật duy nhất

**Một scope cho cả lượt.** Mọi request của lượt (text và STT qua API/worker, TTS và PA qua Azure) giữ chỗ trong *một* scope
`acceptance_run`, khóa là UUID của lượt, cap là trần lượt. Không cộng chi phí sau khi đã tiêu, và không dùng nhiều scope.

Lý do có thể kiểm: RPC `v3.reserve_ai_budget` (migration `20261021130000`) khóa dòng scope bằng `for update`, cộng
`charged_usd` cùng `reserved_usd` đang mở, và từ chối với `DL101` khi `used + amount > cap` — trước khi dòng giữ chỗ mới được
ghi. Với một scope, bất biến "tổng đã giữ chỗ ≤ trần lượt" được ledger đảm bảo trước mỗi lần gửi, dù có bao nhiêu process
(API, worker) cùng gửi. Nhiều scope sẽ phải có một ràng buộc tổng ngoài ledger, và không có RPC nào giữ ràng buộc đó.

## 2. Đo payload bằng builder thật (offline, dữ liệu tổng hợp)

Nguồn: `scripts/platform/acceptance_payloads.py` và `acceptance_payloads_worst.py`. Chạy đúng prompt builder, response model,
provider method và speech client của sản phẩm; chỉ thay HTTP transport bằng `MockTransport` ghi lại request. Không mạng,
không provider, không khóa thật.

| Đường | EN | ZH | Ghi chú |
|---|---|---|---|
| Companion, lượt có 5 tin nhắn × 300 ký tự (kế hoạch) | 7 908 byte | 10 921 byte | byte văn bản; max_tokens 1500 |
| Companion, worst của sản phẩm (61 tin × 300 ký tự) | 25 380 byte | 61 993 byte | vượt bound; lượt không được tới đây (xem §6) |
| Vùng, 10 câu × 300 ký tự | 5 843 byte | 11 843 byte | max_tokens 1600 |
| STT, 15 giây audio | text 1 333 byte; WAV 480 044 byte | cùng | max_tokens 1500 |
| TTS, 600 ký tự | SSML 716 ký tự | SSML 720 ký tự | Azure tính theo ký tự, giả định |
| PA, 15 giây / 60 giây | 480 044 / 1 920 044 byte WAV | cùng | PA tính theo giây audio |

Phép đo chứng minh: kích thước payload, `max_tokens` của từng đường, số giây audio, số ký tự SSML.
Không chứng minh: số token thật của provider (cần receipt), đơn vị tính phí Azure.

## 3. Ngân sách tính lại

Mọi reservation dùng bảng giá của lượt: input bound **16 000 token**, output bound **2 000 token** (`budget.OUTPUT_BOUND_TOKENS`);
output thật của mỗi đường là `max_tokens` của request.

| Đơn vị | USD |
|---|---|
| Text companion (1500 output) | 0,00855 |
| Text vùng (1600 output) | 0,0088 |
| STT 15 giây (1500 output) | 0,00855 |
| TTS 720 ký tự | 0,0108 |
| PA 15 giây, EN / ZH | 0,00541667 / 0,00416667 |
| PA 60 giây, EN / ZH | 0,02166667 / 0,01666667 |

| Lượt | Vùng | Mở đầu companion | 2 lượt học viên | Shadowing (2 × PA 60 s) | **Worst case** | **Trần đề xuất** |
|---|---|---|---|---|---|---|
| EN | 0,0352 | 0,0171 | 0,12243 | 0,04333 | **0,21807** | **0,33** |
| ZH | 0,0352 | 0,0171 | 0,11993 | 0,03333 | **0,20557** | **0,31** |

Mỗi lượt học viên gồm: 1 STT, 3 text (`TURN_TEXT_ATTEMPTS`), 2 TTS, 1 PA 15 giây (prosody chỉ en-US). Mở đầu gồm 2 text (`MODEL_ATTEMPTS = 2`).
Số đếm: 12 text, 2 STT, 4 TTS, 4 PA, 150 giây PA, 2 880 ký tự TTS tối đa.
Trần đề xuất = worst case × 1,5, làm tròn lên cent. Phần đệm không phải tiền đã tiêu; scope cap từ chối trước khi vượt.

**Retry.** Mỗi lần gọi là một reservation riêng, kể cả retry. SDK `max_retries=0`; Azure gọi một lần, không retry; ledger
dùng id cố định nên retry của chính RPC không bị tính hai lần.

**Làm tròn.** `ceil8` làm tròn lên 1e-8 (đơn vị numeric(14,8)), vì ledger làm tròn về gần nhất. Test kiểm tra điều này.

## 4. Đã chứng minh, và giả định còn lại

| Mục | Trạng thái |
|---|---|
| Kích thước payload và max_tokens của từng đường | **đo** (§2) |
| Đơn giá Gemini gemini-3.5-flash-lite (text, audio cùng giá) | **nguồn chính thức**, ai.google.dev, cập nhật 2026-10-22 |
| Đơn giá Azure TTS, STT real-time, PA prosody | **nguồn chính thức**, azure.microsoft.com, en-us |
| Token audio 40/giây | **giả định** (bảo thủ so với 25/giây của trang giá cho model audio khác) |
| Thinking tokens nằm trong `max_tokens` | **giả định** (provider) |
| Đơn vị tính phí Azure TTS (toàn bộ SSML) | **giả định** bảo thủ |
| Đơn vị tính phí PA (giây audio real-time + prosody en-US) | **giả định**, cần receipt |
| Bậc giá pay-as-you-go, không tính gói miễn phí | **giả định** |
| Số lượt tối đa: 1 region 4 request; 2 lượt học viên; 2 shadowing | **kế hoạch**, do guard đếm |
| Bound 16 000 token cho prompt | **đủ cho kế hoạch** đo được (10 921 byte ZH); bound là byte, nên cận trên |

## 5. Guard không vô tình từ chối, và không giữ chỗ thiếu

`scripts/platform/acceptance_guard.py`, thuần túy, có test (`tests/platform/test_acceptance_guard.py`):

- **Text/STT:** `max_tokens` thiếu, không phải số nguyên, bằng 0, hoặc > 2000 → **từ chối** (không kẹp). Lý do: reservation của
  sản phẩm kẹp đầu ra về bảng giá nhưng body gửi đi giữ nguyên `max_tokens`, nên kẹp sẽ giữ chỗ thiếu.
- **Text:** `byte` của body > 16 000 → từ chối trước khi gửi. Byte là cận trên của token, nên không cần tokenizer.
- **STT:** thời lượng đo từ PCM, > 15 giây → từ chối; token audio = giây × 40; `byte` văn bản + token audio > 16 000 → từ chối.
  Test: 15 giây được chấp nhận, 16 giây bị từ chối; payload đo được luôn nằm trong bound.
- **TTS:** > 600 ký tự văn bản hoặc > 720 ký tự SSML → từ chối; reservation theo SSML thật.
- **PA:** thời lượng đo từ PCM, > 60 giây → từ chối; reservation theo thời lượng thật, làm tròn lên mili-giây.

Không có đường nào trả reservation thấp hơn chi phí mà request có thể mang theo: bound văn bản dùng byte (cận trên), audio
dùng thời lượng đo được, và cả hai đều không phụ thuộc vào ước lượng từ payload.

## 6. Giới hạn của lượt (đưa vào preflight và guard)

- Mỗi lượt học viên là một lượt học viên (một STT). Mở đầu 1 lần. Số lượt học viên tối đa 2 trong kế hoạch.
- Tin nhắn lịch sử ≤ 5 (2 lượt học viên + mở đầu). Worst case của sản phẩm (61 tin) **không** được đạt trong lượt nghiệm thu:
  đạt tới đó phải vượt số lượt học viên của kế hoạch, và guard từ chối vì byte vượt bound. Đây là giới hạn của lượt, không
  đổi hành vi sản phẩm.
- Vùng: tối đa 10 câu; độ dài mỗi câu là giả định cần đối chiếu với giới hạn sản phẩm của vùng (chưa tìm thấy).

## 7. Thay đổi cần để `acceptance_run` đi xuyên suốt

| Lớp | File | Thay đổi | Ghi chú |
|---|---|---|---|
| Schema | `supabase/migrations/20261024120000_acceptance_run_scope_kind.sql` | thêm `acceptance_run` vào ràng buộc `ai_budget_scopes_kind_check` | forward-only; không sửa migration cũ; không đổi RPC, bảng, grant, RLS |
| Ledger (app) | `app/platform/llm/cost_ledger.py:23` (`SCOPE_KINDS`) và `:145` (từ chối kind lạ) | thêm `acceptance_run` | |
| Scope (app) | `app/platform/llm/cost_context.py:53` (`valid`) | dùng `SCOPE_KINDS` đã cập nhật; không đổi logic | |
| Transport (app) | `app/platform/llm/cost_recording.py` | scope mặc định của tiến trình chỉ khi `ACCEPTANCE_RUN_ID` và cờ cô lập; guard của §5 cho text/STT | chỉ bật trong runtime nghiệm thu |
| Boundary Azure (app) | mới, mỏng, quanh client httpx của `azure_tts.py` và `azure_pronunciation.py` | reserve/settle qua RPC sẵn có, `provider=azure`; guard §5 cho TTS/PA | unknown giữ reservation |
| Cấu hình (app) | `app/platform/llm/openai_compatible.py:118-119` (`caps`) | cap của lượt lấy từ `ACCEPTANCE_CAP_USD` của tiến trình | không đổi cấu hình dùng chung |
| Accounting | `scripts/platform/ai_cost_enforce_accounting.py` | không cần đổi logic; kiểm `kind` của dòng khớp `kind` của scope | |
| Gate, cleanup | `scripts/platform/ai_cost_enforce_gate.py:23` và `:131` (`SCOPE_KINDS`, ghép kind/key) | thêm `acceptance_run` | |
| Readback | `scripts/platform/ai_cost_enforce_db.py:53` (`where kind = any(SCOPE_KINDS)`) | nếu không đổi, readback **bỏ sót scope của lượt** | phải đổi cùng gate |
| Test | `tests/platform/` | ma trận kind mới; guard; readback có acceptance; cleanup không xóa scope của lượt khác | |

Không đổi `scripts/learning/pilot/*` (kind của pilot khác, không thuộc lượt).

## 8. Cô lập: scope mặc định chỉ trong runtime nghiệm thu

- Runtime nghiệm thu là **một deployment riêng** (API và worker), chỉ phục vụ tài khoản dùng một lần của lượt, không nối
  vào người dùng khác. Scope mặc định chỉ được bật khi `ACCEPTANCE_RUN_ID` **và** `ACCEPTANCE_ISOLATED=1` cùng có mặt; thiếu
  một trong hai thì tiến trình **không khởi động**.
- Không gán request của người dùng khác vào scope của lượt bằng cách kiểm định danh trong transport: transport không có
  danh tính người dùng, và thêm ngữ cảnh người dùng vào mọi lời gọi là thay đổi lớn ngoài phạm vi. Vì vậy cô lập dựa vào
  deployment, không dựa vào lọc theo người dùng. Đây là giới hạn đã nêu.

## 9. Điều kiện nghiệm thu (trước khi chạy live)

1. Migration §7 được áp dụng bởi chủ dự án, kiểm bằng câu lệnh xác minh trong bản nháp.
2. `reserve_ai_budget` từ chối khi vượt cap của lượt trong một bài kiểm offline với hai process (hai kết nối) — test RPC thật,
   không mock.
3. Guard §5 chấp nhận toàn bộ payload kế hoạch đo được và từ chối toàn bộ payload vượt bound.
4. Readback và cleanup thấy scope `acceptance_run` và không xóa scope khác.
5. Runtime report khớp bảng giá và bound của lượt; `AI_COST_LEDGER_MODE=enforce` và `ACCEPTANCE_RUN_ID` đặt trong tiến trình.
6. Receipt Azure và Gemini cho lượt xác nhận đơn vị (hoặc đối soát đơn vị sau lượt, nêu là giả định).

## 10. Rollback

- Trước lượt: không áp dụng migration, gỡ `ACCEPTANCE_RUN_ID` và `ACCEPTANCE_ISOLATED`; sản phẩm trở lại hành vi cũ.
- Sau lượt: không xóa migration (forward-only). Đối soát và cleanup theo cổng enforce; migration gỡ `acceptance_run` chỉ
  chạy khi không còn dòng scope nào của lượt, và được viết như migration forward riêng.
- Nếu ledger lỗi giữa lượt: dừng lượt, không chạy lại trên cùng run ID, đối soát các reservation mở.

## 11. Chưa làm

Chưa áp dụng migration. Chưa viết boundary Azure và chưa đổi transport/cost_context/cost_ledger. Chưa đối chiếu giới hạn độ
dài câu của vùng với sản phẩm. Chưa có receipt. Chưa chạy live, chưa gọi AI.
