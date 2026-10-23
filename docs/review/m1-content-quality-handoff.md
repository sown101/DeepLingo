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

## Bổ sung phục hồi runner live — offline, sau cbe3974

Phạm vi bổ sung chỉ là tooling/eval, không đổi production application, schema, policy hoặc dữ liệu.
Hai hồ sơ contraction và find out/uncover vẫn pending. Không chờ chúng để làm recovery;
không gọi AI/dev, không push. Baseline HEAD lúc bắt đầu là cbe3974; giữ các file dirty của agent khác.

Các file sở hữu của bổ sung:
- `scripts/learning/companion_eval/evidence.py` (mới): lưu bền/đọc lại bằng chứng.
- `scripts/learning/eval_m1_companion_quality.py`: bắt buộc evidence trước send, outcome từng request,
  CLI inspect, cấu hình/fingerprint và cổng ngăn reset/replay.
- `evals/m1_quality/runner.py`: thêm hash file evidence vào execution fingerprint.
- `tests/learning/test_companion_eval_evidence.py` (mới), `test_m1_content_quality_tools.py`
  (budget tests dùng evidence thật trên đĩa và output schema hợp lệ).
- Báo cáo bàn giao này. Không sửa hồ sơ editorial hoặc file ledger/enforce/Claude.

### Thứ tự ghi và gửi

1. `--out` cần thư mục cha có sẵn, chưa tồn tại file output. Run ID là UUID, được sinh khi bỏ
   `--run-id`. Thư mục `<out-parent>/companion-evidence/<run-id>` được tạo độc quyền;
   ID cũ bị từ chối ngay cả khi run chưa gửi request nào hoặc chưa ghi xong identity.
2. Ghi `identity.json`: run ID, thời điểm, model/endpoint (không credential/query), timeout,
   SDK retry=0, fingerprint code/data/rubric, prompt versions, trần request/USD và giá token.
   Ghi snapshot báo cáo ban đầu, output pointer, đọc lại identity từ đĩa. Bất kỳ lỗi nào
   dừng trước khi khởi tạo provider; không coi run dang dở là một run mới ngân sách 0.
3. Trước mỗi lần gọi provider: ghi `request-NNNNNN.reserved.json` với run/case/task,
   prompt/system/schema hashes, input bound/max_tokens/temperature, reservation và timestamp.
   Ghi xong và fsync/publish thành công mới gửi. Lỗi ghi latches gate; service retry không gửi tiếp.
4. Ngay sau request: ghi `request-NNNNNN.outcome.json`. Output structured hợp schema được lưu
   với `returned`; schema sai ghi `invalid_output`, loại lỗi/category an toàn, không raw error body.
   Timeout/mất phản hồi ghi `unknown`; process chết cứng không có outcome thì reader tự coi
   reservation đó là `unknown`. Tất cả đều giữ nguyên reservation, không refund theo outcome.
   `returned` chỉ nói schema đã parse; chưa chứng minh qua grounding/service/human quality.
5. Xong ca ghi `case-NNNNNN.json`, rồi `report-NNNNNN.json`. Kết thúc suite ghi `terminal.json`.
   Báo cáo là các snapshot bất biến riêng biệt; `--out` của live nay là pointer bất biến tới
   thư mục evidence, không còn là file JSON bị ghi đè sau mỗi ca.

Mỗi JSON được ghi vào temp cùng thư mục, flush + fsync, rồi publish bằng hard link độc quyền
(thất bại nếu tên đích đã tồn tại). Reader không đọc temp/chấp nhận JSON dở.
Filesystem không hỗ trợ hard link thì fail closed, không fallback sang ghi đè.
Nếu ghi outcome hoặc report thất bại sau send, reservation đã lưu vẫn còn; reader dựng lại từ
từng request/case, không phụ thuộc report snapshot cuối có mới hay không.
Output/model constructor lỗi trước gửi có thể để lại một run chưa có terminal; vẫn giữ run ID đã claim.

### Sau gián đoạn: chỉ inspect

