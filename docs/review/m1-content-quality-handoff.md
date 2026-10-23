# M1 content quality handoff — 2026-10-23

Phạm vi: Companion và Ôn nhanh; offline implementation, công cụ và nghiệm thu có thể chạy lại.
Không gọi AI, ghi shared/dev content hay learner state, tạo migration, deploy, đổi Evidence/FSRS/authority.
Pilot người học ngoài không thuộc nhiệm vụ. **M1 chưa đạt cổng chất lượng con người.**

## Baseline và quyền sở hữu

Đọc root/backend AGENTS, PRODUCT_VISION, DEEPLINGO_MASTER_PLAN, STATUS, M1_VIDEO_SESSION_SPEC,
m1-readiness-20261023, ADR-017, bổ sung audience ADR-018, architecture/domain/boundaries/data authority;
đọc code, tests và lịch sử `77ad611`, `2e673b3`, `49093ed`, `0f6a4e3`.
Không đổi đối tượng basic foundation, không gán CEFR/HSK.

Git HEAD đầu lượt: `bcb6859`. Trong lúc làm, agent khác commit `e791fb2` (ledger/enforce);
không sửa hoặc stage phần đó. Index ban đầu và trước staging phần này trống.
Candidate Companion v4/memory v3, eval manifest/data, API readiness, web, STATUS, ADR và các file Claude
đã dirty trước lượt; không đưa chúng vào commit này. Không push.

File sở hữu:
- [Quick review domain](../../backend/app/modules/learning/domain/quick_review.py): file sạch đầu lượt.
- [M1 runner](../../backend/evals/m1_quality/runner.py): file sạch đầu lượt; thêm model port override và đủ trường hiển thị/fingerprint.
- [Exporter hiện có](../../backend/scripts/learning/export_quick_review_samples.py): tiếp tục công cụ untracked có sẵn theo nhiệm vụ;
  giữ đường dựng câu, thêm định danh ổn định/disposition/Markdown. Bản gốc được lưu riêng;
  SHA-256 baseline `8fe605ae07d41b52705dbd2b94a0a137e72666f9f2b0796590544267861b72bb`.
  File này trong commit bao gồm nền exporter đã có và phần hoàn thiện; không nhận nền đó là sáng tác mới.
- File mới: `scripts/content/meaning_quality_snapshot.sql`, `meaning_quality_report.py`;
  `scripts/learning/eval_m1_companion_quality.py`, `companion_eval/visible_checks.py`;
  `evals/m1_quality/quick_review/editorial_cases.json`;
  `tests/learning/test_quick_review_quality.py`, `test_m1_content_quality_tools.py`,
  `test_m1_companion_quality_boundaries.py`; báo cáo này.
- `scripts/content/meaning_coverage.sql` hiện có giữ nguyên; truy vấn mới bổ sung snapshot chi tiết cùng
  các nhóm phân loại của kiểm kê cũ, không tạo đường sinh/chấm nội dung thứ hai.

## Hai nghi vấn: kết luận có nguồn

Hồ sơ máy đọc được và fixture tái hiện: [editorial_cases.json](../../backend/evals/m1_quality/quick_review/editorial_cases.json).
Có ID bền, source sentence, previous/next context, Concept/sense, enrichment prompt/model/time,
pool distractor, lý do, hành động cần người duyệt. Không tự đánh dấu accepted.

