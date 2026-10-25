> **Đã thay thế** bởi [m1-acceptance-run-design-v2-20261024.md](m1-acceptance-run-design-v2-20261024.md). Số trong tài liệu này (bound 8 000, trần 0,28/0,26) dùng giả định chưa đo và không còn đúng.

# Gói bảo vệ lượt nghiệm thu M1 EN/ZH — 2026-10-24

Mục đích: một gói để duyệt một lần, cho hai lượt nghiệm thu đầy đủ công cụ (EN và ZH). Gói này chỉ bảo vệ lượt nghiệm
thu. Ngân sách sản phẩm lâu dài nằm ở [gói riêng](m1-long-term-budget-package-20261024.md).

Trạng thái: **thiết kế và kiểm chứng offline; chưa triển khai, chưa chạy live, chưa gọi AI, chưa đổi cấu hình hay schema.**

## 1. Runtime thực tế (đọc từ settings của app, không có secret)

Nguồn: `scripts/platform/acceptance_runtime_report.py`. Chạy trên cấu hình hiện tại của checkout này. Một override trống
không có nghĩa là model chưa được chọn: cột *nguồn* ghi biến đã thực sự quyết định giá trị.

| Client | Provider | Model hiệu lực | Nguồn | Endpoint (host, path) | Trạng thái |
|---|---|---|---|---|---|
| Region questions, enrichment | gemini | gemini-3.5-flash-lite | `AI_MODEL_NAME` (fallback; `AI_EXTRACTION_MODEL` trống) | generativelanguage.googleapis.com, `/v1beta/openai/` | bật |
| Companion turn, opening | gemini | gemini-3.5-flash-lite | `AI_MODEL_NAME` (`COMPANION_MODEL`, `SPEAKING_COACH_MODEL` trống) | cùng | bật |
| Companion, jam STT | gemini | gemini-3.5-flash-lite | `AI_MODEL_NAME` (`SPEAKING_TRANSCRIPTION_MODEL` trống) | cùng | bật (audio qua cùng model text) |
| Shadowing PA | azure | pronunciation assessment | `AZURE_SPEECH_KEY`, `AZURE_SPEECH_REGION` | eastasia.stt.speech.microsoft.com, `/speech/recognition/conversation/cognitiveservices/v1` | bật |
| Companion TTS | azure | neural voice | `COMPANION_TTS_PROVIDER=azure` | eastasia.tts.speech.microsoft.com, `/cognitiveservices/v1` | bật |
| Phiên âm YouTube native | — | — | `CONTENT_TRANSCRIPT_SOURCE=caption_track` | — | tắt |
| Realtime (Gemini Live) | — | gemini-3.8-live (không dùng) | `COMPANION_REALTIME_ENABLED=False` | — | tắt |
| Ledger | postgres | — | `AI_COST_LEDGER_MODE=off` | — | **off: không có bảo vệ nào** |

Hai điểm cần lưu ý:
- Giá trị mặc định trong code cho `AI_BASE_URL` là một host proxy bên thứ ba (`multiappai-api.itmovnteam.com`). Hiện `.env`
  ghi đè bằng Gemini. Preflight của lượt phải kiểm host bằng đúng `generativelanguage.googleapis.com`, không tin mặc định.
- Companion, STT và vùng cùng dùng một model text. Mọi lời gọi text/STT đi qua một host, nên một boundary phủ được cả ba.

## 2. Giá từ nguồn chính thức (kiểm 2026-10-24)

- **Gemini**: <https://ai.google.dev/gemini-api/docs/pricing> (cập nhật 2026-10-22 UTC), gemini-3.5-flash-lite, paid tier:
  input **$0,30 mỗi 1M token** (ghi rõ "text / image / video / audio"), output **$2,50 mỗi 1M**, cache $0,03.
- **Azure Speech**: <https://azure.microsoft.com/en-us/pricing/details/speech/>: Real-time Transcription **$1 mỗi giờ audio**;
  Pronunciation Assessment (prosody) **$0,30 mỗi giờ mỗi tính năng**; Neural Text to Speech **$15 mỗi 1M ký tự**.

Giả định, ghi rõ để đối soát bằng receipt thật:
- Tốc độ token audio của gemini-3.5-flash-lite không được công bố riêng. Dùng **40 token/giây**, bảo thủ hơn 25/giây mà trang
  giá đưa ra cho các model audio khác.