`--inspect <evidence-directory>` chỉ đọc file, không dựng model, không gọi provider, không sửa
snapshot, không tự chạy lại ca/request hoặc mở lại ngân sách. Kết quả gồm identity, tổng request,
tổng reservation tính lại từ đĩa, từng outcome/output, ca đã xong/ca dở và terminal nếu có.
Thử khởi tạo gate trên run đã có request/ca/terminal bị từ chối; CLI cũng không mở lại ID cũ.
Identity thiếu/hỏng hoặc record không nhất quán báo lỗi, không trả một ngân sách mới bằng 0.

Không có lệnh resume. Sau timeout/unknown, giữ toàn bộ thư mục để đối soát, không tự cấp run ID mới
nhằm chạy lại cùng phần việc. Muốn thực hiện một lượt mới cần gói/quyền live riêng; không gộp hay
xóa unknown reservation của lượt trước. Chống tái sử dụng ID được thực thi trong cùng output root;
đây không phải registry toàn cục giữa máy, thư mục gốc hay các bản sao filesystem.

Ví dụ chuẩn bị gói mới, vẫn offline:
```powershell
$packageId = [guid]::NewGuid().ToString()
venv/Scripts/python.exe -m scripts.learning.eval_m1_companion_quality --out "$artifactRoot/companion-package-$packageId.json"
```

Khi có quyền live riêng: thêm `--run-id <UUID mới>` và chọn `--out` chưa tồn tại vào lệnh live phía trên.
Giữ trần 120 request/1 USD reservation, giá được xác minh và các điều kiện dừng cũ.
Đọc lại bằng chứng sau đó (không gọi AI):
```powershell
venv/Scripts/python.exe -m scripts.learning.eval_m1_companion_quality --inspect "$artifactRoot/companion-evidence/<run UUID>"
```

Tên output trong các lệnh lịch sử ở phần trước phải đổi cho mỗi gói/run mới.
Không ghi đè artifact cũ. Hai package recovery đã xuất riêng trong thư mục artifact;
bản cuối là `companion-live-recovery-final-package.json`, không phải một lượt live.

### Kiểm chứng và giới hạn bằng chứng

Đã chạy mới:
- Focused fault/tool/runner lần đầu: 31 passed.
- Toàn bộ `tests/learning`: 753 passed, 3 warnings (trước hai test fsync/checkpoint cuối).
- Focused cuối: 35 passed; gồm lỗi ghi ban đầu trước model constructor, lỗi reservation/fsync trước
  send, process con `os._exit(23)` sau send giả trước response, dừng giữa ca, timeout, output sai,
  lỗi ghi outcome, lỗi checkpoint, report atomic/no-overwrite, reuse run ID/output, giới hạn khác
  identity, inspect không reset và run claim thiếu identity.
- `venv/Scripts/lint-imports.exe`: 19 kept, 0 broken.
- `venv/Scripts/python.exe evals/m1_quality/check_data.py --strict-contract`: 40/50, 0 lỗi/warning.
- Package-only được xuất bằng CLI; không chạy `--live`.
- Không chạy full backend lại trong bổ sung tooling này; kết quả full backend phía trước là của cbe3974,
  không nhận là kết quả mới. Không có thay đổi production application.

Lệnh focused:
```powershell
venv/Scripts/python.exe -m pytest -q tests/learning/test_companion_eval_evidence.py tests/learning/test_m1_content_quality_tools.py tests/learning/test_m1_quality_runner.py -p no:cacheprovider
venv/Scripts/python.exe -m pytest -q tests/learning -p no:cacheprovider
```

Bằng chứng này kiểm chứng lỗi ghi/process bị ngắt trên filesystem local có hard link.
Chưa qualify mất điện, hỏng ổ đĩa, network filesystem hoặc nhiều máy đồng thời.
Trên POSIX có fsync thư mục; trên Windows file được fsync nhưng độ bền directory entry khi mất điện
chưa được chứng minh. Không tuyên bố exactly-once HTTP hay biết provider đã tính phí từ một reservation.
Temp đã ghi nhưng chưa publish không phải reservation có thể gửi; temp có thể còn sau process chết.
Không tự xóa bằng chứng không rõ kết quả. Actual token usage/chi phí và phản hồi model thật vẫn chưa đo.