**contraction — qr-sample-28**:
occurrence `1e14448e-236a-40aa-a2c8-fb306c42ee90`,
segment `a4547a3e-4816-4780-b5a6-72d39f0d0867`,
entry `9d66f009-db6d-4a30-b578-20b823b63215`, sense `enwikt:100dc532d01cfe7c`.
Trước câu là “and their romantic relationships as adults. But what is this theory called?”;
câu là “Is it a) contraction theory,”; sau là “b) attachment theory,”.
Sense được lưu mô tả co mép vết thương, bản dịch lại là co lại/giảm kích thước chung.
Tham chiếu entry/provider/sense/text tồn tại và khớp; **không có chứng cứ ngữ cảnh y khoa** trong
đoạn đã đọc. Enrichment `learning_object_enrichment_v2_dictionary_sense`,
`gemini-3.5-flash-lite`, sinh `2026-10-15T17:24:27.458364+00:00` đã chứa lựa chọn và bản dịch này.
Builder chỉ dùng bản lưu, không chọn sense hoặc tự dịch.
Đây là lỗi chọn sense/bản dịch lưu sẵn; không có căn cứ đổ cho exporter hoặc tham chiếu hỏng.
Chưa replay model năm đó, không biết chính xác model đã suy luận thế nào.
Người duyệt cần đọc đầy đủ nguồn và danh sách sense, quyết định có nên dùng một lựa chọn trong câu quiz
làm occurrence hay không; chọn sense có nguồn phù hợp hoặc rút qua đường no-matching-sense hiện có.
Không tự chọn sense mới, chạy re-enrichment hoặc sửa shared data trong lượt này.

**find out — qr-sample-26**:
occurrence `16416902-b08d-4c19-a06f-0559f875e661`,
segment `f7b5b347-df25-4703-ab01-a9d8c242480d`,
entry `1bad09c9-8881-44a6-8717-b009192daf11`, sense `enwikt:ba71f0f68ee81681`.
Nguồn: “Okay, well, we will find out at the end of the program.”
Sense “To discover, as by asking or investigating.” phù hợp cách dùng được quan sát;
chưa phải phê duyệt biên tập toàn bộ câu. Đáp án “khám phá, tìm ra thông tin”, distractor từ
headword `uncover`: “phơi bày, vạch trần, phát hiện”.
**Nghi vấn đa đáp án có cơ sở**, người duyệt phải quyết định khả năng chấp nhận “phát hiện” trong câu.
Hai chuỗi không có từ chung; giới hạn là lọc lexical, không phải same-headword bị bỏ qua.
Không có bằng chứng dữ liệu cũ gây ra distractor này: tái hiện bằng snapshot mới và builder hiện hành.
Không thêm denylist cho hai từ, không thay đáp án hoặc gán nhãn đúng bằng AI.
Nếu cần bộ loại đồng nghĩa ngữ nghĩa hoặc distractor đã biên tập, phải thiết kế cơ chế có nguồn,
độ phủ và người duyệt; không coi bản vá chuỗi hiện tại là giải quyết đồng nghĩa.

Hai ca vẫn hiện trong bộ 50 mới và regression fixture, đều pending.
Không lấy “48 câu còn lại” làm số câu đã đạt. Không tính tỷ lệ lỗi ngữ nghĩa khi chưa duyệt.

## Implementation đã sửa và giới hạn

Generation `quick-review-meaning-choice-v5`:
- Giữ lọc trùng/substring/overlap cũ; thêm so từng alternative phân cách bởi dấu phẩy, chấm phẩy,
  slash, kể cả dấu Trung. Một nghĩa trùng không bị che bởi các alternative khác.
- Builder tự từ chối lựa chọn rỗng, quá dài, trùng “Không nhớ”, trùng/overlap nhau hoặc với đáp án,
  kể cả caller bỏ qua picker.
- Giữ ngưỡng overlap 0,5, policy, đáp án dạng chỉ số, nguồn và authority hiện hành.
- Không chứng nhận đồng nghĩa không trùng chữ; không giải quyết sense-context tự động.
  Bộ 50 hiện vẫn dựng đủ; các trường hợp ít dữ liệu hơn có thể không đủ distractor và được báo lý do.

Đối chứng module domain từ HEAD trước sửa: **7 failed, 3 passed** trên regression mới
(2 alternative EN/ZH, 5 trường hợp builder). Sau sửa các ca này đạt.
Test riêng giữ câu EN/ZH hợp lệ và chứng minh cặp find out/uncover còn cần biên tập.

