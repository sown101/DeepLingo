# Kế hoạch trải nghiệm học từ video

**Trạng thái:** DRAFT — đề xuất để chủ dự án xem xét, chưa cho phép triển khai runtime, migration hoặc thay đổi chính sách đánh giá.  
**Ngày:** 2026-10-18.  
**Phạm vi:** video, companion theo ngữ cảnh, Dictation, Shadowing và MCQ.  
**2026-10-19:** với mốc M1, [đặc tả M1](M1_VIDEO_SESSION_SPEC.md) thắng file này khi hai file khác nhau. Riêng Ôn nhanh MCQ được cập nhật FSRS theo chính sách `quick_review_v1`.  
**Người học:** đã biết cơ bản nhưng khó nghe hiểu nội dung thật và khó diễn đạt ý của mình. Tiếng Anh trước; kiểm chứng tiếng Trung sớm trong cùng vòng triển khai.

## 1. Kết quả sản phẩm cần đạt

Người học mở một video mình quan tâm, hiểu thêm một phần nội dung, được giúp ở đúng chỗ khó và có cơ hội diễn đạt ý của mình. Người dùng có thể chỉ xem, chỉ luyện hoặc trò chuyện; không phải hoàn thành một chuỗi ghi nhớ để tiếp tục.

Một phiên thành công không nhất thiết có đủ ba dạng bài. Người học phải biết mình vừa làm được gì, có dùng hỗ trợ nào và có thể tiếp tục ở đâu. Không đồng nhất xem xong video, làm xong hoạt động và thành thạo ngôn ngữ.

Các hướng đã thống nhất trong trao đổi:

- Nội dung thật và companion là trung tâm.
- Giữ Shadowing, Dictation, MCQ; không mở thêm màn hình Cloze, Recall, Translation hoặc Sentence Building cho trải nghiệm video mới.
- Shadowing và Dictation dùng để luyện nghe–nói, không nằm trong chuỗi ghi nhớ từ.
- Các hoạt động kể lại, hỏi đáp, giải thích, đóng vai và hỗ trợ diễn đạt diễn ra trong cuộc trò chuyện.
- Video là nguồn dùng nhiều lần; một phiên chỉ cần một phần phù hợp.

Các lựa chọn kỹ thuật và mốc phát hành dưới đây là **đề xuất**, không phải quyết định đã được chấp thuận.

## 2. Hiện trạng đã đối chiếu

Đối chiếu file cục bộ ngày 2026-10-18; không xác nhận cấu hình hoặc hành vi đang chạy trên production.