Bước tiếp theo liên quan runner: chủ dự án xem gói đã cập nhật và cho phép một lượt live riêng nếu muốn.
Chưa thực hiện bước đó; hai quyết định biên tập vẫn độc lập và pending.


## Gói nghiệm thu toàn luồng M1 — bổ sung 2026-10-24

**Gói chuẩn bị offline đã có; nghiệm thu M1 trên dev chưa được chạy.** Quick review không AI chỉ là
smoke môi trường, không thay thế workspace, Companion, Dictation, Shadowing, Câu hỏi, summary,
kiểm tra chất lượng nội dung hoặc phép đo độ trễ. Không push, deploy, ghi dev, gọi AI hoặc bật enforce
trong lượt này. Hai hồ sơ contraction / find out vẫn **pending**, giữ nguyên quyết định biên tập.

### Entry và phạm vi thật

- [Entry toàn luồng](../../deeplingo_web/scripts/e2e_m1_acceptance.mjs) dùng chính
  [helper hiện có](../../deeplingo_web/scripts/m1_runtime_helpers.mjs), buộc `tool=all`:
  đăng nhập → thêm video → chọn vùng → lưu từ qua occurrence → Dictation → Shadowing →
  Câu hỏi → mở Companion → gửi audio → **chờ POST companion/finish** → summary → Quick review.
  Summary phải xác nhận completed và đếm cả bốn công cụ. Không tự bỏ công cụ khi thiếu provider/dữ liệu.
- [Entry Quick review riêng](../../deeplingo_web/scripts/e2e_quick_review_smoke.mjs) không gọi
  `runHarness`, import video, admission vùng, lookup hoặc Companion; không đọc
  `E2E_AI_LIMIT_EVIDENCE`. Nó dùng lại `quickReview()` với kiểm tra chặt và checkpoint.
- [Chuẩn bị/cleanup learner](../../backend/scripts/learning/quick_review_smoke.py) tái sử dụng
  guard và hàm xóa learner của `e2e_learner.py`, cộng preflight dữ liệu, bằng chứng trước cleanup
  và readback. Không sửa hoặc commit ba wrapper/helper đang dirty của người khác.
- [Bằng chứng runtime dùng chung](../../deeplingo_web/scripts/m1_smoke_evidence.mjs) không đọc HEAD
  để suy ra revision triển khai. Các file báo cáo được xuất nguyên tử, fsync file và không ghi đè.

Contract API tạo Quick review không nhận batch_size. Server mặc định 10, tối đa 20, chỉ cấp câu đủ
dữ liệu. Smoke riêng lưu đúng một Concept vào learner mới; nó chứng minh ít nhất một chuỗi
MCQ → UUID/Attempt receipt → assessment → server completion, **ghi đúng toàn bộ số câu server cấp**.
Nếu server cấp nhiều câu, runner hoàn thành lô thực đó, không gọi nó là phép thử “API lô một câu”.
Assertion kiểm tra session/count, từng activity/Attempt/Assessment/application; readback còn yêu cầu
ReviewState đầu tiên của đúng Concept, mode concept_to_meaning, version 1 và mastery/skills không đổi
so với baseline sau initialize. Không đọc đáp án ẩn để chọn câu trả lời.

### Dữ liệu cho smoke riêng và bằng chứng còn thiếu

Setup chỉ ghi qua Auth admin và API learner có Bearer JWT:
`initialize`, `language-profile`, rồi `words` với source=dictionary. Không POST REST để seed
ReviewState/Attempt/mastery, không giả Library ownership. Preflight chỉ đọc, tìm Concept đã tồn tại có
đúng identity từ điển, metadata entry/sense, supports link sẵn có, bản dịch support đã lưu và pool
nhiễu dùng được với production builder. Không có ứng viên thì xuất lý do cụ thể và **không tạo Auth user**.
Có thể chỉ định recipe.concept_id; bỏ trường này thì tìm trong tối đa 200 ứng viên có binding.
Kết quả bị cắt/truy vấn lỗi là lỗi/unknown, không được báo là “không có lỗi”.

