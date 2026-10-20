# M2.2 phần 3 — kế hoạch benchmark video dài (chờ duyệt)

Đề xuất 2026-10-20, **chưa duyệt, chưa chạy**. Mục đích: đủ bằng chứng để đổi mặc định
`CONTENT_MAX_VIDEO_SECONDS` từ 900 lên 3600 theo D5 và sửa đổi 2026-10-20 của
[ADR-016](../architecture/adr/016-gemini-youtube-transcription-source.md) mục 8. Tới khi đạt, giới hạn
15 phút là trạng thái tạm, M2.2 chưa hoàn tất phần video dài.

## 1. Phạm vi và môi trường

- Chỉ DB phát triển `sqlcckgdfxyrepqawahn` và máy dev; không staging, không production, không deploy.
- Model và prompt giữ nguyên như cấu hình đã duyệt (`AI_TRANSCRIPTION_MODEL`, `youtube-transcription-v1`),
  clip 60 giây, 4 clip song song, 2 lần thử mỗi clip, deadline `AI_TRANSCRIPTION_DEADLINE_SECONDS` 900 giây.
  **Không đổi** lease (2100 s), time limit task (1500/1800 s) hay số lần thử.
- Harness: [`backend/scripts/content/benchmark_long_video.py`](../../backend/scripts/content/benchmark_long_video.py)
  (bản dùng cho ADR-016 vòng 1–2 không được commit nên viết lại), test offline
  `backend/tests/content/test_benchmark_long_video.py`. Không có `--execute` thì chỉ in chi phí xấu nhất, không gửi request.

## 2. Video mẫu

| Ngôn ngữ | Độ dài | Số video | Tham chiếu |
|---|---|---|---|
| en | ~5, ~10, ~20, ~60 phút | 4 | phụ đề người làm, có dấu câu |
| zh | ~5, ~10, ~20, ~60 phút | 4 | phụ đề người làm (nếu chỉ có chữ trên màn hình thì chỉ đo text recall, như vòng 2) |

Chọn ưu tiên từ phụ đề đã cache trong `public.subtitles` trên dev (đọc chỉ đọc, không gọi YouTube, như vòng 2);
thiếu độ dài nào thì chủ dự án đưa link hoặc mình đề xuất danh sách để duyệt trước khi chạy. Video công khai,
có lời nói gần như liên tục (để không đo nhầm đoạn im lặng).

## 3. Các pha và số lần gọi Gemini

**Pha A — chỉ adapter, không ghi DB.** Script gọi thẳng adapter transcription của production với từng video,
ghi kết quả từng video ra file JSON ngay khi xong (thư mục ngoài repo; script từ chối thư mục trong repo).
Video lỗi vẫn được lưu và chạy tiếp video sau; chạy lại thì bỏ qua video đã xong. Mỗi video 1 lượt; riêng video 60 phút tiếng Anh chạy 2 lượt để thấy độ dao động.
Tổng: 95 + 95 + 60 = 250 phút video ⇒ ~250 request clip, tối đa ~500 nếu mọi clip phải thử lại; cộng tối đa 3
request nhận diện ngôn ngữ mỗi video khi bật cả en và zh.

**Pha B — một lần nhập thật (chỉ khi pha A đạt, cần duyệt riêng).** Nhập video 20 và 60 phút tiếng Anh qua API +
worker trên dev với người học test, để đo thời gian cả task so với soft limit 1500 s và lease 2100 s, rồi chọn
một vùng gần cuối video và đo chuẩn bị vùng (M1 S2) ở đó. Thêm ~80 request transcription và vài request chuẩn bị vùng.

## 4. Ngân sách

**Pha A có trần cứng, với điều kiện ở dưới.** Harness bọc transport HTTP của adapter, nên mọi request, kể cả
lần thử lại và request nhận diện ngôn ngữ, đi qua cùng một sổ ngân sách (`ledger.json`, ghi xuống đĩa sau mỗi thay đổi):

1. Trước khi gửi, request dành trước chi phí xấu nhất: `max_input_tokens × giá input + max_output_tokens × giá output`.
   Nếu đã tính + đang dành cho request còn chạy song song + phần này vượt trần thì request **không được gửi**.
2. Có phản hồi 200 với `usageMetadata` thì tính chi phí thật (input, output và thinking). Không có usage, mã khác 200,
   lỗi mạng hay hết giờ thì tính **cả phần đã dành**, không bao giờ là 0.
