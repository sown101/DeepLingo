# M2.2 phần 3 — kế hoạch benchmark video dài (chờ duyệt)

Đề xuất 2026-10-20, **chưa duyệt, chưa chạy**. Mục đích: đủ bằng chứng để đổi mặc định
`CONTENT_MAX_VIDEO_SECONDS` từ 900 lên 3600 theo D5 và sửa đổi 2026-10-20 của
[ADR-016](../architecture/adr/016-gemini-youtube-transcription-source.md) mục 8. Tới khi đạt, giới hạn
15 phút là trạng thái tạm, M2.2 chưa hoàn tất phần video dài. **Cập nhật 2026-10-21:** chủ dự án chấp nhận A + B + C-local, mặc định trong code là 1200 s (20 phút); môi trường dùng thật giữ 900 tới khi C-dev đạt; 60 phút chưa mở.

Gói xin duyệt lần này **chỉ là pha A** (mục 3). Pha B và pha C là các cổng sau, mỗi cổng duyệt riêng.

## 1. Phạm vi và môi trường

- Máy dev; không staging, không production, không deploy. Pha A không ghi DB nào.
- Model và prompt giữ nguyên: `gemini-3.6-flash` (mặc định của ADR-016, cũng là giá trị trong
  [runbook staging](../runbooks/gcp-staging.md)), prompt `youtube-transcription-v1`, clip 60 giây, 4 clip song song,
  2 lần thử mỗi clip, deadline `AI_TRANSCRIPTION_DEADLINE_SECONDS` 900 giây, thinking theo
  `AI_TRANSCRIPTION_THINKING_LEVEL` của máy chạy (để trống thì model dùng mức mặc định). **Không đổi** lease (2100 s),
  time limit task (1500/1800 s), số lần thử hay mặc định 15 phút.
- Harness: [`backend/scripts/content/benchmark_long_video.py`](../../backend/scripts/content/benchmark_long_video.py),
  test offline `backend/tests/content/test_benchmark_long_video.py`. Không có `--execute` thì chỉ in chi phí xấu nhất,
  không gửi request. Kết quả ra thư mục ngoài repo (script từ chối thư mục trong repo).

## 2. Video mẫu (tiếng Anh; tiếng Trung để đợt riêng)

Tham chiếu đọc từ `public.subtitles` đã cache trên DB dev (chỉ đọc, không gọi YouTube, như vòng 2 của ADR-016), xuất ra
file JSON ngoài repo. **Kiểm tra 2026-10-20** (chỉ đọc chữ, không nghe âm thanh: máy chạy không nghe được video và không
có khóa YouTube Data API để đọc loại track): phụ đề người làm có dấu câu và viết hoa đầu câu, không chồng thời gian,
không có "um/uh"; phụ đề tự động của YouTube thì ngược lại (không dấu câu, đoạn chồng nhau, từ đệm, nghe nhầm).

| Khóa | Video | Độ dài | Đoạn / từ | Đoạn kết thúc bằng dấu câu | Chồng thời gian | um/uh | Kết luận |
|---|---|---|---|---|---|---|---|
| en-5 | `Af4kqQ8hdhE` (BBC 6 Minute English) | 368 s | 73 / 1 008 | 96% | 0 | 1 | dùng |
| en-10 | `_TF8AX-ktEk` (wrinkle-free clothes) | 630 s | 134 / 2 039 | 100% | 0 | 0 | dùng |
| ~~en-20~~ | ~~`tnBQmEqBCY0` (Elon Musk)~~ | 1173 s | 141 / 3 235 | 0% | 140 | có | **loại**: phụ đề tự động ("next to go musk") |
| en-20 | `Si2g7nl-B08` (7 Deadly Epidemics) | 1021 s | 172 | 98% | 0 | 0 | dùng, thay `tnBQmEqBCY0` |
| en-60 | `B-yFC4n6nfA` (The Man Who Stole The Moon…) | 3516 s | 625 / 10 091 | 91% | 0 | 0 | dùng, chạy 2 lượt (`en-60`, `en-60-run2`) |

Dự phòng nếu một video lỗi vì lý do không thuộc model (video bị gỡ, riêng tư): en-5 `D98UJl6Ea6o` (361 s, 95%, 0 chồng);
en-20 `VbeM8Lf7s5A` (1090 s, 74%, 0 chồng); en-60 `MiUHjLxm3V0` (3291 s, 88%, 0 chồng). Đã loại vì giống phụ đề tự động:
`BbYlh1lffKw`, `JCY1P0s7Xic`, `lhugwz26kUc`, `v9gVu5TQyUM` (nhiều đoạn chồng thời gian, dấu câu thấp, có từ đệm).
Không đổi video giữa chừng vì điểm thấp: video có điểm thấp là kết quả.

