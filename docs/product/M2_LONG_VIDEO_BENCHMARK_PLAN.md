# M2.2 phần 3 — kế hoạch benchmark video dài (chờ duyệt)

Đề xuất 2026-10-20, **chưa duyệt, chưa chạy**. Mục đích: đủ bằng chứng để đổi mặc định
`CONTENT_MAX_VIDEO_SECONDS` từ 900 lên 3600 theo D5 và sửa đổi 2026-10-20 của
[ADR-016](../architecture/adr/016-gemini-youtube-transcription-source.md) mục 8. Tới khi đạt, giới hạn
15 phút là trạng thái tạm, M2.2 chưa hoàn tất phần video dài.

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

## 2. Video mẫu

Tham chiếu đọc từ `public.subtitles` đã cache trên DB dev (chỉ đọc, không gọi YouTube, như vòng 2 của ADR-016),
xuất ra file JSON trong thư mục kết quả lúc chạy. Chưa xác minh phụ đề cache là phụ đề người làm hay tự động:
trước khi chạy, mở mỗi video và so 3 đoạn ngẫu nhiên với âm thanh; video không đạt thì thay bằng video kế bên trong bảng.

**Tiếng Anh** (đủ bốn độ dài từ cache; số ký tự mỗi giây cho thấy lời nói gần như liên tục):

| Khóa | Video | Độ dài | Đoạn tham chiếu | Ghi chú |
|---|---|---|---|---|
| en-5 | `Af4kqQ8hdhE` (BBC 6 Minute English) | 368 s | 73 | hai người dẫn |
| en-10 | `_TF8AX-ktEk` (wrinkle-free clothes) | 630 s | 134 | một người, nói nhanh (18 ký tự/s) |
| en-20 | `tnBQmEqBCY0` (Elon Musk: How to Build the Future) | 1173 s | 141 | phỏng vấn, nhiều người nói |
| en-60 | `B-yFC4n6nfA` (The Man Who Stole The Moon…) | 3516 s | 625 | dài nhất dưới 3600 s; chạy 2 lượt |
| dự phòng | `D98UJl6Ea6o` 361 s, `BbYlh1lffKw` 649 s, `VbeM8Lf7s5A` 1090 s, `MiUHjLxm3V0` 3291 s | | | |

**Tiếng Trung: thiếu tham chiếu.** Cache chỉ có hai video zh, 202 s và 532 s, tiêu đề tiếng Việt, mật độ chữ thấp
(4 ký tự/s), có thể lẫn lời tiếng Việt, nên không dùng làm tham chiếu. Đề xuất: pha A đo tiếng Trung **chỉ về thời gian,
chi phí và việc hoàn tất** trên 20 và 60 phút, không có ngưỡng độ chính xác; chủ dự án đưa 2 link video zh công khai
khoảng 20 và 60 phút, nói liên tục (ví dụ tin tức hay bài giảng). Độ chính xác tiếng Trung cho video dài để lại tới khi
có phụ đề lời nói tiếng Trung đáng tin (như sửa đổi zh của ADR-016). Nếu chủ dự án không đưa link, pha A chỉ chạy tiếng Anh.

## 3. Các pha và bằng chứng mỗi pha

| Pha | Chạy gì | Chứng minh được | Không chứng minh được | Trần chi phí |
|---|---|---|---|---|
| **A** (gói này) | harness gọi thẳng adapter production, không ghi DB | độ chính xác, thời gian transcription so với deadline 900 s, chi phí thật, tỉ lệ request phải thử lại | lưu transcript dài, chuẩn bị vùng, Celery, lease, claim/retry | cứng (mục 4) |
| **B** (sau A, duyệt riêng) | `ContentIngestionService` trong tiến trình harness, cùng transport có ngân sách, ghi DB dev | thời gian từ transcription tới lưu xong so với soft limit 1500 s; lưu transcript 60 phút; chuẩn bị vùng gần cuối video | Celery (time limit thật, `SoftTimeLimitExceeded`), lease 2100 s và gia hạn, 4 lượt claim và retry của ADR-012 | cứng; **code chưa viết**, viết và test offline trước khi xin duyệt |
| **C** (cổng còn thiếu) | nhập thật qua API + worker Celery | đúng các mục B không chứng minh được | — | **không có trần cứng**: worker dùng adapter production, không qua sổ ngân sách; chặn trên chỉ là số request theo code, 4 claim × (60 clip × 2 + 6 nhận diện ngôn ngữ) = 504 request cho video 60 phút |