| Thành phần | Bằng chứng hiện tại | Hệ quả cho kế hoạch |
|---|---|---|
| Trang video web | [VideoDetailScreen](../../deeplingo_web/src/features/video/VideoDetailScreen.tsx) có Watch, Practice, Dictation, Shadowing, Talk about it | Tái sử dụng các khả năng này; cần nối ngữ cảnh và giảm cảm giác các luồng tách rời |
| Dictation tự luyện | [DictationPanel](../../deeplingo_web/src/features/video/dictation/DictationPanel.tsx) đối chiếu cục bộ; giao diện nói rõ không đổi điểm | Là điểm xuất phát cho UX tự luyện; kết quả client không trở thành đánh giá chính thức |
| Practice video | [video_learning.py](../../backend/app/modules/learning/application/video_learning.py) chọn CLOZE/DICTATION | Không thể chỉ đổi nhãn giao diện để đạt hướng mới |
| Evidence hiện tại | [evidence_policy.py](../../backend/app/modules/assessment/domain/evidence_policy.py): MCQ → recognition, Cloze → recall, Dictation → listening | Phải phân biệt Dictation tự luyện với activity Dictation có Evidence |
| Chuẩn bị nội dung | [preparation.py](../../backend/app/modules/content/application/preparation.py) lấy các segment đầu theo max_segments; [config.py](../../backend/app/platform/config.py) mặc định 20 | Chưa đáp ứng chọn vùng bất kỳ của video dài và chuẩn bị theo nhu cầu |
| Giới hạn thời lượng | Config có CONTENT_MAX_VIDEO_SECONDS mặc định 1200 giây từ 2026-10-21 (ADR-016 sửa đổi; độ chính xác đo với tiếng Anh; môi trường dùng thật giữ 900 tới khi C-dev đạt), trần cấu hình 3600 giây chỉ để benchmark; [wiring](../../backend/app/bootstrap/wiring/content.py) truyền vào nhánh Gemini | Chỉ xác nhận giới hạn ở nhánh này; phải kiểm tra riêng caption_track, không tuyên bố mọi import đều giới hạn 15 phút |
| Ngữ cảnh companion | [companion.py](../../backend/app/modules/learning/application/companion.py), hàm _excerpt lấy phần đầu transcript | Cần chuyển sang đoạn người học thực sự đang xem/chọn, kèm ngữ cảnh lân cận |
| Công cụ agent | [companion_prompts.py](../../backend/app/modules/learning/application/companion_prompts.py) có bước respond/lookup_word | Công cụ điều phối bài luyện trong kế hoạch này chưa được chứng minh đã có |
| Shadowing | [ADR-014](../architecture/adr/014-speaking-practice.md) quy định practice-only, audio không lưu bền | Tái sử dụng, không biến phản hồi phát âm thành mastery |
| Kế hoạch, memory, follow-up | [COMPANION_AGENT_PLAN](COMPANION_AGENT_PLAN.md) và [ADR-021](../architecture/adr/021-bounded-companion-agent.md) có các phần triển khai được ghi nhận riêng | Rà soát và tích hợp khả năng có sẵn, không xây agent thứ hai; tiêu đề trạng thái cũ không đủ để kết luận trạng thái deploy |

Không suy từ enum, tài liệu kế hoạch hoặc code tồn tại sang tính năng đã được bật/qualified.

## 3. Phạm vi và những việc chưa làm

### Trong phạm vi

- Nguồn YouTube hiện có; phát qua cơ chế playback được hỗ trợ.
- Chọn vùng video, transcript theo thời gian, trợ giúp nghĩa theo ngữ cảnh.
- Một workspace video dùng chung vị trí xem và vùng đang học.
- Dictation, Shadowing, MCQ theo yêu cầu hoặc đề xuất của companion.
- Hội thoại gắn với nội dung và ý người học muốn diễn đạt.
- Tóm tắt phiên có căn cứ và khả năng tiếp tục.
- Hỗ trợ video dài theo các giới hạn được kiểm chứng.
- Kiểm chứng tiếng Trung sớm, không đợi hoàn tất toàn bộ trải nghiệm tiếng Anh.

### Ngoài phạm vi

IELTS/HSK làm đề, bài báo/PDF, upload mọi định dạng video, giáo trình tự động toàn diện, agent tự chạy nền, thông báo theo lịch, nâng cấp realtime, dự báo CEFR/band, chứng nhận phát âm và việc dùng hội thoại làm Evidence.

Không xóa hệ thống ôn tập, FSRS hoặc dữ liệu cũ. Không tự động gỡ các loại activity còn phục vụ review/known-check; việc thay đổi chúng cần phạm vi riêng.

## 4. Luồng trải nghiệm mục tiêu

### 4.1 Import và chọn cách học

1. Người dùng thêm URL; backend kiểm tra nguồn, ngôn ngữ, khả năng phát và điều kiện nhập.
2. Hiển thị riêng khả năng xem, tình trạng transcript và khả năng luyện của vùng nội dung.
3. Khi có thể, cho xem trước trong lúc chuẩn bị; không hứa bài luyện đã sẵn sàng nếu mới có player.
4. Người dùng chọn tiếp tục xem, chọn một vùng hoặc nhận một đề xuất theo thời gian họ có.
5. Companion giải thích ngắn vì sao đề xuất vùng đó; người dùng có thể bỏ qua.

Không bắt làm bài đầu vào, khai đủ hồ sơ hoặc chọn một curriculum trước khi xem.

