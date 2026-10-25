# Tầm nhìn sản phẩm DeepLingo

Trạng thái: **định hướng được chủ dự án xác nhận ngày 2026-10-11.** Đây là tài liệu gốc
cho mọi quyết định sản phẩm; quyết định kiến trúc vẫn đi qua ADR. Các mục "chưa chốt" ở
cuối là câu hỏi mở, không phải quyết định.

**2026-10-19:** ưu tiên hiện tại theo [kế hoạch tổng thể](../archive/legacy-plans/product/DEEPLINGO_MASTER_PLAN.md) và [STATUS](STATUS.md): người đã biết cơ bản, video + companion trước, curriculum A1/HSK1 hoãn. Toàn văn tài liệu này sẽ được viết lại trong một task riêng.

## 1. Tầm nhìn

DeepLingo giúp người học **dùng được** ngôn ngữ từ **nội dung thật**, với một **người
đồng hành** đi cùng mọi hoạt động.

Ba trụ cột:

1. **Ngữ liệu thật.** Học từ video người dùng yêu thích (YouTube, phát qua embed) và từ
   các đoạn trích thật được tuyển chọn — không phải bài khóa sách vở.
2. **Học đến mức dùng được.** Không dừng ở nhớ tạm thời hay "nhớ mà không biết dùng":
   người học phải dùng đúng từ, cấu trúc trong tình huống mới.
3. **Người đồng hành (agent).** Gợi mở bằng câu hỏi khi người học nói, giúp phát triển
   câu từ đơn giản đến phức tạp, gợi ý ngay trên màn hình **kèm lý do**, và sửa lỗi theo
   cách khiến người học tự sửa — khác với gợi ý câu mẫu để đọc theo.

Lợi thế khác biệt: nội dung gắn với chính video và lịch sử học của người dùng; nội dung
được chuẩn bị một lần và dùng chung, nên chi phí trung bình giảm khi có nhiều người học.

## 2. Thang "biết dùng" và hiện trạng (2026-10-11)

| Bậc | Nghĩa | Hiện trạng |
|---|---|---|
| 1. Nhận ra | Nghe/thấy thì biết | Có: xem video, transcript, tra nghĩa |
| 2. Hiểu | Nghĩa và sắc thái trong ngữ cảnh | Có một phần: nghĩa do AI tự viết, chưa bám từ điển |
| 3. Nhớ lại | Tự nhớ ra hình thức | Có: cloze, dictation, ôn tập FSRS |
| 4. Dùng có hướng dẫn | Đặt câu với khung/gợi ý | Một phần: `sentence_build` trong ôn tập |
| 5. Dùng tự do | Dùng khi nói/viết về chủ đề | JAM có gợi ý từ đã học nhưng không tính vào việc học (ADR-014) |
| 6. Chuyển giao | Dùng đúng ở tình huống khác video gốc | Chưa có |

Vấn đề chất lượng đã quan sát trên dữ liệu thật (video BBC 6 Minute English): mục học
lẫn tên chương trình, từ đệm ("6 Minute English", "worksheet", "words and phrases"),
trùng lặp, không có mục ngữ pháp; bài cloze nhắm vào cụm từ vô giá trị; bảng
`dictionary_entries` trống nên toàn bộ nghĩa do AI viết. Mô hình dữ liệu đã có sẵn các
chiều `PRODUCTION`, `SPEAKING`, `PRONUNCIATION` và chế độ ôn `PRODUCTION_PROMPT`, nhưng
chưa được nuôi đầy đủ.

## 3. Nguyên tắc sư phạm (có cơ sở nghiên cứu)