Đổi mặc định lên 3600 cần cả A và B đạt, và C hoặc một lý do được duyệt để bỏ C. Đề xuất làm C ở cổng triển khai dev hoặc
pilot có worker thật, với một video 60 phút duy nhất và giới hạn chi tiêu đặt phía Google (nếu tài khoản có).

**Số request pha A:** en 5+10+20+60+60 (lượt 2) = 154 clip; zh 20+60 = 80 clip (nếu có link). Tối đa 234 request lần đầu,
468 nếu mọi clip phải thử lại, cộng tối đa 6 request nhận diện ngôn ngữ mỗi video khi bật cả en và zh.

## 4. Ngân sách pha A

Giá và giới hạn từ tài liệu chính thức của Google, đọc ngày 2026-10-20:

| Thông số | Giá trị | Nguồn |
|---|---|---|
| Giá input `gemini-3.6-flash` (text, ảnh, video; không có giá audio riêng) | 0,75 USD/triệu token tới 2026-12-31, 1,50 từ 2027-01-01 | [Pricing](https://ai.google.dev/gemini-api/docs/pricing) |
| Giá output, gồm thinking | 3,75 USD/triệu tới 2026-12-31, 7,50 từ 2027-01-01 | [Pricing](https://ai.google.dev/gemini-api/docs/pricing) |
| Giới hạn output một request (thinking tính trong đó) | 65 536 token | [Model](https://ai.google.dev/gemini-api/docs/models/gemini-3.6-flash), [Thinking](https://ai.google.dev/gemini-api/docs/thinking) |
| Token video | ~100 token/s ở độ phân giải mặc định, ~300 token/s ở độ phân giải cao (khung hình 66 hoặc 258 token, audio 32 token/s) | [Video understanding](https://ai.google.dev/gemini-api/docs/video-understanding) |
| Hạn mức YouTube | free tier 8 giờ video/ngày; paid tier không giới hạn độ dài; tính năng YouTube URL đang preview, trang ghi là "no charge" nhưng giá có thể đổi; harness vẫn tính như token bình thường | [Video understanding](https://ai.google.dev/gemini-api/docs/video-understanding) |

Tham số chạy: `--input-usd-per-million 0.75 --output-usd-per-million 3.75 --max-input-tokens 24000
--max-output-tokens 65536 --cap-usd 8`. `24000` = 60 s × 300 token/s (bậc cao, gấp ba mặc định) cộng dư cho prompt
và schema. Phần dành mỗi request: 24 000 × 0,75 + 65 536 × 3,75 = **0,264 USD**; 4 request song song giữ tối đa ~1,06 USD.
Phải chạy trước 2027-01-01; sau đó giá gấp đôi và tham số phải đổi theo.

Ước tính chi phí thật (chưa đo): input ~6 500 token mỗi clip (~0,005 USD), output gồm thinking chưa biết; nếu
1 000–3 000 token thì 0,004–0,011 USD. Tức ~0,55–1 USD mỗi giờ video, pha A (~234 phút) **~2,1–3,9 USD**. Trần **8 USD**.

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

## 7. Cần chủ dự án duyệt một lần cho pha A

1. Chạy harness với `gemini-3.6-flash`, tham số ở mục 4, trần 8 USD, trước 2027-01-01.
2. Danh sách tiếng Anh ở mục 2 (thay bằng dự phòng nếu phụ đề cache không đạt khi kiểm tra tay).
3. Tiếng Trung: đưa 2 link (~20 và ~60 phút) để đo thời gian và chi phí, hoặc bỏ tiếng Trung khỏi pha A.
4. Không ghi DB. Pha B và C xin duyệt sau.