Snapshot được dùng lại có observed_at **2026-10-23T17:51:07+07:00**. Tính lại từ snapshot:
304 occurrence; 127 tham chiếu hợp lệ; 124 chưa xác minh; 53 thiếu enrichment; tỷ lệ lỗi ngữ nghĩa null.
Có 241 Concept occurrence riêng biệt, **0 Concept có đủ hai metadata entry/sense** cho đường
dictionary-save của smoke riêng, và 109 bản dịch trong pool. Snapshot không kiểm kê mọi Concept
toàn DB; **chưa biết** dev hiện có ứng viên dictionary-save ngoài snapshot hay không.
Đây là thiếu dữ liệu cụ thể, không phải kết luận toàn DB rỗng hoặc nội dung đúng.
Preflight trên đích sau khi được phép sẽ tự chọn ứng viên sẵn có hoặc báo chính xác phần thiếu;
runner không tự tạo/biên tập shared Concept để vượt qua.

Save dictionary vẫn thực hiện upsert supports link đã có theo implementation hiện hành.
Preflight buộc tuple đó đã tồn tại; sau save so hash Concept/entry/links và dừng nếu thay đổi.
Đây là một upsert idempotent vào link shared, không phải lời hứa “không phát sinh SQL UPDATE”.
Không tạo nghĩa, dịch nghĩa, sửa sense hoặc cleanup shared content.

### Danh tính đích khi chạy sau này

Cần receipt `docker inspect <API-container>` lấy từ **host đang triển khai**, kèm thời điểm quan sát
UTC trong vòng 24 giờ và xác nhận của người vận hành rằng container đó phục vụ API origin đã chọn.
Giữ raw inspect ngoài source vì có thể chứa secrets. Runner chỉ xuất container ID, image digest,
revision từ OCI label nếu có (thiếu thì unknown), hash receipt và hai env đích không bí mật
(environment/project); không xuất env còn lại. Binding origin → container là chứng nhận của người
vận hành, chưa phải attestation mật mã hay một revision endpoint được server ký.

Runner kiểm tra local build record/source/dist khớp nhau, tải từng file dist từ web origin thật
và so byte hash, rồi ghi hash /health và /openapi.json từ API origin thật; /health phải là
healthy/development. Build config phải khớp API/Supabase đích. Web được định danh bằng artifact;
web revision có thể unknown. HEAD local chỉ mô tả checkout của công cụ, không chứng minh bản triển khai.
Receipt giả lập trong test không phải receipt vận hành. Chưa thu receipt triển khai trong lượt này.

### Lệnh có thể chạy ngay: offline, không dev/AI

PowerShell; đặt artifactRoot vào thư mục bằng chứng riêng ngoài source, chưa có output cùng tên.
Các lệnh dưới dùng backend venv. Thư mục test nên ngắn để tránh MAX_PATH trên Windows.

```powershell
# D:\DeepLingo\backend
$artifactRoot = 'C:/Users/Lenovo/.codex/visualizations/2026/10/23/01a16860-190c-7852-9148-aed2e79c0023'
venv/Scripts/python.exe -m scripts.content.meaning_quality_report --source "$artifactRoot/m1-content-snapshot.json" --out "$artifactRoot/inventory-NEW.json" --markdown "$artifactRoot/inventory-NEW.md"
venv/Scripts/python.exe -m scripts.learning.export_quick_review_samples --source "$artifactRoot/m1-content-snapshot.json" --out "$artifactRoot/sample-NEW.json" --markdown "$artifactRoot/sample-NEW.md"
venv/Scripts/python.exe evals/m1_quality/check_data.py --strict-contract
venv/Scripts/python.exe evals/m1_quality/runner.py --out-dir "$artifactRoot/eval-NEW"
venv/Scripts/python.exe -m scripts.learning.eval_m1_companion_quality --out "$artifactRoot/companion-package-NEW.json"

venv/Scripts/python.exe -m pytest -q tests/learning/test_quick_review_smoke.py tests/learning/test_m1_web_call_path.py tests/learning/test_quick_review_end_to_end.py tests/assessment/test_quick_review_application.py tests/learning/test_companion_eval_evidence.py tests/learning/test_m1_companion_quality_boundaries.py tests/learning/test_m1_quality_runner.py tests/architecture/test_import_boundaries.py -p no:cacheprovider --basetemp=D:/DeepLingo/backend/.qualification_runs/NEW-SHORT-ID

# D:\DeepLingo\deeplingo_web — chỉ sau thay đổi cuối của verification inputs
npm run release:gates
npm run manifest:release
```