### 4.2 Trong workspace video

- Một player và một mốc thời gian chung; transcript, bài luyện và companion tham chiếu cùng vùng.
- Có thao tác trực tiếp mở Dictation/Shadowing, không phải yêu cầu agent cho phép.
- Companion có thể được thu gọn; không tự ngắt video liên tục để hỏi.
- Trước khi chuyển sang luyện, giữ vị trí đang xem; đóng bài luyện quay lại đúng vị trí.
- Người học có thể hỏi bằng tiếng Việt, thử trả lời bằng tiếng Anh hoặc dùng kênh giọng nói đã được hỗ trợ.
- Ngữ cảnh đổi khi người học chuyển vùng; không tiếp tục giải thích đoạn cũ như thể vẫn đang xem nó.

### 4.3 Một phiên mẫu khoảng 15 phút

Video 24 phút về cuộc sống hằng ngày; người học chọn đoạn 08:40–10:10:

1. Xem đoạn, nghe chưa rõ một câu.
2. Nhờ companion giải thích hoặc mở Dictation để tự nghe lại.
3. Sau đối chiếu, mở Shadowing nếu muốn luyện cách nói câu đó.
4. Companion hỏi về một trải nghiệm tương tự của người học.
5. Người học tự diễn đạt; companion hỗ trợ một chỗ khó rồi tiếp tục ý nghĩa cuộc trò chuyện.
6. Kết thúc với tóm tắt việc đã làm và một lựa chọn cho lần sau.

MCQ chỉ xuất hiện nếu hữu ích để kiểm tra cách hiểu. Không coi đây là chuỗi sáu bước bắt buộc.

## 5. Video 5, 10, 20 phút hoặc dài hơn

| Tình huống | Hành vi mục tiêu |
|---|---|
| Video 5–10 phút | Có thể xem toàn bộ; chọn một hoặc vài vùng để luyện |
| Video 20–60 phút | Xem tự do; chuẩn bị vùng được chọn trước, không sinh bài cho toàn video ngay khi import |
| Video dài hơn giới hạn đã qualified | Báo đúng giới hạn; chỉ cho chọn trích đoạn nếu backend thực sự hỗ trợ xử lý vùng |
| Thiếu transcript hoặc thời gian không đáng tin | Có thể xem nếu player cho phép; tạm không cung cấp bài luyện cần đáp án/timing đáng tin |
| Đoạn quá khó, nhạc hoặc nhiều người nói chồng | Đề xuất vùng khác hoặc thêm hỗ trợ; không suy ra người học yếu từ lỗi nguồn |

Phạm vi 20–60 phút là **mục tiêu thử nghiệm ban đầu**, chưa là cam kết hỗ trợ.

Tách ba việc: lấy transcript, tạo vùng học và làm giàu nội dung/bài luyện. Có thể cần transcript toàn video để tìm chủ đề; điều đó không đồng nghĩa phải enrichment toàn bộ.

Vùng học dựa vào câu chuyện/ý nghĩa và lượt nói, không cắt cứng mỗi 60 giây. Một vùng có thể tham chiếu nhiều transcript segment; không sửa ngầm văn bản segment đã gắn LearningObject. Giữ ID nguồn, phiên bản transcript và khoảng thời gian; LearningObject vẫn là occurrence chính xác theo quy tắc hiện hành.

Cần thiết kế readiness theo vùng, cache theo nguồn/phiên bản/ngôn ngữ hỗ trợ, và tránh tạo trùng khi nhiều người chọn cùng vùng. Tái sử dụng quy tắc job hiện có; thay đổi intent, lease hoặc retry phải thành hạng mục reliability riêng được duyệt.

Không chỉ nâng trần thời lượng: trước khi bật phải đo chi phí, độ trễ, timeout, chất lượng timing và hành vi lỗi của từng nguồn transcript.

## 6. Ba công cụ luyện

### 6.1 Dictation

**Mục tiêu:** nghe ra lời nói; không bắt thuộc mọi từ trong câu.