Kiểm tra tham chiếu qua bộ chấm: mỗi tham chiếu so với chính nó đạt F1 100%, WER 0%; WER chính xác của video 60 phút
chạy ~28 s. Bộ chấm coi dấu nháy cong và thẳng là một (`weren’t` = `weren't`), vì `_TF8AX-ktEk` và `B-yFC4n6nfA` dùng
nháy cong.

**Còn lại chưa kiểm:** chưa so chữ với âm thanh. Phụ đề người làm vẫn có thể được biên tập lược bớt; nếu một video
có recall thấp mà precision cao, xem lại tham chiếu trước khi kết luận model.

**Tiếng Trung để đợt riêng** (cache dev chỉ có hai video zh ngắn, tiêu đề tiếng Việt, mật độ chữ 4 ký tự/s, có thể lẫn
tiếng Việt). Kết quả pha A chỉ xác nhận tiếng Anh, chưa đủ để nói video dài đạt cho cả hai ngôn ngữ.

## 3. Các pha và bằng chứng mỗi pha

| Pha | Chạy gì | Chứng minh được | Không chứng minh được | Trần chi phí |
|---|---|---|---|---|
| **A** (gói này) | harness gọi thẳng adapter production, không ghi DB | độ chính xác, thời gian transcription so với deadline 900 s, chi phí thật, tỉ lệ request phải thử lại | lưu transcript dài, chuẩn bị vùng, Celery, lease, claim/retry | cứng (mục 4) |
| **B** (duyệt riêng) | [`benchmark_phase_b.py`](../../backend/scripts/content/benchmark_phase_b.py): import thật qua `LearnerLibraryService.import_video`, thân task transcript, chuẩn bị video và chuẩn bị vùng gọi trực tiếp trong tiến trình (claim, RPC lease, store có fence, service đều của production; publish lên broker thay bằng bộ ghi), vùng 2 phút cuối chọn qua `VideoWorkspaceService.save_region`; ghi DB dev | thời gian từng bước so với soft limit 1500 s; transcript dài được lưu (số đoạn, khoảng trống lớn nhất, nguồn `ai`); vùng cuối video `ready`/`no_content` và số occurrence nằm trong vùng ≥ `usable_count` | Celery (time limit thật, `SoftTimeLimitExceeded`), lease giữ bởi worker thật và gia hạn, Beat, redispatch, 4 lượt claim và retry của ADR-012 | cứng: cổng egress cài trên `httpx.HTTPTransport` cho cả tiến trình; gọi Gemini (native và OpenAI-compatible) dành trước theo giá xấu nhất của model; Supabase dev và YouTube Data API `videos` đi qua không tính tiền; host hay endpoint khác, kể cả mọi lời gọi `requests`, bị từ chối trước khi gửi |
| **C** (cổng còn thiếu) | nhập thật qua API + worker Celery | đúng các mục B không chứng minh được | — | **không có trần cứng**: worker dùng adapter production, không qua sổ ngân sách; chặn trên chỉ là số request theo code, 4 claim × (60 clip × 2 + 6 nhận diện ngôn ngữ) = 504 request cho video 60 phút |

Đổi mặc định lên 3600 cần cả A và B đạt, và C hoặc một lý do được duyệt để bỏ C. Đề xuất làm C ở cổng triển khai dev hoặc
pilot có worker thật, với một video 60 phút duy nhất và giới hạn chi tiêu đặt phía Google (nếu tài khoản có).

**Số request pha A:** 7 + 11 + 18 + 59 + 59 = 154 clip, tức 154 request nếu không phải thử lại, tối đa 308. Chỉ bật
tiếng Anh nên không có request nhận diện ngôn ngữ.

## 4. Ngân sách pha A

Giá và giới hạn từ tài liệu chính thức của Google, đọc ngày 2026-10-20, và từ API của chính tài khoản dev:

| Thông số | Giá trị | Nguồn |
|---|---|---|
| Giá input `gemini-3.6-flash` (text, ảnh, video; không có giá audio riêng) | 0,75 USD/triệu token tới 2026-12-31, 1,50 từ 2027-01-01 | [Pricing](https://ai.google.dev/gemini-api/docs/pricing) |
| Giá output, gồm thinking | 3,75 USD/triệu tới 2026-12-31, 7,50 từ 2027-01-01 | [Pricing](https://ai.google.dev/gemini-api/docs/pricing) |
| Model thực tế | `models.get` (metadata, không sinh, không tính tiền) với khóa dev: `models/gemini-3.6-flash`, version `3.6-flash-07-2026`, thinking bật | API, 2026-10-20 |
| Giới hạn output một request (thinking tính trong đó) | 65 536 token (`outputTokenLimit` từ `models.get`, khớp trang model) | [Model](https://ai.google.dev/gemini-api/docs/models/gemini-3.6-flash), [Thinking](https://ai.google.dev/gemini-api/docs/thinking) |
| Input thật một clip 60 s | 6 306 token (`countTokens`, miễn phí, không sinh; 2 clip của `B-yFC4n6nfA` và `_TF8AX-ktEk`, đúng request production trừ schema: 126 text, 4 260 video, 1 920 audio) | API, 2026-10-20 |
| Usage đo trước đây | ~5 600 input, 730 output, 1 280 thinking token mỗi phút video, thinking để mặc định | ADR-016, vòng 2 |
| Token video | ~100 token/s ở độ phân giải mặc định, ~300 token/s ở độ phân giải cao (khung hình 66 hoặc 258 token, audio 32 token/s) | [Video understanding](https://ai.google.dev/gemini-api/docs/video-understanding) |
| Hạn mức YouTube | free tier 8 giờ video/ngày; paid tier không giới hạn độ dài; tính năng YouTube URL đang preview, trang ghi là "no charge" nhưng giá có thể đổi; harness vẫn tính như token bình thường | [Video understanding](https://ai.google.dev/gemini-api/docs/video-understanding) |

Tham số chạy ở mục 7. `24000` = 60 s × 300 token/s (bậc cao) cộng dư cho prompt và schema, gấp 3,8 lần số đo thật
6 306. Phần dành mỗi request: 24 000 × 0,75 + 65 536 × 3,75 = **0,264 USD**; 4 request song song giữ tối đa ~1,06 USD.
Phải chạy trước 2027-01-01; sau đó giá gấp đôi và tham số phải đổi theo.

Ước tính chi phí thật theo usage đã đo ở ADR-016: ~0,012 USD mỗi phút video, tức ~0,72 USD mỗi giờ; pha A (~151 phút)
**~1,8 USD**, gấp đôi nếu mọi clip phải thử lại. Trần **8 USD**. Thinking giữ mặc định của model như production
(`AI_TRANSCRIPTION_THINKING_LEVEL` để trống, theo ADR-016: mức thấp hơn làm hỏng timestamp).

**Cơ chế trần cứng pha A.** Harness bọc transport HTTP của adapter, nên mọi request, gồm lần thử lại và request nhận diện
ngôn ngữ, đi qua cùng một sổ ngân sách (`ledger.json`, ghi xuống đĩa sau mỗi thay đổi):

1. Trước khi gửi, request dành trước 0,264 USD. Đã tính + đang dành cho request còn chạy song song + phần này vượt trần
   thì request **không được gửi**.
2. Phản hồi 200 có đủ `promptTokenCount`, `candidatesTokenCount` và `totalTokenCount` (số nguyên không âm, khớp nhau)
   thì tính chi phí thật: output = total − prompt, gồm thinking dù có báo `thoughtsTokenCount` hay không. Thiếu hay `null`
   bất kỳ trường nào, mã khác 200, lỗi mạng, hết giờ: tính **cả phần đã dành**, không bao giờ là 0.
3. Chi phí thật cao hơn phần đã dành nghĩa là giới hạn khai báo sai: sổ dừng hẳn, không gửi thêm request nào.
4. Giá, trần hay số tiền không hữu hạn (NaN, vô cực) hoặc không dương bị từ chối, kể cả trong sổ được chạy tiếp.
5. Tiến trình chết giữa chừng: khi chạy lại, mọi phần còn đang dành được tính đủ; số đã tiêu không giảm; trần phải giữ nguyên.

Điều kiện của trần: giới hạn token mỗi request ở trên là đúng. Nếu sai, điểm 3 dừng sổ ngay sau request đầu tiên vượt
(vượt tối đa bằng phần chênh của các request đang chạy song song lúc đó). Trần áp cho request của harness, không thay hạn mức phía Google.

## 5. Tiêu chí đạt (cho từng video)

| Tiêu chí | Ngưỡng |
|---|---|
| Hoàn tất | transcript đầy đủ; không transcript có lỗ (fail closed như ADR-016) |
| Độ chính xác en | F1 cục bộ ±3 s ≥ 97%, WER ≤ 3% (vòng 2: F1 98,9%, thấp nhất 97,5%; WER 1,9%) |
| Độ chính xác zh | không đặt ngưỡng ở gói này (thiếu tham chiếu, mục 2) |
| Request phải thử lại (từ ledger) | ≤ 5% số request; video nào có clip lỗi sau thử lại thì video đó không đạt |
| Thời gian transcription video 60 phút | ≤ 720 s (80% deadline 900 s) |
| Chi phí | ≤ 1 USD mỗi 60 phút video |

Chấm điểm: F1 cục bộ là ghép một-một tối đa giữa các token giống nhau lệch nhau ≤ 3 s (thời gian token chia đều trong đoạn);
WER là khoảng cách Levenshtein chính xác theo token (en theo từ, zh theo chữ) chia độ dài tham chiếu. Cả hai có test với
trường hợp ghép gần nhất làm mất cặp và trường hợp thay một từ.

Nếu 60 phút không đạt mà 20 phút đạt, đề xuất mặc định 1200 s (20 phút) và báo lại; mọi thay đổi mặc định,
deadline hay lease cần chủ dự án duyệt riêng.

## 6. Dữ liệu test và dọn

- Pha A không ghi DB; tham chiếu xuất ra và kết quả nằm trong thư mục tạm ngoài repo, không commit (chỉ số liệu tổng hợp
  vào STATUS và ADR-016).
- Pha B (khi được duyệt): video, transcript, đoạn và LearningObject là nội dung global dùng chung, **không xóa**; chỉ xóa
  dữ liệu của người học test do lần chạy tạo, bằng manifest ghi sau preflight, từ chối project hay người học khác.
- Kết quả ghi vào ADR-016 (Consequences, vòng 3) và STATUS, gồm cả lần thất bại.

## 7. Gói chạy pha A xin duyệt

Đầu vào đã dựng ngoài repo (thư mục scratchpad của phiên): `bench-a/videos.json` (5 lượt ở mục 2) và
`bench-a/references/*.json`. Kết quả sẽ ra `bench-a/out/` (sổ ngân sách, file mỗi video, `summary.json`).

Dry-run đã chạy 2026-10-20 (không gửi request): phần dành mỗi request 0,2638 USD, trần 8 USD. Chi phí xấu nhất từng
video (mọi clip thử 2 lần với output tối đa) 3,69 / 5,80 / 9,50 / 31,12 / 31,12 USD, vượt trần là đúng thiết kế: trần dừng
lần chạy, không phải con số này.

```bash
cd backend
venv/Scripts/python scripts/content/benchmark_long_video.py --videos <bench-a>/videos.json --references <bench-a>/references --out <bench-a>/out --model gemini-3.6-flash --cap-usd 8 --input-usd-per-million 0.75 --output-usd-per-million 3.75 --max-input-tokens 24000 --max-output-tokens 65536 --execute
```

Duyệt một lần gồm:

1. Chạy lệnh trên với `--execute`: `gemini-3.6-flash`, 5 lượt tiếng Anh, tối đa 308 request, trần 8 USD, trước 2027-01-01,
   bằng `GEMINI_API_KEY` trong `backend/.env` của máy dev.
2. Không ghi DB, không đổi mặc định 15 phút, không đổi deadline, lease hay số lần thử.
3. Tiếng Trung, pha B và pha C xin duyệt sau.
4. **Đã chạy 2026-10-20**, kết quả ở ADR-016 vòng 3 và STATUS.

## 8. Các gói tiếp theo (chưa duyệt, chưa chạy)

Điểm phase A được chấm lại bằng bộ chấm v2 (2026-10-20, không gọi Gemini; dấu nháy ở đầu hoặc cuối từ không còn là
một phần của từ). Điểm v1 giữ trong `scores_history` của từng file kết quả:

| Lượt | F1 v1 → v2 | WER v1 → v2 |
|---|---|---|
| 6,1 phút | 97,70% → 98,09% | 2,85% → 2,46% |
| 10,5 phút | 99,32% → 99,32% | 1,27% → 1,27% |
| 17 phút | 97,96% → 97,96% | 2,87% → 2,87% |
| 58,6 phút lượt 1 | 97,70% → 97,87% | 3,18% → **2,97%** |
| 58,6 phút lượt 2 | 97,56% → 97,65% | 3,31% → **3,21%** (vẫn trượt) |

Kết luận không đổi: 60 phút chưa đạt điều kiện đã chốt; 17 phút đạt nhưng chưa phải 20 phút.

**Đính chính tham chiếu (tham chiếu v2, 2026-10-20).** Quy trình áp cho mọi tham chiếu: tìm mọi đoạn có ngoặc vuông,
ngoặc đơn, ký hiệu nhạc hoặc tiền tố tên người nói; xác minh từng chuỗi; chỉ xóa đúng chuỗi đã xác minh không phải
lời nói (lệnh `correct-references` với danh sách nhãn), giữ bản gốc, ghi bảng thay đổi từng đoạn (`changes.json`) và
đối chiếu với transcript đã lưu của model (từ của nhãn không được xuất hiện gần vị trí đó). Chấm lại bằng `rescore`;
mỗi file kết quả giữ điểm theo cả phiên bản bộ chấm và phiên bản tham chiếu. Kết quả ở STATUS và ADR-016 vòng 3.

**8.1 Bổ sung mẫu quanh 20 phút (pha A, không ghi DB).** Cache dev không có video 19–22 phút có phụ đề đáng tin (mọi
ứng viên 1103–1315 s đều giống phụ đề tự động: đoạn chồng thời gian, ít dấu câu, có từ đệm). Đề xuất hai video kẹp
20 phút: `VbeM8Lf7s5A` (1090 s, 152 đoạn, 74% kết thúc bằng dấu câu, không chồng, không từ đệm) và `DxL2HoqLbyA`
(1634 s, 307 đoạn, 90%, không chồng, không từ đệm). Đã loại `5Nkad_6aigM` (1636 s) vì phụ đề có nhãn âm thanh và tên
người nói (`(fin exploding)`, `[Flight Crew 1]`) sẽ bị tính là từ. Đầu vào đã dựng ngoài repo (`bench-a20/`), dry-run
đã chạy: 46 clip, ước tính ~0,55 USD, đề xuất trần **3 USD** với cùng giá và giới hạn token như mục 4. Đạt nếu cả hai
đạt tiêu chí mục 5 (bộ chấm v2).

**8.2 Pha B (ghi DB dev).** Harness và 36 test offline đã có; chưa chạy. Sửa theo rà soát Codex của `22628e9`:
(1) mỗi bước kiểm tra kết quả nghiệp vụ, không chỉ việc hàm trả về: task phải báo `ready` (transcript) hoặc `ready`/
`no_content` (chuẩn bị), `failed`/`retry_scheduled` làm bước thất bại, `not_claimed`/`stale_claim` là vi phạm cô lập;
(2) transcript so với thời lượng nguồn: bắt đầu trong 90 s đầu, kết thúc trong 90 s cuối, không quá 90 s sau video,
không khoảng trống nào trên 180 s; vùng chọn phải kết thúc trong 90 s cuối và bắt đầu không sớm hơn 2 phút + 90 s
trước cuối video; (3) cô lập (bên dưới); (4) cleanup xóa cả `learner_region_preparation_requests` (không bị xóa kèm
Library item) và đọc lại từ DB các ID mà phản hồi ghi bị mất trước khi xóa; manifest cũng được đối soát cuối mỗi lần
chạy. Các truy vấn đọc của harness đã chạy thử chỉ đọc trên dev (2026-10-20, AI bị chặn): 0 work mở, 0 hoạt động
trong 60 phút, `B-yFC4n6nfA` chưa có trong catalog; nhánh đọc yêu cầu vùng chưa chạy được trên dữ liệu thật vì dev
chưa có vùng nào. Đề xuất một lần trên `B-yFC4n6nfA` (58,6
phút; video dài nhất đã có ở pha A, nên phủ cả 20 phút với biên rộng; chưa có trong catalog v3, preflight cho phép).
Ước tính ~0,7 USD transcription + ~0,3–0,5 USD chuẩn bị video (20 đoạn đầu) và vùng cuối; trần đề xuất **5 USD**.
Tham số: transcription như mục 4; chuẩn bị `gemini-3.5-flash-lite` (model cấu hình trên máy dev), 0,30 / 2,50 USD mỗi
triệu token ([Pricing](https://ai.google.dev/gemini-api/docs/pricing), không có hạn khuyến mại), giới hạn output
65 536 ([Model](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash-lite)), `--preparation-max-input-tokens
32000` (prompt trích một đoạn kèm ngữ cảnh, hoặc câu hỏi của vùng tối đa 40 đoạn), tức 0,173 USD dành cho mỗi lời gọi.
Điều kiện trước khi chạy:

1. Chủ dự án cấp `YOUTUBE_DATA_API_KEY` qua biến môi trường của tiến trình (máy dev chưa có; harness không nhận khóa trên
   dòng lệnh).
2. Người học test dev sạch, chưa có video này trong Thư viện (harness kiểm tra).
3. **Cô lập.** Trần chỉ áp cho tiến trình harness; work intent là dòng bền trong DB, nên worker hay Beat thật nối vào
   DB dev có thể nhận work còn mở và gọi AI ngoài sổ. Vì vậy: người chạy xác nhận bằng `--confirm-isolated` là không
   worker/Beat nào nối vào DB dev trong lúc chạy và cho tới khi mọi work của video kết thúc; harness từ chối nếu DB có
   work đang mở hoặc có hoạt động work trong 60 phút qua; task báo `not_claimed` làm lần chạy thất bại; cuối lần chạy,
   work của video còn mở (ví dụ một retry đã hẹn) thì `cost_cap_holds = false` và lần chạy không đạt. Work còn mở sau
   khi chạy phải được xử lý (để worker có ngân sách riêng chạy nốt, hoặc chủ dự án quyết định) trước khi bật lại worker.
4. Harness đặt cho riêng tiến trình: nguồn `gemini_youtube`, `AI_TRANSCRIPTION_MODEL=gemini-3.6-flash`,
   `CONTENT_MAX_VIDEO_SECONDS=3600` (sửa đổi ADR-016 cho phép trên dev), `CONTENT_TRANSCRIPTION_LANGUAGES=en`; không đổi
   cấu hình chung, mặc định, lease hay số lần thử.
5. Ghi nội dung global mới (video, transcript, đoạn, Concept, LearningObject, vùng, câu hỏi, work intent) và giữ lại;
   `cleanup` chỉ xóa của người học test: `learner_region_preparation_requests`, `learner_videos` (kéo theo workspace
   và nhật ký luyện) và `learner_new_video_imports`, theo manifest đã đối soát, từ chối DB hay người học khác.

**Lần chạy pha B đầu tiên (2026-10-21)**: xem STATUS. Transcript dài lưu đủ trong thời hạn; chuẩn bị video hỏng với `unknown_failure` ở enrichment thứ 16 nên pha B chưa đạt và chưa tới vùng cuối. Bước tiếp theo đề xuất: chạy lại pha B với harness đã ghi được chuỗi exception, trên một video khác chưa có trong catalog (video này đã có nên preflight sẽ từ chối), cần duyệt riêng.

**Chẩn đoán và phương án thử lại (2026-10-21).** Nguyên nhân khả dĩ nhất là lỗi production A26 (xem
DEBT_REGISTER), không phải harness. Thử lại chỉ bước chuẩn bị trên video đã có (`15416843…`), không nhập video mới:
backend cho phép vì `processing_status = transcript_ready`, `learning_status = failed`, `learning_retryable = true`.
`retry_learning` là thao tác của người học nên cần một Library item: thêm lại video cho người học test (video đã có
nên không chép lời lại; tốn 1 suất import trong ngân sách của người học), gọi `retry_learning`, chạy thân task chuẩn
bị trong tiến trình qua cổng egress, rồi chọn vùng cuối và chuẩn bị như pha B. Cần một lệnh con riêng
(`retry-preparation`) với preflight riêng (video có trong catalog, đang `failed` và retry được, cô lập như pha B);
preflight của lệnh `run` (nhập mới) giữ nguyên. Hai lựa chọn, mỗi cái cần duyệt:

1. Chạy trước khi sửa A26, chỉ để xác nhận nguyên nhân: harness mới ghi chuỗi exception an toàn; kỳ vọng
   `KeyError` tại `content_claims.py` trong `update_enrichment`. Ước tính dưới 0,05 USD (20 đoạn trích + vài
   enrichment), trần đề xuất 1 USD.
2. Sửa A26 trước (cần chủ dự án chọn hướng), rồi thử lại để hoàn tất pha B (chuẩn bị video và vùng cuối).

**Chế độ retry đã có (2026-10-21, chưa chạy).** Lệnh `retry` của `benchmark_phase_b.py`, tách khỏi lệnh `run`
(preflight của `run` giữ nguyên, vẫn từ chối video đã có). Preflight riêng: môi trường development, đúng DB, cô lập
(`--confirm-isolated`, không work mở, không thay đổi work trong 60 phút), video có trong catalog, `processing_status`
là `transcript_ready`/`learning_objects_ready`, `learning_status = failed` và `learning_retryable = true` (đúng điều
kiện của `admit_video_content_work` cho `retry_preparation`), hàm A26 có trên DB (thăm dò chỉ đọc: gọi với ID ngẫu
nhiên phải bị khóa claim từ chối `DL001`), người học chưa có video. Các bước: thêm lại video (video đã chép lời chỉ tạo
liên kết Thư viện, không có work nào; có work là dừng), `retry_learning` (phải trả `learning_retry_accepted`), chạy thân
task chuẩn bị, không được có work transcript, kiểm tra transcript, rồi vùng 2 phút cuối như pha B. Chỉ model chuẩn bị
có giá nên mọi lời gọi chép lời bị cổng egress từ chối. Manifest, đối soát, kiểm tra work còn mở và cleanup dùng chung
với `run`. 17 test offline mới (58 test pha B).

Preflight thật trên dev 2026-10-21 (chỉ đọc, AI bị chặn): video `15416843…` đúng trạng thái retry được, hàm A26 có,
không work mở, người học test chưa có video; chỉ chặn vì 2 work intent thay đổi trong 60 phút qua — đó là của chính
lần chạy pha B (kết thúc 16:58 UTC), cửa sổ hết lúc 17:58 UTC; không nới điều kiện.

Gói xin duyệt: `gemini-3.5-flash-lite`, 0,30 / 2,50 USD mỗi triệu token, `--preparation-max-input-tokens 32000
--preparation-max-output-tokens 65536` (0,173 USD dành cho mỗi lời gọi), trần **2 USD**. Ước tính ~0,05–0,10 USD:
trích 20 đoạn đầu lại (~40 lời gọi), enrichment các occurrence chưa có nghĩa (15 nghĩa đã có được dùng lại), vùng cuối
(trích ~10–30 đoạn, enrichment, câu hỏi). Ghi DB dev: Library item và suất import của người học test (cleanup xóa),
work intent mới, LearningObject/nghĩa/review/vùng/câu hỏi dùng chung (giữ lại).

```bash
cd backend
venv/Scripts/python scripts/content/benchmark_phase_b.py retry --video-url "https://www.youtube.com/watch?v=B-yFC4n6nfA" --learner-id 883f936e-d302-479e-a0f1-38613b0a1b23 --expected-database-host sqlcckgdfxyrepqawahn.supabase.co --out <bench-b-retry> --cap-usd 2 --preparation-model gemini-3.5-flash-lite --preparation-input-usd-per-million 0.30 --preparation-output-usd-per-million 2.50 --preparation-max-input-tokens 32000 --preparation-max-output-tokens 65536 --confirm-isolated --execute
```

**Pha B đạt sau retry (2026-10-21):** chi tiết ở STATUS. Bằng chứng nhập, lưu và chuẩn bị nội dung cho video 58,6 phút đã có (transcript 150 s ở lần đầu; chuẩn bị video 239 s; vùng cuối 232 s; tổng chi phí hai lần 0,80 USD).

**Pha C — chuẩn bị (2026-10-21, chưa chạy).** Dùng harness Linux prefork sẵn có
([runbook](../runbooks/content-worker.md#reproducible-local-wsl-qualification)): worker Celery prefork thật, Redis
và PostgreSQL thật nhưng riêng trong WSL, dịch vụ giả, không AI (provider `fake`, mọi khóa AI để trống), không host nào
ngoài loopback.

Đối chiếu với code hiện tại:

| Phần | Trước (harness 2026-10-01) | Nay |
|---|---|---|
| SQL của worker | bản 2026-10-01 của claim, ghi lỗi, phục hồi | bản mới nhất trong migration của 8 hàm worker (`current_worker_schema.py`); md5 thân hàm (`prosrc`) khớp DB dev cho cả 8, mỗi hàm một định nghĩa (kiểm 2026-10-21, chỉ đọc) |
| Stage | transcript, chuẩn bị video | thêm chuẩn bị vùng (bảng vùng, cột và chỉ mục của intent, RPC hoàn tất vùng) |
| Cổng | P0, P1, P2, treo lặp 4/3, lành sau khi bị giết | thêm vùng: lành; treo rồi phục hồi ở epoch 2; độc tới thất bại cuối ở claim 3 (vùng `failed`, `preparation_failed`, retry được), không sống lại sau nhiều vòng Beat; lành sau đó |
| A26 | — | không chạy trong harness (dịch vụ giả thay cả service); đã kiểm ở pha B qua RPC claim thật; worker không đổi logic này |

Giới hạn thời gian là bản thu nhỏ của harness (soft 5 / hard 10 / lease 15 s, Beat 2 s, cùng thứ tự với production
1500/1800/2100) nên chứng minh cơ chế timeout, giết child, lease và retry của Celery, không chứng minh con số 1500 s;
thời gian thật của video 58,6 phút đã đo ở pha B (transcript 150 s, chuẩn bị video 239 s, vùng 232 s).

**Gói chạy C-local (xin duyệt):** máy dev, WSL Ubuntu đã có, venv `/var/tmp/deeplingo-prefork-v6b2fc2-env` có sẵn từ
lần trước. **Cần tải về** (từ kho Ubuntu mà WSL đã cấu hình, vào thư mục tạm, không cài vào hệ thống):
`postgresql-16`, `postgresql-client-16`, `libpq5`, `redis-server`, `redis-tools`, `libatomic1`, `liblzf1`,
`libjemalloc2`; nếu `requirements.txt` đổi từ 2026-10-01 thì `pip install -r requirements.txt` vào venv đó (tải gói
PyPI). Không chạm DB dev, không chi phí AI. Lệnh:

```bash
wsl -d Ubuntu -- bash /mnt/d/DeepLingo/backend/scripts/content/qualification/isolated_pg_runtime_v6b2e_corrective.sh
wsl -d Ubuntu -- bash /mnt/d/DeepLingo/backend/scripts/content/qualification/setup_isolated_redis_v6b2fc2.sh
wsl -d Ubuntu -- bash -lc 'cd /mnt/d/DeepLingo/backend && /var/tmp/deeplingo-prefork-v6b2fc2-env/bin/python -m scripts.content.qualification.qualify_prefork_v6b2fc2 --local-only --pg-runtime <emitted-pg-runtime> --redis-binary <emitted-redis-binary> --output <evidence.json>'
```

Đạt khi: P0, P1, P2, treo lặp 4/3, lành sau khi bị giết và cổng vùng đều PASS; tiến trình cha sống suốt; vân tay SQL
trong bằng chứng khớp DB dev. Thời gian ước tính 20–30 phút (độc đợi các khoảng retry thật 60/120/240 s). Dọn: harness
tự dừng tiến trình của nó; cluster PG dừng và xóa bằng `isolated_pg_runtime_v6b2e_corrective.sh stop <thư mục>`;
xóa thư mục Redis tạm đúng tên đã in ra. **Không phải qualification trên môi trường dev.**

**C-local đã chạy, ĐẠT (2026-10-21, chủ dự án duyệt; WSL Ubuntu, Python 3.12.3, Celery 5.4.0, PostgreSQL 16.15 và Redis 7.0.15 tải vào thư mục tạm; venv qualification cập nhật theo `requirements.txt` vì đã đổi từ 2026-10-01, ví dụ supabase 2.10 → 2.29):** pool `celery.concurrency.prefork:TaskPool`; P0, P1, P2 (2 receipt reconcile của Beat được giữ reserved khi cả hai child treo; cả hai bị giết, cha sống; 3 intent phục hồi qua lease và retry 60 s ở epoch 2), treo lặp 4/3 không sống lại, lành sau khi bị giết, và cổng vùng (lành epoch 1; treo rồi phục hồi epoch 2; độc tới thất bại cuối ở claim 3, vùng `failed`, `preparation_failed`, retry được; lành sau đó) đều PASS. 8 vân tay SQL trong bằng chứng khớp DB dev. Provider `fake`, mọi khóa AI trống, 0 thay đổi trên host; mọi tiến trình của harness đã thoát. Lần đầu BLOCKED ở P2: Beat khởi động sau khi hai child đã treo, thời gian import làm receipt tới child mới sau khi child treo bị giết, nên không quan sát được trạng thái reserved; sửa harness: Beat khởi động và được thấy đang tick trước khi treo hai child (cổng giữ nguyên); chạy lại đạt. Dọn: cluster PG dừng và xóa bằng lệnh `stop` của script, xóa thư mục Redis và proof tạm, không còn tiến trình; bằng chứng lưu ngoài repo. **Đây không phải qualification trên môi trường dev** (C-dev chưa chuẩn bị).

**C-dev (gói sau, chưa chuẩn bị):** worker Linux prefork thật nối DB dev theo mục "Qualifying another environment"
của runbook; cần script hosted (`qualify_hosted_prefork_v6b2f.py`) được cập nhật như trên (hiện chưa biết stage vùng),
dữ liệu fixture có manifest, và duyệt riêng. Chủ dự án quyết định nâng mặc định lên 20 phút cần C-local hay cả C-dev.

**Pha C** vẫn mở: B không chứng minh time limit, lease và retry của worker thật. Mặc định giữ 15 phút cho tới khi các
bước trên xong và chủ dự án duyệt.