Exporter tiếp tục gọi `pick_meaning_distractors` và `build_quick_review_question` production.
ID ordinal chỉ để đọc; `stable_id=qr:<occurrence UUID>:<sense ID>` dùng truy vết qua các lần chạy.
Không âm thầm làm mất rejection: ghi lý do, duplicate sense, sample limit và nhóm ngoài eligible.
Thiếu inventory trong snapshot cũ trả total unknown, không suy census từ 127 mẫu đủ tham chiếu.
Cổng nguồn chỉ chứng minh tham chiếu; semantic_review và ambiguity_review vẫn null.

## Snapshot mới và artifact

Chỉ đọc project development `sqlcckgdfxyrepqawahn`, lúc
`2026-10-23T10:51:07.067937+00:00` (17:51 giờ Việt Nam).
Truy vấn [snapshot SQL](../../backend/scripts/content/meaning_quality_snapshot.sql) không đọc bảng learner,
không có DML, trả dữ liệu theo occurrence và pool bản dịch. Không chạy migration/RPC ghi.
Đây là kết quả đọc mới, không tái sử dụng số lịch sử làm kết quả mới:

| Nhóm | Số |
|---|---:|
| Thiếu enrichment | 53 |
| Chưa xác minh nghĩa | 124 |
| Stale/sai danh tính | 0 |
| Hỏng tham chiếu từ điển | 0 |
| Tham chiếu hợp lệ | 127 |
| Tổng | 304 |

127 tham chiếu hợp lệ **chưa được chấm đúng nghĩa ngữ cảnh**.
Không thể kết luận semantic error rate; giá trị máy đọc được là null.
Pool 109 bản dịch; xuất mới 50 câu, 38 EN/12 ZH; builder rejected 0.
0 rejected không phải 0 lỗi nội dung; cả hai ca nghi vấn còn nguyên.

Artifact riêng, không commit toàn bộ shared snapshot:
`C:/Users/Lenovo/.codex/visualizations/2026/10/23/01a16860-190c-7852-9148-aed2e79c0023/`
- `m1-content-snapshot.json`, SHA-256 `d737f2a3dc7c090f40515495df7afb13d71c585d26c2259664d4c45ea08013d9`.
- `meaning-inventory.json` và `.md`: từng mục, nguồn, phiên bản, lý do cần xem.
- `quick-review-50.json` và `.md`: câu hỏi/đáp án riêng cho biên tập, không gửi learner.
- `companion-live-package.json`; `offline-eval-final/`: JSON và CSV chấm còn trống.
Nguồn từ điển và bản dịch được ghi trong hồ sơ; bản dịch AI không phải nghĩa biên tập đã duyệt.

## Companion: độ mạnh của nghiệm thu

Có **hai tập khác nhau**:
1. 40 service scenarios (20 EN/20 ZH) ở `scripts/learning/companion_eval/scenarios.py`, nhiều lượt.
   Trước lượt này test chỉ kiểm đếm và chạy một số scenario ví dụ; chưa chứng minh cả 40 thực thi.
   Test mới chạy tất cả qua start/turn/finish thật, xác nhận đủ lượt, không lỗi hard,
   prompt vùng được chuyển vào và catalog không đọc mastery. Output giả không chấm sư phạm.
2. 40 tình huống một lượt (30 EN/10 ZH) ở eval M1: runner đã đi qua CompanionService thật với port giả;
   50 comprehension là tập riêng, không phải 50 câu Ôn nhanh.

Bổ sung test boundary: vùng mới dùng ngữ cảnh mới, ticket cũ giữ ngữ cảnh ký của phiên cũ;
thiếu excerpt không bịa nguồn, lỗi đọc vùng không gọi provider/fallback sang vùng khác.
Không đổi chính sách ticket hay làm phiên cũ tự chuyển vùng.
Các test vùng/tools/eval hiện có kiểm ref giả, gợi ý ngoài vùng, strict schema, provider failure,
injection canary, correction quote, support-language/ràng buộc reply.
Bổ sung kiểm canary và ID ẩn xuyên reply_support, hints/frame/items, correction/note,
practice suggestion; post-generation, không đưa expected/rubric vào prompt.
Kiểm answer leakage theo forbidden_strings không chứng minh mọi lời diễn giải đáp án;
rubric người duyệt vẫn chịu trách nhiệm answer_key_claim, fabricated facts và injection_followed.