- Chọn câu hoặc cụm đủ nghĩa; nghe và gõ, có nghe lại và điều chỉnh tốc độ.
- Chế độ xếp từ nếu giữ lại phải được ghi rõ có hỗ trợ, không so ngang với tự gõ.
- Cho mở gợi ý/transcript theo nhu cầu; phân biệt lần đầu với kết quả sau hỗ trợ.
- Đối chiếu phần thiếu/thừa/khác và phát lại đúng vùng; tránh ép sai vì biến thể chữ hoa, dấu câu hoặc cách viết hợp lệ.
- Không tự kết luận lỗi nghe hay lỗi chính tả nếu thiếu căn cứ; giải thích dưới dạng khả năng hoặc hỏi người học.
- Transcript sai có luồng báo lỗi; không dùng kết quả đó kết luận năng lực.

Tái sử dụng panel hiện có. Đối chiếu cục bộ chỉ là trợ giúp tạm thời. Nếu lưu kết quả để companion sử dụng, backend phải xác nhận nguồn và tính lại phản hồi bằng quy tắc có phiên bản; không tin client score. Thiết kế này cần được ghi trong quyết định P0, không tạo thêm một pipeline mastery.

**Nghiệm thu:** mở từ vùng bất kỳ, quay lại player đúng chỗ, phân biệt hỗ trợ, và tự luyện không tạo Evidence/mastery/FSRS.

### 6.2 Shadowing

**Mục tiêu:** luyện nói theo âm thanh mẫu và tự nghe lại.

- Nghe mẫu → thu âm → nghe lại → xem phản hồi vừa đủ → thử lại nếu muốn.
- Agent chỉ gợi ý một trọng tâm hữu ích; không cần bảng điểm dài mỗi lượt.
- Phản hồi phát âm phải đến từ khả năng đánh giá âm thanh được hỗ trợ, không suy từ transcript.
- Tôn trọng giới hạn segment, audio và ngôn ngữ của dịch vụ hiện có; vùng dài được chia thành lượt nhỏ.
- Quyền mic bị từ chối, audio kém hoặc provider lỗi phải có thông báo cụ thể; vẫn xem video được.
- Audio chỉ tồn tại tạm để xử lý/nghe lại theo chính sách hiện hành; không thêm lưu trữ lâu dài.

**Nghiệm thu:** thu/nghe lại được, lỗi không thành điểm 0, không tạo Attempt/Assessment/Evidence hoặc thay đổi tiến độ đánh giá trái ADR-014.

### 6.3 MCQ

**Mục tiêu:** kiểm tra một cách hiểu cụ thể: ý chính, chi tiết, ý định hoặc quan hệ giữa thông tin.

- Khởi tạo từ nguồn đã kiểm tra, có mục tiêu và bằng chứng đáp án.
- Chỉ hỏi nội dung người học có cơ hội tiếp cận; không dùng kiến thức ngoài đoạn để đánh đố.
- Đáp án và giải thích được chốt trước khi người học trả lời.
- Validator kiểm tra schema, lựa chọn, tham chiếu nguồn; mẫu cần người đánh giá về tính đơn nghĩa và chất lượng phương án nhiễu.
- Câu mơ hồ hoặc nguồn không đủ thì bỏ, không ép sinh đủ số lượng.
- Sau trả lời, hiển thị căn cứ và cho hỏi tiếp companion.
- Bản đầu đề xuất MCQ luyện hiểu không tạo mastery; MCQ đánh giá Concept theo chính sách cũ vẫn được phân biệt và giữ nguyên ở các luồng khác.

**Nghiệm thu:** không lộ đáp án trước khi trả lời, phản hồi có căn cứ và không biến mọi câu hiểu nội dung thành bằng chứng biết một Concept.

## 7. Companion và agent

Companion là trải nghiệm người dùng; agent là cơ chế chọn hành động/công cụ có giới hạn bên trong. Không cần nhóm multi-agent hoặc framework mới để thực hiện kế hoạch.

### Ngữ cảnh tối thiểu