- Azure tính theo pay-as-you-go; không tính gói miễn phí (F0 có 5 giờ STT và 0,5M ký tự TTS mỗi tháng).
- PA được tính như real-time transcription theo giây audio, cộng prosody khi bật. Prosody chỉ bật cho `en-US`, đúng như code.

## 3. Ngân sách đề xuất (`scripts/platform/acceptance_budget.py`, có test)

Trần từng đường là worst case theo bound trong code và kế hoạch đếm; không phải dự đoán chi tiêu.

| Đường | EN (USD) | ZH (USD) | Đếm trong lượt |
|---|---|---|---|
| Vùng: câu hỏi và enrichment (4 request text) | 0,0296 | 0,0296 | 4 text |
| Companion mở đầu (2 attempt text) | 0,0148 | 0,0148 | 2 text |
| Companion, 2 lượt học viên (STT + 3 text + 2 TTS + PA 15 s) | 0,0941 | 0,0916 | 2 STT, 6 text, 4 TTS, 2 PA |
| Shadowing (2 lần, PA 60 s mỗi lần) | 0,0433 | 0,0333 | 2 PA |
| **Worst case cả lượt** | **0,1818** | **0,1693** | 12 text, 2 STT, 4 TTS, 4 PA |
| **Trần đề xuất (worst case × 1,5, làm tròn lên cent)** | **0,28** | **0,26** | |

Đơn vị bound cho mỗi lời gọi:
- Text: 8 000 token input, 2 000 token output → **0,0074 USD / request**.
- STT: 15 giây audio (`COMPANION_TURN_MAX_MS`) × 40 token/s, transcript 500 token → **0,00143 USD / request**.
- TTS: 600 ký tự (`MAX_TEXT_CHARS`) → **0,009 USD / lần**.
- PA: 60 giây (`SHADOWING_MAX_MS`) hoặc 15 giây (lượt companion); EN $1,30/h, ZH $1,00/h → **0,0217 / 0,0167 USD mỗi lần 60 giây**.

Trần lượt là phần giữ chỗ đã duyệt, không phải chi tiêu. Phần 50% đệm dành cho retry và lượt mở đầu thêm mà kế hoạch không
đếm. Số đếm (request, lần, giây, ký tự) do boundary thực thi, không do file này.

## 4. Thiết kế bảo vệ

Nguyên tắc: mọi request tới provider được giữ chỗ trước khi gửi, tính theo đơn vị tính phí; kết quả chưa rõ thì giữ chỗ, không
hoàn; boundary từ chối khi thiếu bound; bộ đếm dùng chung qua ledger Postgres, không đếm riêng từng process.

**4.1 Phạm vi và bật.** Một loại scope mới `acceptance_run`, khóa là UUID của lượt, cap là trần lượt ở mục 3. Bật bằng biến
môi trường của tiến trình (`ACCEPTANCE_RUN_ID` cùng `AI_COST_LEDGER_MODE=enforce`), không đổi cấu hình dùng chung. Khi không
bật, hành vi sản phẩm không đổi và test `test_outside_a_preparation_task_enforcement_leaves_the_request_alone` vẫn đúng.

**4.2 Text và STT (đã đi qua một host).** Tái dùng `BudgetedTransport`. Khác với hiện tại, khi bật lượt, scope mặc định của
tiến trình là scope acceptance, nên mọi request tới host Gemini (companion, STT, vùng) đều được giữ chỗ. Bảng giá của lượt
đặt `max_input_tokens=8000`, `max_output_tokens=2000`. Guard của lượt từ chối trước khi gửi:
- request thiếu `max_tokens`, hoặc `max_tokens` > 2000. Đây là điều kiện bắt buộc: `reservation_usd` kẹp đầu ra về bảng giá
  nhưng body gửi đi giữ nguyên `max_tokens`, nên không có guard thì một request xin nhiều hơn 2000 sẽ được giữ chỗ thiếu;
- prompt có số byte UTF-8 + 256 vượt 8000. Đếm byte (mỗi token ít nhất 1 byte) nên là cận trên không cần tokenizer.

**4.3 TTS và PA (Azure, không qua host Gemini).** Hiện không có cơ chế nào. Cần một boundary mới, mỏng, dùng lại RPC
reserve/settle/release của `SupabaseAICostLedger` với `provider=azure` và `model` là `tts-neural` hoặc `pronunciation-assessment`:
- TTS: reserve = ký tự × $15/1M, từ chối khi ký tự > 600. Settle bằng số ký tự đã gửi.
- PA: reserve = giây audio tối đa × đơn giá (theo ngôn ngữ), từ chối khi thời lượng vượt bound của đường. Settle bằng thời lượng
  đo được từ audio.