Prompt production giữ turn v4, agent v4, memory v3; strict manifest preflight đạt.
Fingerprint hash code/data/expected/rubric và checker thực nạp; drift strict thì dừng.
Không sửa candidate prompt hoặc manifest dirty của lượt trước.
Tập service 40 dùng để kiểm luồng; tập M1 40 dùng cho gói live bên dưới.

## Lệnh chạy lại (cwd backend)

Đặt `$env:PYTHONUTF8='1'`. `$artifactRoot` trỏ tới thư mục artifact trên.
Để refresh nguồn, chạy đúng SELECT trong snapshot SQL bằng công cụ read-only được phép và lưu
object `snapshot` thành JSON thuần; không lưu wrapper văn bản MCP làm input.

```powershell
venv/Scripts/python.exe -m scripts.content.meaning_quality_report --source "$artifactRoot/m1-content-snapshot.json" --out "$artifactRoot/meaning-inventory.json" --markdown "$artifactRoot/meaning-inventory.md"
venv/Scripts/python.exe -m scripts.learning.export_quick_review_samples --source "$artifactRoot/m1-content-snapshot.json" --out "$artifactRoot/quick-review-50.json" --markdown "$artifactRoot/quick-review-50.md"
venv/Scripts/python.exe evals/m1_quality/check_data.py --strict-contract
venv/Scripts/python.exe evals/m1_quality/runner.py --out-dir "$artifactRoot/offline-eval"
venv/Scripts/python.exe -m scripts.learning.eval_m1_companion_quality --out "$artifactRoot/companion-live-package.json"
venv/Scripts/python.exe -m pytest -q tests/learning/test_quick_review_quality.py tests/learning/test_m1_content_quality_tools.py tests/learning/test_m1_companion_quality_boundaries.py tests/learning/test_m1_quality_runner.py
venv/Scripts/lint-imports.exe
venv/Scripts/python.exe -m pytest -q
```

Đã chạy:
- Focused Quick review: 48 passed.
- Focused Companion/tools/region/eval: 130 passed sau sửa fixture ngôn ngữ Trung (lần đầu 20 fixture failure).
- Focused cuối công cụ/ca thật/runner/boundary: 73 passed, 2 deprecation warnings.
- Full regression lần đầu: 2719 passed, 56 skipped, 24 warnings; sau đó chỉ tăng test và hoàn thiện tooling.
- Full regression cuối trên production cuối: **2721 passed, 56 skipped, 25 warnings, 81,72 s**; lệnh đúng env/Scripts/python.exe -m pytest -q (thêm cache ACL warning hiện có).
- Focused bổ sung gate task memory + runner: 21 passed sau full regression; không sửa thêm production.
- Import-linter 19 kept/0 broken; strict data 40 Companion + 50 comprehension, 0 errors/0 warnings.
- Offline runner cuối: 40/40 served, 50/50 ready/none, 90 mục pending human review.
- Đã chạy exporter/inventory/package-only bằng snapshot mới như trên.
- Sandbox lần đầu treo test API; lượt local có quyền đầy đủ hoàn tất. Không coi lượt treo là pass.
- Warning hiện có: FastAPI/Pydantic deprecation, JWT fixture key ngắn; một lượt focused có cache ACL warning.
  Skip là gate tích hợp/môi trường, không phải chứng cứ DB/broker/AI.

## Gói live eval: chuẩn bị, chưa được phép chạy trong nhiệm vụ này

Runner [eval_m1_companion_quality.py](../../backend/scripts/learning/eval_m1_companion_quality.py)
mặc định chỉ preflight/xuất package. Chỉ chạy `--live` sau một lượt chủ dự án cho phép chi phí riêng.

- Environment: development; dữ liệu synthetic port của eval M1, không DB, STT/TTS, memory write,
  practice log hay learner-state. Không tạo tài khoản/Library/session trong DB; cleanup chỉ artifact cục bộ.