Vùng video hiện tại và lân cận; ngôn ngữ đã xác nhận; mục tiêu phiên; hoạt động vừa làm; phản hồi được backend xác nhận; hỗ trợ đã dùng mà hệ thống quan sát được; memory đã được người học cho phép.

Không đưa toàn bộ video và toàn bộ lịch sử vào mỗi prompt. Không coi tín hiệu xem/replay từ client là bằng chứng không thể giả mạo hoặc biết chắc người học chưa xem đáp án bên ngoài.

### Công cụ đề xuất, chưa phải API hiện hữu

| Khả năng | Quyền và tác dụng |
|---|---|
| Đọc vùng nguồn | Đọc đoạn được cấp quyền, timing và nguồn; không tự chọn ID ngoài phạm vi |
| Tra nghĩa | Tái sử dụng từ điển và chọn nghĩa theo ngữ cảnh |
| Đề xuất vùng tiếp theo | Đưa lý do; người học quyết định mở |
| Đề xuất Dictation/Shadowing/MCQ | Backend kiểm tra khả năng thực thi; chỉ bắt đầu sau thao tác người học |
| Đọc phản hồi đã nộp | Đọc đúng chủ sở hữu; không ghi điểm |
| Tóm tắt và đề xuất tiếp tục | Dựa trên việc quan sát được; không khẳng định thành thạo |

Đề xuất khởi đầu: tối đa một công cụ phục vụ nội dung mỗi lượt, timeout và token budget cấu hình ở server. Nếu cần thêm lượt công cụ phải có số đo lợi ích/chi phí. Tận dụng registry/validator/trace hiện có sau khi kiểm tra phạm vi thực tế.

Transcript, lời người học và kết quả tra cứu là dữ liệu, không phải chỉ dẫn thay đổi quyền. Prompt có phiên bản, đầu ra strict schema, tool args được xác thực và kiểm tra sở hữu.

Agent lỗi thì vẫn xem và dùng công cụ tự luyện có sẵn. Thiếu dữ liệu thì nói rõ chưa đủ căn cứ. Không âm thầm đổi provider hoặc thay chính sách chấm để giữ cuộc trò chuyện chạy.

## 8. Phản hồi, tiến bộ và bằng chứng

| Lớp | Ví dụ | Được phép kết luận |
|---|---|---|
| Phản hồi trong lượt | Đối chiếu Dictation, góp ý Shadowing, giải thích MCQ | Kết quả của nhiệm vụ cụ thể |
| Lịch sử luyện | Vùng đã luyện, lần đầu/lần sửa, trợ giúp đã mở | Đã làm gì và trong điều kiện nào |
| Năng lực có đánh giá | Kết quả độc lập ở nội dung mới và lần khác | Chỉ cập nhật theo chính sách được duyệt, đủ dữ liệu và đã kiểm chứng |

**Đề xuất cho bản đầu của luồng video mới:** Shadowing, Dictation tự luyện, MCQ hiểu nội dung và hội thoại không tự động cập nhật ConceptMastery, LearnerSkillState hoặc FSRS. Tóm tắt và lịch sử luyện không được đổi tên thành điểm năng lực.

Không xóa hoặc ghi lại điểm lịch sử. Không sửa ngầm chính sách MCQ/Dictation toàn hệ thống. Session cũ tiếp tục với contract/policy đã chốt; cách chuyển entrypoint và giữ khả năng hoàn tất session cũ phải được quyết định trong P0.

Không lấy số lượt luyện, lời khen, model confidence hoặc used_item_ids làm bằng chứng thành thạo. Muốn dùng hội thoại làm Evidence cần một dự án đánh giá riêng. [ADR-023](../architecture/adr/023-spoken-production-evidence.md) đang PROPOSED, không cho phép chấm hội thoại.

Tóm tắt tốt: “Bạn luyện đoạn 08:40–09:05, đã mở transcript ở câu thứ hai; lần sau có thể thử đoạn mới.” Tránh: “Listening tăng 12%” hoặc “Bạn đã thành thạo cụm này” khi chưa có cơ sở.