Không cần build lại khi build-input/dist còn khớp record. Nếu src/package/build config đổi, chạy
`npm run build:release` trước gates. Đổi e2e/scripts thì chạy lại gates rồi manifest, không tái dùng
receipt cũ. Không gộp kết quả deterministic vào live.

### Lệnh smoke dev riêng: đã chuẩn bị, CHƯA được chạy/cho phép ở lượt này

1. Sao chép [config mẫu](../../deeplingo_web/scripts/quick_review_smoke.config.example.json) ra thư mục
   riêng; thay web_origin thật, API/Supabase đích đã được duyệt, UUID mới, đường dẫn raw inspect từ host
   triển khai và backend_observed_at. Chọn en/vi hoặc zh/vi; không dùng config mẫu như receipt.
2. Guard hiện có yêu cầu ENVIRONMENT=development, ALLOW_TEST_SEEDING=true,
   SMOKE_EXPECTED_SUPABASE_PROJECT_REF trùng chính xác và service role trong backend config.
   Các biến này không tự cấp quyền chạy dev. Không đổi env/deploy để đạt guard trong gói chuẩn bị này.
3. Sau khi chủ dự án cho phép đúng đích và tác động bên dưới, dùng:

```powershell
# backend cwd: preflight chỉ đọc, vẫn là request thật tới dev nên cần quyền riêng
venv/Scripts/python.exe -m scripts.learning.quick_review_smoke preflight --config C:/private/m1/qr.json --run-dir C:/private/m1/preflight

# web cwd: tự setup → browser → server readback → lưu bằng chứng → cleanup/readback
$env:DEEPLINGO_E2E_PYTHON = 'D:/DeepLingo/backend/venv/Scripts/python.exe'
node scripts/e2e_quick_review_smoke.mjs --config C:/private/m1/qr.json --out C:/private/m1/qr-RUN-UUID --allow-dev-write

# Chỉ phục hồi cleanup; không tự phát lại Attempt hoặc chạy lại ca
node scripts/e2e_quick_review_smoke.mjs --config C:/private/m1/qr.json --out C:/private/m1/qr-RUN-UUID --allow-dev-write --cleanup
```

Không có --allow-dev-write thì entry từ chối trước request. Run/out đã dùng trong cùng kho bằng chứng bị từ chối; không đổi output root, xóa
receipt/lock để chạy lại cùng ID. Sau gián đoạn đọc run/setup-intent/learner/send/receive/checkpoint/
server-readback/report từ đĩa trước; send thiếu receive vẫn unknown. Không phải cơ chế tự resume.
Không tự lặp request tạo Auth user bị mất phản hồi: cleanup có thể đối soát email/run marker đã lưu trước send.

**Tác động dự kiến của một smoke riêng khi sau này được phép:**

- Tạo đúng một Auth disposable; API initialize tạo profile và trạng thái khởi tạo skill theo contract,
  language-profile ghi preferences. Khởi tạo skill là tác động của API onboarding, không phải tác động MCQ.
- Lưu một saved_concept qua API dictionary-save vào Concept đã có; upsert link như mô tả trên.
  Không import/associate video, không admission, lookup, speech, worker hoặc Companion.
- Một learning_session và số session_activities thực tế 1..20; mỗi câu đã trả lời có một keyed Attempt,
  Assessment và application. Một ReviewState concept_to_meaning version 1 cho từ mới; review event do
  commit server hiện hành quyết định. Không gửi score/rating/target state từ runner.