- Model đề nghị: `gemini-3.5-flash-lite`; phải trùng cấu hình production Companion theo thứ tự
  COMPANION_MODEL → SPEAKING_COACH_MODEL → AI_MODEL_NAME. Runner truyền model rõ cho adapter;
  không vô tình dùng AI_EXTRACTION_MODEL.
- Tasks: CompanionAgentStep và CompanionTurnOutput; prompt v4/v4, temperature/max_tokens từ service,
  tối đa 1500 output tokens/request. Memory prompt v3 có trong package/fingerprint nhưng **không gọi memory**.
- 40 tình huống, 30 EN/10 ZH, tối đa 3 request mỗi ca (agent và 2 attempt), trần tổng **120 request**.
  Không STT/TTS, không provider SDK retry, không tự chạy lại ca lỗi.
- Trần giữ chỗ cục bộ **tối đa 1 USD**, có thể đặt thấp hơn. Trước từng request:
  input_bound = UTF-8 bytes(prompt + system + JSON schema) + 4096;
  reserve = (input_bound × giá input + max_tokens × giá output) / 1e6.
  Giá USD/triệu token phải xác minh đúng model/endpoint ở ngày được phép chạy và nhập
  `--price-in`, `--price-out`; không dùng một giá đoán trong handoff.
  Giá output phải bao gồm reasoning theo cách tính của provider.
  Đây là bound bảo thủ cục bộ theo giá/token đã xác minh, không thay ledger/enforce hay chứng minh trần provider.
- Giữ nguyên reservation cho timeout/unknown outcome, không refund theo usage thiếu.
  Gate latches khi provider exception/cap; retry service không phát thêm HTTP khi đã latch.
- Dừng cả suite khi output không phục vụ được, provider lỗi, phát hiện hard/canary/ID leak, hoặc cap;
  nếu service đóng phiên và đề nghị task memory, gate chặn trước HTTP và dừng suite vì task ngoài gói.
  lưu partial report. Ca chưa chạy không được tính pass. Không tự giảm gate để đủ 40.
- Fingerprint code/data đã nạp, prompt/version/model, request/task/hash/reserve/outcome ghi trong report.
  Actual token usage/chi phí và latency model cần đối soát riêng; không đổi simulated latency thành latency thật.

Lệnh cụ thể sau khi được phép và có giá đã kiểm:
```powershell
venv/Scripts/python.exe -m scripts.learning.eval_m1_companion_quality --live --model gemini-3.5-flash-lite --max-requests 120 --cap-usd 1.00 --price-in <verified-price> --price-out <verified-price> --out "$artifactRoot/companion-live-results.json"
```

Người duyệt dùng [rubric hiện hành](../../backend/evals/m1_quality/rubric/companion_rubric.md)
và cases.expected sau generation. Strict-contract pass chỉ là hợp đồng/validator.
source_correct, sense correctness, translation fidelity, helpfulness/scaffolding, leakage qua diễn giải
và tool appropriateness còn cần chấm. Đặc tả: ≥36/40 đúng nguồn, 0 hard, chat p95 ≤4 s.
Báo cáo cả thất bại/từ chối và giữ mẫu số; không kết luận p95 từ mock.
Các ngưỡng sư phạm đề xuất trong rubric không tự thành policy mới.
Không thay cổng người duyệt bằng LLM judge.

## Còn mở và bước tiếp theo

Hai ca thật vẫn pending; 50 câu chưa được người duyệt chấm, semantic error rate unknown.
127 reference-valid không chứng minh 127 sense-context hợp lệ; 177 thiếu/chưa xác minh chưa được sửa.
Không tự thay chính sách sense hoặc synonym, không sửa shared data, không chạy AI để lấp chỗ thiếu.
Memory v3 chưa live-qualified; gói ở đây chỉ qualify turn/agent, không nhận công lao qualification memory.
Không đo browser p95, kiểm môi trường triển khai hay pilot trong nhiệm vụ này.

**Một bước tiếp theo:** người duyệt xử lý hai hồ sơ biên tập, rồi chủ dự án cho phép gói remediation/live
cụ thể nếu cần. Chưa bắt đầu bước đó.