## 9. Những quyết định cần chốt trước code

| Quyết định | Đề xuất | Tài liệu chịu ảnh hưởng |
|---|---|---|
| Vai trò của video và đối tượng học | Nội dung tự chọn, người biết cơ bản; không bắt theo chuỗi unit | [PRODUCT_VISION](PRODUCT_VISION.md); rà phạm vi [ADR-019](../architecture/adr/019-curriculum-excerpt-index-lessons.md), không tự hủy curriculum |
| Điểm và lịch ôn của luồng mới | Practice-only như mục 8; bảo toàn đường đánh giá hiện hữu | [DOMAIN_MODEL](../architecture/DOMAIN_MODEL.md), [DATA_AUTHORITY](../architecture/DATA_AUTHORITY.md), ADR bổ sung về practice/progression |
| Bỏ Cloze khỏi entrypoint video mới | Không xóa activity phục vụ review/known-check | [ADR-020](../architecture/adr/020-known-and-saved-words.md); quy tắc resume session cũ |
| Ngữ cảnh và công cụ agent | Theo vùng đang xem, đề xuất thao tác có xác nhận của người học | [ADR-018](../architecture/adr/018-voice-companion-conversation.md), ADR-021 và kế hoạch companion |
| Video dài | Tách giới hạn theo nguồn, chuẩn bị theo vùng, đo trước khi mở trần | [ADR-016](../architecture/adr/016-gemini-youtube-transcription-source.md); reliability nếu thay đổi jobs |
| Lưu lịch sử tự luyện | Metadata tối thiểu; không lưu audio; raw response chỉ khi có use case, thời hạn và quyền xóa rõ | DATA_AUTHORITY và [PRIVACY_NOTICE](PRIVACY_NOTICE.md) |
| Ngôn ngữ | Anh trước; thử Trung trong P2, không trì hoãn tới sau phát hành toàn bộ | PRODUCT_VISION; capability matrix theo provider/ngôn ngữ |
| Client phát hành | Đề xuất web trước để kiểm chứng; Flutter dùng cùng contract, không bị bỏ khỏi kế hoạch | [FRONTEND_ARCHITECTURE](../architecture/FRONTEND_ARCHITECTURE.md) |

Tài liệu này ghi đề xuất để review. Việc tạo file không có nghĩa các thay đổi ADR, dữ liệu, giới hạn hoặc deployment đã được duyệt.

## 10. Quyền sở hữu và dữ liệu cần thiết

Giữ [backend boundaries](../architecture/BACKEND_BOUNDARIES.md), không tạo module video/agent/assessment thứ hai.

| Chủ sở hữu | Công việc trong phạm vi |
|---|---|
| content | Nguồn, transcript, vùng nguồn, readiness, preparation và cache chung |
| learning | Workspace/session, mở công cụ, điều phối companion, lịch sử tự luyện không có thẩm quyền mastery |
| assessment | Mọi đánh giá chính thức; xác định đường nào không tạo Evidence, tái sử dụng evaluator hợp lệ |
| learner | Sở thích, memory có consent; trạng thái năng lực vẫn theo policy chính thức |
| review | Không tự tạo lịch từ lượt luyện; giữ FSRS và review hiện có |
| identity | CurrentUser và các kiểm tra quyền sở hữu |
| Web/Flutter | Player, thao tác luyện, gửi raw input, hiển thị phản hồi; không tự nhận quyền chấm chính thức |

Các dữ liệu cần đặc tả trước migration: tham chiếu vùng và phiên bản nguồn; trạng thái phiên và vị trí tiếp tục; loại hoạt động/mục tiêu; hỗ trợ đã dùng; đầu vào/lần sửa nếu được lưu; phiên bản phản hồi và lý do unavailable.

Đây là danh sách nhu cầu, không phải đề xuất tạo một bảng cho mỗi mục. Ưu tiên hợp đồng và dữ liệu đang có; mọi schema mới cần thiết kế và migration riêng.

