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
- Chưa có harness đo độ chính xác trong repo (bản dùng cho ADR-016 vòng 1–2 không được commit). Việc đầu tiên
  là viết `backend/scripts/content/benchmark_long_video.py` và test của nó, chạy hoàn toàn với dữ liệu giả;
  bước này không gọi Gemini và không cần duyệt riêng.

## 2. Video mẫu

| Ngôn ngữ | Độ dài | Số video | Tham chiếu |
|---|---|---|---|
| en | ~5, ~10, ~20, ~60 phút | 4 | phụ đề người làm, có dấu câu |
| zh | ~5, ~10, ~20, ~60 phút | 4 | phụ đề người làm (nếu chỉ có chữ trên màn hình thì chỉ đo text recall, như vòng 2) |

Chọn ưu tiên từ phụ đề đã cache trong `public.subtitles` trên dev (đọc chỉ đọc, không gọi YouTube, như vòng 2);
thiếu độ dài nào thì chủ dự án đưa link hoặc mình đề xuất danh sách để duyệt trước khi chạy. Video công khai,
có lời nói gần như liên tục (để không đo nhầm đoạn im lặng).

## 3. Các pha và số lần gọi Gemini

**Pha A — chỉ adapter, không ghi DB.** Script gọi thẳng adapter transcription với từng video, ghi kết quả ra
file JSON cục bộ (không phải source). Mỗi video 1 lượt; riêng video 60 phút tiếng Anh chạy 2 lượt để thấy độ dao động.
Tổng: 95 + 95 + 60 = 250 phút video ⇒ ~250 request clip, tối đa ~500 nếu mọi clip phải thử lại; cộng tối đa 3
request nhận diện ngôn ngữ mỗi video khi bật cả en và zh.

**Pha B — một lần nhập thật qua worker (chỉ khi pha A đạt).** Nhập video 20 và 60 phút tiếng Anh qua API +
worker trên dev với người học test, để đo thời gian cả task so với soft limit 1500 s và lease 2100 s, rồi chọn
một vùng gần cuối video và đo chuẩn bị vùng (M1 S2) ở đó. Thêm ~80 request transcription và vài request chuẩn bị vùng.

## 4. Ngân sách

- Ước tính theo giá khuyến mại hiện tại ~0,70 USD/60 phút: pha A ~2,9 USD, pha B ~1 USD.
- **Trần cứng 8 USD** cho toàn bộ benchmark (gấp đôi ước tính cho trường hợp thử lại). Script cộng chi phí từ
  `usageMetadata` sau mỗi video và dừng trước video kế tiếp nếu tổng cộng dự kiến vượt trần.
- Free tier 8 giờ video YouTube mỗi ngày: 330 phút nằm trong một ngày; nếu bị 429 thì dừng, không thử lại ngoài
  ngân sách thử lại sẵn có.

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

## 7. Cần chủ dự án duyệt một lần

1. Chạy pha A với trần 8 USD (và pha B nếu pha A đạt).
2. Danh sách video (từ cache dev hoặc link do chủ dự án đưa).
3. Pha B ghi nội dung global mới trên dev và giữ lại.