| Nguyên tắc | Cơ sở | Hệ quả thiết kế |
|---|---|---|
| Biết một từ = hình thức + nghĩa + cách dùng, mỗi phần có chiều hiểu và tạo ra | Khung kiến thức từ vựng của Nation | Mỗi mục học có "cách dùng": kết hợp từ, ngữ pháp đi kèm, sắc thái/văn phong |
| Bài đòi hỏi cần dùng, tự tìm, tự đánh giá thì nhớ lâu hơn | Involvement Load Hypothesis (Laufer & Hulstijn 2001) | Ưu tiên tự đặt câu, chọn từ đúng sắc thái, sửa câu hơn là điền lại câu gốc |
| Ôn giãn cách tốt hơn học dồn, cho cả từ vựng và ngữ pháp | Kim & Webb (2022), phân tích tổng hợp 48 thí nghiệm | Giữ FSRS; ôn trong ngữ cảnh khác nhau, không lặp đúng câu gốc |
| Phải tự tạo ra ngôn ngữ (pushed output) | Output Hypothesis (Swain) | Người đồng hành khiến người học tự nói/viết, không đọc theo câu mẫu |
| Gợi ý để tự sửa hiệu quả hơn nhắc lại câu đúng với khả năng nói tự do | Lyster & Saito (2010): prompt ~1,14 so với recast ~0,70 | Sửa lỗi: gợi ý tự sửa trước, nhắc lại câu đúng khi cần, giải thích sau lượt nói |
| Dẫn dắt vừa đủ, tăng dần theo nhu cầu | Scaffolding/ZPD (bằng chứng định lượng còn hạn chế) | Thang gợi ý 4 nấc (mục 6) |

Không thay đổi các nguyên tắc nền: server quyết định điểm, Evidence, mastery, lịch ôn
và hoàn thành; client và agent không tự chấm.

## 4. Nguồn tri thức: từ điển là nguồn sự thật

- **Nghĩa của từ lấy từ từ điển mở chính thống; AI chỉ chọn nghĩa khớp ngữ cảnh** trong
  danh sách nghĩa có ID và viết ghi chú ngữ cảnh ngắn. Không có nghĩa nào khớp thì đánh
  dấu "chưa có trong từ điển" để người duyệt, không để AI tự nghĩ ra nghĩa
  ([ADR-017](../architecture/adr/017-dictionary-grounded-meanings.md)).
- **Nghĩa tiếng Việt** ở giai đoạn đầu là bản AI dịch từ định nghĩa chính thức, được
  đánh dấu là bản dịch và có thể được người duyệt sửa.
- **Giải thích ngữ pháp** do DeepLingo tự viết (AI soạn nháp từ khung mở, người duyệt).
- **Knowledge base** của agent gồm: từ điển mở, giải thích ngữ pháp tự viết, đoạn trích
  video thật đã lập chỉ mục, và thư viện/lịch sử học của chính người dùng. Agent trả lời
  dựa trên knowledge base và có trích nguồn.

Từ điển và khung theo ngôn ngữ (giấy phép phải được kiểm tra tận nguồn trước khi dùng
thương mại; ghi nguồn đầy đủ trong app):

| Ngôn ngữ | Từ điển | Khung trình độ / danh sách | Ghi chú giấy phép |
|---|---|---|---|
| Anh | Wiktionary (qua kaikki.org) | CEFR-J, NGSL | CC BY-SA/GFDL; CEFR-J dùng thương mại kèm ghi nguồn; NGSL CC (có ShareAlike) |
| Trung | CC-CEDICT (đã có file trong repo) | HSK 3.0 (GF 0025-2021) | CC-CEDICT CC BY-SA; văn bản HSK gốc công khai nhưng không ghi giấy phép: chỉ dùng bảng từ–cấp, ghi nguồn, hỏi luật sư trước khi thương mại hóa ([ADR-019](../architecture/adr/019-curriculum-excerpt-index-lessons.md)) |
| Nhật | JMdict (EDRDG, dùng file cục bộ) | JLPT (không có danh sách chính thức; danh sách Tanos) | EDRDG: ghi nguồn + ShareAlike; Tanos cần xác nhận |
| Hàn | 한국어기초사전 (NIKL) | TOPIK, 한국어 학습용 어휘 목록 (NIKL) | Cần đọc điều khoản NIKL; được cho là 공공누리 loại 1 |