- Home/profile/preview/next và admin readback là đọc; GET next có semantics server-materialization,
  không được khái quát là GET thuần ở mọi API.
- 0 model/STT/TTS/PA application calls trên các branch đã truy nguồn. Fence chặn request API khác và
  host khác, service worker bị chặn. Đây không phải trần chi phí provider hay proof rằng revision
  backend bất kỳ không thể đổi hành vi; cần receipt runtime và đối chiếu source khi chạy.
- Cleanup xóa learner-owned associations/state và Auth đó, không xóa videos, transcripts, occurrences,
  Concepts, dictionary entries, sense translations hoặc region preparation/câu hỏi shared.

### Cleanup cho cả hai entry

Trước delete, ghi snapshot an toàn theo run_id/user_id; không xuất raw learner response, answer payload,
audio, memory text hoặc secrets. Dùng danh sách owner-scoped của helper cũ, rồi readback từng bảng OWNED
trong tool mới, profiles và Auth. Bao gồm workspace/practice/region-request, memory/settings,
looked-up/skips, companion plans/proposals; đối soát assessments/activities/review_events bằng
attempt/session/review IDs đã ghi trước xóa, kể cả khi parent đã mất. Lỗi/limit đọc không có nghĩa là 0.

functional-before-cleanup được lưu trước delete. Cleanup có thư mục attempt riêng và status riêng;
functional=passed nhưng cleanup=failed vẫn là lượt fail. Chỉ xóa state credentials sau khi readback sạch.
Nếu process dừng trong cleanup, giữ credentials/bằng chứng và chạy explicit cleanup, không chạy lại
học/provider. Không khẳng định sạch provider-side logs hoặc bảng ngoài danh sách kiểm tra.
Trên Windows fsync file + atomic link chưa chứng minh bền qua mất điện; dùng output path ngắn, filesystem
hỗ trợ hard link. Không ghi được bằng chứng thì không gửi/xóa bước tiếp theo.

Toàn luồng dùng cleanup-web với đúng state của helper cũ; kiểm tra UUID/email và Auth disposable marker
trước delete. Nếu cần phục hồi riêng sau lỗi process:
```powershell
# backend cwd, khi cleanup dev đã được phép
venv/Scripts/python.exe -m scripts.learning.quick_review_smoke cleanup-web --config C:/private/m1/full.json.evidence/cleanup-config.json --run-dir C:/private/m1/full.json.evidence --allow-dev-write
```
Entry full dùng setup-web của tool mới, cùng hàm create_disposable với Quick review: lưu email/run ID
và private state trước Auth POST, ghi receipt user ID rồi xuất ready state. Onboarding và nội dung vẫn
do UI/API learner xử lý. Run ID đã dùng trong cùng kho setup không tạo Auth lần nữa. Unknown create giữ nguyên intent;
cleanup-web đối soát exact email/run marker hoặc receipt ID, không POST tạo lại user. Cleanup sạch mới
xóa cả intent credentials và ready credentials. Helper Auth cũ vẫn được giữ nguyên cho caller cũ,
không phải entry setup được khuyến nghị của gói này.
Nếu setup-web mất phản hồi, dùng cleanup-web với chính full-config.json và --run-dir trỏ kho full-setup-UUID;
tool tự đọc setup-intent.json khi config chưa có state_path. Đây là cleanup/reconciliation, không chạy lại setup.

### Toàn luồng M1 và dependency gửi Claude

Không thu hẹp nghiệm thu thành smoke riêng. Sau quyền dev/AI và runtime coverage được chứng minh,
entry toàn luồng đã có lệnh thực thi sau (hiện **blocked**, không chạy bằng file khai báo tự tạo):