**4.4 Phiên âm native và realtime.** Preflight từ chối nếu `CONTENT_TRANSCRIPT_SOURCE=gemini_youtube` hoặc
`COMPANION_REALTIME_ENABLED=True`. Không cần sửa code cho hai đường này trong lượt.

**4.5 Worker.** Worker vùng dùng scope `region_preparation` có sẵn, với cap riêng. Số 4 request vùng ở mục 3 nằm trong trần của
worker, và worker cũng chạy dưới `enforce`. Worker không có đường Azure.

**4.6 Nhiều process.** Mọi giữ chỗ là một dòng ledger trong Postgres, cộng dồn qua RPC có khóa scope. Không có bộ đếm trong bộ
nhớ nào được coi là trần chung. Lượt không chạy nếu không có kết nối tới đúng ledger đó.

**4.7 Outcome chưa rõ.** Reservation được giữ tới khi hết hạn nếu settle thất bại; không hoàn tiền độc lập. Lượt dừng ở outcome
chưa rõ đầu tiên, không thử lại trên cùng run ID. Đây là cùng quy tắc với nhánh boundary refusal đã ghi trong runbook enforce.

**4.8 Bằng chứng.** Mỗi lượt có một thư mục theo run ID ngoài repo: runtime report, bảng giá và nguồn, journal các lời gọi, dòng
ledger, kết quả đối soát và cleanup. Run ID và khóa scope nằm trong manifest.

**4.9 Cleanup.** Dùng cổng cleanup enforce có sẵn: kế hoạch lưu trước, từng dòng lưu trước khi xóa, từ chối khi còn reservation mở.

## 5. Thay đổi tối thiểu cần phê duyệt riêng

1. **Migration một ràng buộc.** `v3.ai_budget_scopes.kind` hiện chỉ cho `region_preparation` và `video_preparation`
   (migration `20261021130000`, dòng 22). Thêm `acceptance_run` vào ràng buộc đó là đủ: `ai_cost_calls.kind` là chuỗi tự do và
   các RPC không liệt kê giá trị. Không đổi bảng, RPC hay grant.
   *Phương án không migration*: dùng `region_preparation` với khóa là UUID của lượt. Không chọn vì cap theo loại trong cấu hình và
   báo cáo sẽ lẫn chi tiêu vùng với chi tiêu nghiệm thu.
2. **Code, chỉ kích hoạt khi có `ACCEPTANCE_RUN_ID`.** (a) scope mặc định của tiến trình; (b) guard max_tokens và kích thước
   prompt ở 4.2; (c) boundary Azure ở 4.3. Không đổi `reservation_usd`, không đổi test 171.
3. **Cấu hình tiến trình, không phải cấu hình chung.** `AI_COST_LEDGER_MODE=enforce`, `AI_COST_PRICES` của lượt với
   `max_input_tokens=8000`, `max_output_tokens=2000`, và `ACCEPTANCE_RUN_ID`.

## 6. Điều kiện dừng

Dừng toàn lượt khi gặp bất kỳ điều nào sau đây:
- preflight không đạt, hoặc runtime report khác bảng mục 1;
- một lần từ chối của ledger (`AIBudgetExhausted`, `AIBudgetScopeLocked`, `AIBudgetMisconfigured`) hoặc của guard;
- một outcome chưa rõ;
- số request, lần PA, giây audio hoặc ký tự TTS vượt số đếm của mục 3;
- reservation tích lũy vượt trần lượt.

Không chạy lại trên cùng run ID sau khi dừng. Chỉ đối soát.

## 7. Đối soát và cleanup

Đối soát đọc journal và dòng ledger theo khóa của lượt. Trạng thái `completed` chỉ khi không có issue unclear và không có
definite. Cleanup chỉ chạy sau khi chủ dự án chấp nhận các issue còn lại, theo đúng quy trình đã dùng cho `m23c-dev-enforce-03`.

## 8. Chưa làm trong gói này

- Chưa triển khai mục 4.2 (guard), 4.3 (boundary Azure), scope mặc định của tiến trình, hay migration mục 5.1.
- Chưa đo kích thước prompt thật của các prompt builder: 8 000 token là giới hạn đề xuất, cần kiểm bằng prompt thật ở bước tập dượt offline.
- Chưa xác nhận đơn vị tính phí PA trên receipt Azure của tài khoản.
- Chưa có receipt giá và model runtime; giá trong file này là giá công khai.