ShareAlike áp dụng cho phần dữ liệu từ điển được sửa/phát triển thêm khi phân phối; code
ứng dụng không bị ảnh hưởng. Tách dữ liệu từ điển riêng và có trang ghi nguồn.

## 5. Chiến lược nội dung và bản quyền

Hai luồng nội dung song song:

1. **Video người dùng tự chọn** — theo sở thích; chuẩn bị một lần, dùng chung.
2. **Giáo trình DeepLingo theo trình độ** — chủ đề và điểm ngữ pháp sắp xếp riêng trên
   khung mở (mục 4). Mỗi bài ~5 phút gồm: giải thích ngắn tự viết, **chuỗi đoạn trích
   video thật** trong kho có cùng từ/cấu trúc (lập chỉ mục trên vị trí chính xác của mục
   học trong transcript), bài luyện theo thang ở mục 2, và khi thiếu ví dụ thật thì hội
   thoại/video do AI viết **mới** từ knowledge base.

Ranh giới bản quyền (không phải ý kiến pháp lý; hỏi luật sư trước khi thương mại hóa):

- Được: dạy cùng điểm ngữ pháp/chủ đề với bất kỳ giáo trình nào (kiến thức chung); tự
  viết giải thích, ví dụ, hội thoại.
- Không: chép hoặc diễn đạt lại sát giải thích, câu ví dụ, bài tập của sách Cambridge
  (Grammar/Vocabulary in Use) hay bất kỳ giáo trình nào; bắt chước cấu trúc unit/thứ tự
  ví dụ; đưa nội dung sách vào prompt cho AI; dùng tên "in Use"/Cambridge.
- Sách thương mại chỉ là tài liệu tham khảo cá nhân để biết nên dạy gì.
- English Vocabulary/Grammar Profile cấm dùng thương mại; Core Inventory (British
  Council/EAQUALS) cần xin phép.

## 6. Người đồng hành (agent)

Vai trò:

- **Lập kế hoạch học:** biết người học yếu gì, cần ôn gì, thích chủ đề gì.
- **Bạn hội thoại:** chủ đề từ video vừa xem; **thang gợi ý 4 nấc** do người học chủ động
  mở: (1) câu hỏi gợi mở → (2) từ đã học có thể dùng → (3) khung câu kèm lý do ngữ pháp →
  (4) câu mẫu, sau đó luôn yêu cầu người học tự nói lại theo ý mình.
- **Phát triển câu:** gợi ý nâng cấp câu bằng cấu trúc trong giáo trình mà người học đã gặp.
- **Sửa lỗi:** gợi ý tự sửa trước, nhắc lại câu đúng khi cần; giải thích chi tiết sau mỗi
  lượt để không cắt mạch nói.