```powershell
# web cwd; các giá trị phải là receipt/asset đã được duyệt trên đúng đích
$env:DEEPLINGO_E2E_PYTHON = 'D:/DeepLingo/backend/venv/Scripts/python.exe'
$env:E2E_WEB_ORIGIN = '<deployed web origin>'
$env:E2E_RELEASE_ID = 'web-f984f64fc7a2'
$env:E2E_VIDEO_URL = '<approved existing video>'
$env:E2E_SEGMENT_INDEX = '<approved prepared segment index>'
$env:E2E_LANGUAGE = 'en' # lượt khác: zh, state/output/UUID mới
$env:E2E_COMPANION_AUDIO = 'C:/private/m1/approved-speech.wav'
$env:E2E_BACKEND_RUNTIME_INSPECT = 'C:/private/m1/backend-inspect.json'
$env:E2E_BACKEND_OBSERVED_AT = '<UTC capture time>'
$env:E2E_REPORT = 'C:/private/m1/full.json'
# E2E_AI_LIMIT_EVIDENCE chỉ trỏ receipt đã được kiểm chứng; bản thân biến/file không enforce.
# Không tạo file covers để vượt chặn hiện tại.
# full-config.json có schema đích/run_id giống config mẫu, UUID mới; setup chỉ tạo Auth disposable.
# Chạy setup-web từ backend cwd:
Push-Location D:/DeepLingo/backend
D:/DeepLingo/backend/venv/Scripts/python.exe -m scripts.learning.quick_review_smoke setup-web --config C:/private/m1/full-config.json --run-dir C:/private/m1/full-setup-UUID --allow-dev-write
Pop-Location
# Sau đó từ web cwd:
node scripts/e2e_m1_acceptance.mjs '<ready state path returned by setup-web>'
```

Ngoài tác động learner của smoke, full entry thêm learner Library association/workspace/position/region,
lưu từ occurrence và các practice events; Shadowing dùng Azure pronunciation, Companion dùng text/STT/
TTS và có thể memory nếu consent. Video import/region admission có thể dispatch worker và ghi shared
preparation nếu không reuse được đúng transcript/range/support/preparation version. Không được hứa
“video có sẵn nên không có AI”. Dừng trước live nếu chưa bao phủ dispatch đó.

Yêu cầu dependency cụ thể cho Claude/owner ngân sách, dựa trên đường gọi trong phần web handoff:

| Đường cần bao phủ | Điều cần Claude cung cấp trước full live |
| --- | --- |
| Import/admission → API/worker | runtime image/config và scope thực đang được wiring; cache key/reuse receipt cho video/vùng đã chọn; giới hạn cả transcript/preparation khi có dispatch |
| Companion text/STT/finish | limiter tại transport/provider thực của API, task/model/endpoint, retry bound, input/output bound; không dùng cap của script trial làm cap web |
| Azure TTS và Shadowing PA | egress/duration/retry/spend limit thực trên hai client speech riêng; text transport không bao phủ chúng |
| Đối soát gián đoạn | run/call correlation, reserve/settle/unknown readback và điều kiện dừng; không xóa unknown để đặt ngân sách lại |
| Phạm vi chưa có cơ chế | ghi rõ đường chưa bảo vệ; đề xuất một lượt EN rồi một lượt ZH sau khi đã có giới hạn, không tự mở batch 20 lượt latency |

Một open + một learner turn có bound ở tầng application: tối đa 2 opening text attempts + 1 STT +
tối đa 3 agent/plain/fallback text attempts, tối đa 2 TTS; all-tools thêm 1 PA assessment application call.
Đây không phải số HTTP tối đa hay USD cap của speech SDK. Memory/worker và retry bên ngoài cần tính riêng.
Không bật consent trong script. Giá/model/speech config của runtime chưa có receipt, nên chi phí full
live là **unknown**, không ghi 0 USD. Chưa sửa ledger/enforce hoặc xây budget framework mới.

Không có tool nhắn trực tiếp Claude trong phiên này; phần dependency này là bản bàn giao để chuyển
Claude, **chưa phải xác nhận đã phối hợp xong**. Receipt hiện có của trial script không đủ để đóng dependency.

Bộ model eval text hiện có vẫn độc lập: 40 ca, model package gemini-3.5-flash-lite, turn/agent v4,
memory v3 (memory không được gọi), tối đa 120 request / 1 USD worst-case reservation, chỉ sau
xác minh giá và quyền AI riêng. Giữ nguyên runner phục hồi của 12c1b90 và lệnh inspect;
cap này không chuyển sang web/worker/speech. Strict-contract pass không thay chấm grounding,
an toàn và sư phạm của người duyệt. Full latency vẫn cần đủ mẫu theo spec; chưa có mẫu live mới.