3. Chi phí thật cao hơn phần đã dành nghĩa là giới hạn khai báo sai: sổ dừng hẳn, không gửi thêm request nào.
4. Tiến trình chết giữa chừng: khi chạy lại, mọi phần còn đang dành được tính đủ; số đã tiêu không bao giờ giảm,
   trần phải giữ nguyên (khác trần thì từ chối).

Điều kiện: giá và hai giới hạn token mỗi request là tham số bắt buộc, điền lúc duyệt. `max_output_tokens` phải bằng
giới hạn output của model gồm cả thinking (request hiện không đặt `maxOutputTokens`; thêm vào là đổi request
`youtube-transcription-v1`, ngoài phạm vi). Vì vậy phần dành mỗi request lớn hơn chi phí thật nhiều lần (ví dụ giả định,
chưa đối chiếu bảng giá: 65 536 token output ở 2,5 USD/triệu là ~0,16 USD mỗi request), nên tối đa vài request song song đang chờ.
Trần áp cho request của harness, không thay hạn mức phía Google.

Ước tính chi phí thật theo giá khuyến mại ~0,70 USD/60 phút: pha A ~2,9 USD. Trần đề xuất **8 USD**.
Free tier 8 giờ video YouTube/ngày: 330 phút nằm trong một ngày; 429 là lỗi tạm, dùng ngân sách thử lại sẵn có
rồi lưu video là lỗi.

**Pha B qua worker Celery thật không có trần cứng.** Worker dùng adapter của production, không qua sổ ngân sách;
chặn trên chỉ là số request tối đa theo code: transcript có 4 lượt claim (ADR-012), mỗi lượt tối đa
`số clip × 2` request cộng tối đa 6 request nhận diện ngôn ngữ, tức 4 × 126 = 504 request cho video 60 phút. Nhân với
phần dành mỗi request thì vượt xa 8 USD, nên không gọi đó là trần cứng. Đề xuất: pha B chạy trong tiến trình harness
qua `ContentIngestionService` với cùng transport có ngân sách (đo thời gian service so với soft limit 1500 s và lease
2100 s, không đo lớp Celery); phần này chưa viết, sẽ viết và test offline trước khi xin duyệt pha B.

## 5. Tiêu chí đạt (cho từng độ dài)

| Tiêu chí | Ngưỡng |
|---|---|
| Hoàn tất | mọi video ra transcript đầy đủ; không transcript có lỗ (fail closed vẫn đúng như ADR-016) |
| Độ chính xác en | F1 cục bộ trong ±3 s ≥ 97% mỗi video, lỗi từ ≤ 3% (vòng 2: 98,9%, thấp nhất 97,5%) |
| Độ chính xác zh | text recall ≥ 98% (vòng 2: 99,9%); thời gian đo nếu tham chiếu là phụ đề lời nói |
| Clip lỗi sau thử lại | ≤ 2% (vòng 1: 1,9%) |
| Thời gian transcription | ≤ 720 s (80% deadline 900 s) cho video 60 phút |
| Thời gian cả task (pha B) | ≤ 1200 s (dưới soft limit 1500 s và lease 2100 s, còn biên) |
| Chuẩn bị vùng gần cuối (pha B) | trạng thái `ready` hoặc `no_content`, không đọc nhầm đoạn đầu video |
| Chi phí | ≤ 1 USD cho mỗi 60 phút video |

Nếu 60 phút không đạt mà 20 phút đạt, đề xuất mặc định 1200 s (20 phút) và báo lại; mọi thay đổi mặc định,
deadline hay lease cần chủ dự án duyệt riêng.

## 6. Dữ liệu test và dọn

- Pha A không ghi DB; file kết quả nằm trong thư mục tạm, không commit (chỉ số liệu tổng hợp vào STATUS/ADR-016).
- Pha B: video, transcript, đoạn và LearningObject là nội dung global dùng chung, **không xóa** (theo hiến pháp);
  chỉ xóa dữ liệu của người học test do lần chạy tạo (`learner_videos`, workspace, nhật ký luyện), bằng manifest
  ghi sau preflight, từ chối project hay người học khác, như các script gate trước.
- Kết quả ghi vào ADR-016 (Consequences, vòng 3) và STATUS, gồm cả lần thất bại.

## 7. Cần chủ dự án duyệt một lần (khi đã có danh sách video cụ thể)

1. Chạy pha A với trần 8 USD, giá và giới hạn token mỗi request ghi rõ.
2. Danh sách video (từ cache dev hoặc link do chủ dự án đưa).
3. Pha B duyệt riêng sau pha A: chạy trong tiến trình có trần, ghi nội dung global mới trên dev và giữ lại.