Ranh giới: agent đề xuất và dẫn dắt; server quyết định điểm, Evidence, mastery, lịch ôn,
hoàn thành. Công cụ của agent là API của server. Thêm agent runtime cần một ADR
([kiến trúc](../architecture/ARCHITECTURE.md#external-integrations)). Việc tính lời nói
trong hội thoại là bằng chứng đã học (bậc 5–6) cần ADR thay phần "không tính điểm" của
[ADR-014](../architecture/adr/014-speaking-practice.md).

## 7. Kinh tế và chi phí

- Thiết kế để chi phí biên mỗi lần học gần 0, nhờ đó có thể hào phóng với người dùng thay
  vì đặt giới hạn cứng: nội dung chuẩn bị một lần và dùng chung; bài tập do code tạo/chấm
  khi có thể; AI chỉ ở nơi cần.
- Hội thoại: nhận dạng và đọc giọng nói trên thiết bị khi phù hợp, model văn bản rẻ cho
  hội thoại; model Live chỉ cho trải nghiệm cao cấp. Đo chi phí thật trước khi xây.
- Ưu tiên phụ đề có sẵn, Gemini chỉ dự phòng khi video không có phụ đề (cần sửa ADR-016).
- Giới hạn chỉ ở mức "sử dụng hợp lý" để chặn lạm dụng; biến giới hạn thành phần thưởng
  (chuỗi ngày học, giới thiệu bạn bè) thay vì tường chặn.
- Đo chi phí theo token thật (đã có log `llm_usage`, `gemini_transcription_usage`).

## 8. Ngôn ngữ

- **Tiếng Anh và tiếng Trung làm song song trước** (nguồn mở rõ nhất; CC-CEDICT đã có).
- Tiếng Nhật và tiếng Hàn sau khi xác nhận giấy phép từ điển/danh sách tận nguồn.
- Người dùng mục tiêu ban đầu: người Việt (ngôn ngữ giải thích tiếng Việt).

## 9. Lộ trình

| Giai đoạn | Nội dung | Ghi chú |
|---|---|---|
| P0: Định hướng và nền | Tài liệu này; sửa tài liệu lệch hướng; phụ đề trước, Gemini dự phòng; hợp đồng API sinh từ backend (W04/W09) | |
| P1: Chất lượng nội dung | **Từ điển là nguồn sự thật cho EN + ZH** (ADR-017); lọc mục học theo giá trị, gộp trùng, thêm ngữ pháp; thẻ cách dùng; cloze ở câu mới | Sửa đúng vấn đề chất lượng đã thấy |
| P2: Giáo trình + chỉ mục đoạn trích | Nhập khung mở EN/ZH; chỉ mục từ và ngữ pháp trên toàn kho video; bài 5 phút; knowledge base đầu tiên | |
| P3: Người đồng hành bản đầu | Hội thoại theo chủ đề video, thang gợi ý, tự sửa lỗi; chữ trước hoặc giọng nói trên thiết bị | Cần ADR agent |
| P4: Ghi nhận "dùng được" + agent toàn diện | Dùng đúng trong hội thoại/tình huống mới thành Evidence có kiểm soát; bộ nhớ người học; lập kế hoạch; model Live cao cấp | Cần ADR thay ADR-014 |

## 10. Thước đo

Đo kết quả học, không đo số bài đã làm: tỷ lệ nhớ sau 7 và 30 ngày; tỷ lệ tự dùng đúng từ
hoặc cấu trúc trong hội thoại; tỷ lệ dùng đúng ở tình huống mới; chi phí AI trên mỗi người
học tích cực.

## 11. Chưa chốt

- Trình độ người học mục tiêu chính (mới bắt đầu hay trung cấp).
- Hội thoại bắt đầu bằng chữ hay giọng nói.
- Mức độ và cách tính lời nói thành Evidence (P4).
- Mô hình kinh doanh cụ thể (gói, giá theo khu vực, B2B).

## Nguồn

- Nation — các thành phần của kiến thức từ vựng: https://www.researchgate.net/figure/Components-of-vocabulary-knowledge-Nation-2001-p-27_tbl1_318459532
- Teng & Zhang (2024), involvement load: https://journals.sagepub.com/doi/full/10.1177/13621688211008798
- Kim & Webb (2022), spaced practice: https://www.researchgate.net/publication/358406370_The_Effects_of_Spaced_Practice_on_Second_Language_Learning_A_Meta-Analysis
- Lyster & Saito (2010), oral corrective feedback: https://eric.ed.gov/?id=EJ892626
- Pushed output: https://files.eric.ed.gov/fulltext/EJ1127288.pdf
- CEFR-J profiles: https://github.com/openlanguageprofiles/olp-en-cefrj
- NGSL: https://www.newgeneralservicelist.com/new-general-service-list
- CC-CEDICT: https://cc-cedict.org/wiki/
- EDRDG licence (JMdict): https://www.edrdg.org/edrdg/licence.html
- Wiktionary copyrights: https://en.wiktionary.org/wiki/Wiktionary:Copyrights
- English Vocabulary Profile terms: https://englishprofile.org/?menu=english-vocabulary-profile
- Idea–expression dichotomy: https://pressbooks.uiowa.edu/intro-ip/part/the-idea-expression-dichotomy/