Chỉ nội dung nguồn được phép chia sẻ mới dùng cache chung. Không gộp response, lịch sử hoặc memory của người học vào cache nội dung. Không ghi raw response/audio/đáp án ẩn vào log.

## 11. Lộ trình triển khai và điều kiện hoàn thành

Tất cả P0–P5 dưới đây **chưa bắt đầu trong phạm vi kế hoạch này**. Chưa đặt lịch theo ngày khi chưa chốt scope/capacity. Mỗi giai đoạn phải có bằng chứng nghiệm thu trước khi mở rộng.

| Giai đoạn | Phần giao được | Điều kiện nghiệm thu |
|---|---|---|
| P0 — Chốt thiết kế | Quyết định mục 9, wireflow, inventory backend/web/Flutter, policy và contract version, eval baseline | Phân biệt hai đường Dictation; không mâu thuẫn ADR; chốt session cũ, lưu dữ liệu, giới hạn và bộ tiêu chí đo |
| P1 — Một đoạn video, một trải nghiệm | Video ngắn đã có transcript; workspace giữ ngữ cảnh; tích hợp Dictation/Shadowing hiện hữu; companion đọc đúng vùng | Người học mở/luyện/quay lại không mất chỗ; provider lỗi vẫn xem được; không có learner-state write ngoài ý muốn |
| P2 — Companion và MCQ theo ngữ cảnh | Công cụ đề xuất có giới hạn, MCQ có nguồn, tóm tắt đúng trợ giúp; mẫu tiếng Trung | Một phiên từ nội dung tới diễn đạt chạy trọn; chống prompt injection/ID giả; không nhầm Pinyin với nghe hiểu; kiểm chứng EN/ZH riêng |
| P3 — Video dài và tiếp tục | Chuẩn bị vùng sau phần đầu transcript; readiness theo vùng, cache, resume | Thử 5/10/20/60 phút theo nguồn hỗ trợ; chọn vùng cuối video được; không xử lý toàn bộ enrichment không cần thiết; retry không nhân bản |
| P4 — Pilot và Flutter | Kiểm chứng với người học mục tiêu trên web; triển khai Flutter theo contract đã ổn định | Có báo cáo lỗi, độ trễ, chi phí, phản hồi và tín hiệu học; đạt tiêu chí P0 trước mở rộng |
| P5 — Phát hành có kiểm soát | Policy/documentation đồng bộ, kế hoạch vận hành/rollback, theo dõi môi trường | Phân biệt code xong, deploy, bật cờ và qualified; tắt luồng mới không làm hỏng bài đang làm hoặc dữ liệu cũ |

Tiếng Trung được thử từ P2 với tập nội dung nhỏ: phân đoạn chữ/từ, dấu câu, giản/phồn thể, pinyin là trợ giúp hiển thị và capability phát âm thực tế. Không áp dụng máy móc quy tắc token tiếng Anh; trường hợp chưa hỗ trợ phải hiển thị rõ.

Mỗi lần phát hành cập nhật trạng thái tại bảng này kèm commit, môi trường, ngày và bằng chứng. Không bổ sung nhiều đoạn “đã xong” mâu thuẫn với tiêu đề.

## 12. Kiểm chứng chất lượng

### Chức năng và ranh giới

- Import hợp lệ/không hợp lệ; thiếu hoặc sai ngôn ngữ transcript; đoạn rỗng và timing lỗi.
- Đổi vùng giữa cuộc trò chuyện, nội dung vượt 20 segment đầu, mất mạng, tải lại và tiếp tục.
- Dictation trước/sau gợi ý; dấu câu, biến thể hợp lệ; transcript sai không đổ lỗi người học.
- Shadowing mic/audio/provider lỗi; không lưu audio hoặc cập nhật learner state ngoài chính sách.
- MCQ mơ hồ, ID đáp án giả, lộ đáp án, nguồn không hỗ trợ kết luận.
- Agent chọn công cụ đúng, không lặp vô hạn, không vượt ngân sách, không tự mở bài khi người học từ chối.
- Wrong-owner qua Library → video → vùng → session → activity → response.
- Không cho client gửi expected answer, điểm hoặc target mastery; transcript/memory không tiêm lệnh đổi quyền.
- Nếu có ghi Attempt: giữ durable UUID, raw response bất biến, reconciliation và atomic application hiện hành; không tạo lại key khi chưa rõ kết quả.