### Kết quả và artifact của lượt này

- Một lượt release:gates cuối trên web inputs cuối: typecheck đạt; **389 unit, 29 Node, 52 browser đạt**;
  bundle 112.4 KiB gzip trong trần 115; audit 27 dist files đạt. Sau đó sinh manifest:
  **ready_for_staging**, **live=blocked**. Đây là trạng thái web offline, không phải M1 đã nghiệm thu.
- Candidate vẫn web-f984f64fc7a2; build hash f984f64fc7a2664a4f63636dbe96fa822453172db19fe251a5210c81548a9e3e;
  dist cf791b777c1e647a81eb6a5c98bf33aeddc208ceb7902962e389a73e41856c42 (27 file);
  verification e96b2ccebdcc2eab85346352c50a20983a86f64f26dd850661083e355e111e1e.
  Build inputs/dist không đổi; không build lại để thay chứng cứ revision đã triển khai.
- Backend focused cuối: **130 passed**, 2 deprecation warnings; gồm import-boundary tests.
  Không sửa production backend/React/schema/provider, nên không chạy full backend thay cho focused.
  File helper backend SHA-256: 5e8fda66b83a0a9446743b61c4151153b044618efb40a8abe0e95397eafc01d5.
- Strict data preflight 40 Companion/50 region items: 0 errors/warnings. Offline service runner
  40/40 served, 50/50 ready/none; **90 mục human review pending**. Fingerprint
  54d30fac8c382cb295fc416f8e094904ebbfc2d3b67fe06a2f98000e56dc6103 thuộc candidate dirty hiện tại,
  bao gồm prompt/eval assets của owner khác, không tự nhận các file đó là phần commit này.
- Bộ mẫu xuất lại giữ **50 = 38 EN + 12 ZH**, semantic_error_rate=null và human_acceptance=pending.
  Hai hồ sơ chưa đổi. Không suy 127 reference hợp lệ thành 127 nghĩa đúng.
- Có lượt test ban đầu lỗi quyền hard link trong sandbox, rồi lỗi MAX_PATH khi đặt nested evidence ở
  visualization path dài; đã chạy lại trong đường dẫn ngắn với cùng assertions và đạt. Không nới test.
  Browser all-tools bắt được lỗi mã hóa nhãn nút trong script; đã sửa và cả focused/final gate đạt.

Artifact riêng ngoài source nằm dưới artifactRoot ở trên:
`m1-release-gates-final-20261024.log`, `m1-acceptance-offline-20261024/`,
`m1-companion-package-20261024.json`, `m1-inventory-20261024.{json,md}`,
`m1-sample-50-20261024.{json,md}`. Manifest/build/gate receipts hiện tại ở `deeplingo_web/release/`,
không commit secrets, raw runtime inspect, credential state, snapshot hoặc learner data.
Bản chụp release receipts và chỉ mục máy đọc được: m1-acceptance-release-20261024/
và m1-acceptance-index-20261024.json dưới artifactRoot.

File sở hữu của commit bổ sung: hai file backend quick_review_smoke (script/test), bảy file web
(helper hiện có, common evidence, hai entry, Node tests, config example, browser spec), và hai handoff
nội dung/web. Không stage baseline dirty của Claude/Codex/Antigravity. Commit ghi ở lịch sử Git,
không push. Sau checkout/commit owner khác làm đổi fingerprint thì sinh lại package tương ứng.

Việc còn chờ: quyền/receipt/runtime data cho smoke dev; coverage ngân sách
cho toàn luồng; real speech/model/DB/cleanup proof; human chấm 50 câu/Companion/region questions;
đủ mẫu latency. Pilot người học ngoài vẫn ngoài nhiệm vụ đã giao. Bước tiếp theo liên quan là owner
ngân sách trả lời bảng dependency và cho phép preflight dữ liệu/receipt trên đúng dev; chưa thực hiện.