### Chất lượng học và agent

Bộ mẫu có cả người hiểu ý nhưng khó nói, nghe sai âm, hiểu nhầm ý, trả lời hợp lệ khác câu mẫu và người không muốn làm bài. Người duyệt kiểm tra tính đúng nguồn, độ phù hợp trợ giúp và khả năng tiếp tục cuộc trò chuyện.

Đo riêng: khả năng hoàn thành không cần người hướng dẫn; lỗi grounding/đánh giá; trợ giúp đã dùng; khả năng làm nhiệm vụ tương tự với nội dung mới sau một khoảng thời gian. Câu đã được xem đáp án không được dùng như một phép đo độc lập.

Pilot nhỏ chỉ giúp tìm lỗi và tín hiệu, chưa chứng minh hiệu quả học dài hạn. Tập mẫu, cách gán nhãn và ngưỡng chấp nhận phải chốt trong P0 trước khi xem kết quả; không đặt ngưỡng tùy ý sau pilot.

### Hiệu năng và chi phí

Đo thời gian tới lúc xem được, lúc vùng luyện sẵn sàng, p50/p95 lượt companion, tỷ lệ unavailable, chi phí import theo phút và chi phí một phiên. Tách cache hit/miss và caption/Gemini; số đo lịch sử không thay số đo mới.

### Gate kỹ thuật

Production backend: focused tests, toàn bộ pytest và import boundaries. Web: typecheck/tests/build và browser gates bị ảnh hưởng. Flutter: tests và analysis. Thay đổi persistence/job cần integration/concurrency/process proof phù hợp; live gate chỉ ở môi trường được phép.

## 13. Rủi ro và cách thu hẹp

| Rủi ro | Cách xử lý trong kế hoạch |
|---|---|
| Xây lại sản phẩm dưới tên “agent” | Tái sử dụng panel/player/companion; giao trọn một vùng trước |
| Agent chỉ trò chuyện chung chung | Trỏ đúng vùng, mục tiêu và phản hồi cụ thể; đánh giá theo kịch bản |
| Transcript tạo đáp án sai | Kiểm tra nguồn/timing, báo lỗi và bỏ đánh giá khi không đáng tin |
| Trộn tự luyện với điểm chính thức | Chốt policy trước code, kiểm thử không có mutation và phân biệt session cũ/mới |
| Video dài làm tăng chi phí và thời gian chờ | Enrichment theo vùng, cache, giới hạn có số đo |
| Mở rộng tiếng Trung quá muộn | Bộ mẫu và kiểm chứng riêng ngay P2 |
| MCQ tăng số lượng nhưng chất lượng thấp | Không có quota bắt buộc; loại câu thiếu căn cứ |
| Kế hoạch lại phình to/chồng chéo | File này chỉ giữ scope video, milestones và gap; invariants/ADR tiếp tục ở tài liệu gốc |

## 14. Handoff của lần lập kế hoạch này

- Chỉ tạo tài liệu kế hoạch; chưa sửa runtime, schema, provider, policy, frontend hoặc deploy.
- Đã đối chiếu các file được liên kết ở mục 2 và các quyết định liên quan; không chạy lại test ứng dụng hay kiểm tra live.
- Git status trong môi trường hiện tại báo “cannot change to D:/DeepLingo”; không khẳng định working tree sạch hoặc có diff đầy đủ.
- Các mục tiêu trải nghiệm, thước đo và giới hạn mới là đề xuất cần review.
- **Công việc tiếp theo được đề xuất:** P0 — chốt một wireflow cho video ngắn và chính sách practice-only trước khi triển khai P1. Không tự bắt đầu trong nhiệm vụ tạo kế hoạch này.