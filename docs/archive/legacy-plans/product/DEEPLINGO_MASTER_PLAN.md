# DeepLingo — Kế hoạch tổng thể điều chỉnh sản phẩm và triển khai

**Trạng thái:** DRAFT — bản đề xuất để xem xét; không tự thay thế PRODUCT_VISION hoặc ADR đã được chấp thuận.  
**Ngày:** 2026-10-19.  
**Phạm vi nhiệm vụ hiện tại:** lập kế hoạch; chưa triển khai code, schema, thay đổi chính sách hoặc deploy.  
**Chủ thể chốt định hướng:** chủ dự án. Các đề xuất chưa có quyết định được ghi riêng tại mục 15.  
**2026-10-19:** chủ dự án chốt phạm vi M1 (Q1–Q4) trong [đặc tả M1](M1_VIDEO_SESSION_SPEC.md); D2, D3 và D8 được giải quyết ở đó. Trạng thái chạy ở [STATUS](STATUS.md).

## 1. Hướng đi đề xuất

**DeepLingo là môi trường học ngoại ngữ từ nội dung thật, có companion giúp người học hiểu và diễn đạt được; mục tiêu thi là một hướng sử dụng của cùng môi trường đó.**

Người học có thể bắt đầu từ nội dung mình thích hoặc từ cuộc trò chuyện. Companion giúp nối việc hiểu nội dung với việc sử dụng ngôn ngữ. Khi người học có mục tiêu IELTS/HSK, bài luyện và kết quả thi thử định hướng việc học tiếp theo.

Ưu tiên tạo một vòng học đủ tốt trước khi tăng nguồn nội dung, dạng bài, ngôn ngữ hoặc mức tự chủ của agent.

### 1.1 Những điều người dùng đã xác định trong trao đổi

- Người học ban đầu đã biết cơ bản, nhưng nghe nội dung thật còn khó và khó diễn đạt ý mình.
- Muốn kết hợp khám phá nội dung với trò chuyện cùng companion.
- Tiếng Anh trước; tiếng Trung cần xuất hiện sớm.
- Giữ Shadowing, Dictation và Multiple Choice; Shadowing/Dictation không thuộc chuỗi luyện ghi nhớ.
- Tập trung vào agent, hạn chế xây thêm các dạng bài riêng rẽ.
- Muốn thêm nhiều nguồn như bài báo và đề luyện, đặc biệt IELTS/HSK.
- Cần làm rõ dự án trước khi viết lại hệ thống tài liệu.

### 1.2 Những lựa chọn của bản kế hoạch, chưa được coi là quyết định

Web là nơi kiểm chứng vòng học đầu tiên; Flutter theo cùng contract. Luồng video mới khởi đầu với phản hồi tự luyện, không tự tăng mastery/FSRS. IELTS bắt đầu bằng một phần Listening làm ngay trên DeepLingo. Nội dung luyện thi dùng bộ nhỏ đã kiểm duyệt trước khi mở import tùy ý. Thứ tự các mốc tại mục 12 là đề xuất.

Không suy từ việc người dùng yêu cầu lập kế hoạch sang việc đã duyệt các lựa chọn này.

## 2. Vì sao cần điều chỉnh

Chẩn đoán dưới đây dựa trên trao đổi và phần repository đã rà soát; chưa phải kết quả nghiên cứu người dùng hoặc chứng minh tất cả thành phần đều kém chất lượng.

| Vấn đề | Căn cứ và ý nghĩa | Điều chỉnh đề xuất |
|---|---|---|
| Trải nghiệm có nhiều điểm bắt đầu rời nhau | Trang video có Watch, Practice, Dictation, Shadowing, Talk about it; người học tự chọn đường đi | Một ngữ cảnh nội dung xuyên suốt, companion hỗ trợ chọn bước tiếp |
| Bài tập dễ trở thành trung tâm | Luồng video hiện chọn Cloze/Dictation theo occurrence và policy | Bắt đầu từ nhu cầu hiểu/diễn đạt, chọn công cụ khi hữu ích |
| Điểm hoạt động dễ bị diễn giải rộng | MCQ recognition và Dictation listening có policy Evidence; tự luyện lại có đường riêng | Phân biệt kết quả nhiệm vụ, lịch sử luyện và năng lực được đánh giá |
| Ngữ cảnh chưa đủ linh hoạt cho video dài | Chuẩn bị lấy phần đầu transcript; companion lấy excerpt đầu video trong phần code đã kiểm tra | Chọn và chuẩn bị vùng đang học, tiếp tục qua nhiều phiên |
| Định hướng cũ và mới khác nhau | Vision/ADR cũ có curriculum A1/HSK1 và Anh–Trung song song; trao đổi mới ưu tiên người biết cơ bản, Anh trước | Chốt thay đổi sản phẩm và cập nhật quyết định liên quan, không âm thầm bỏ quy tắc |
| Tài liệu trộn hiện trạng và lịch sử | Một số kế hoạch/ADR có dòng trạng thái đầu file cũ hơn các phần cập nhật bên dưới | Mỗi loại thông tin có một nơi chịu trách nhiệm, trạng thái có ngày và bằng chứng |
| Nguồn lực bị phân tán | Video, curriculum, agent, realtime, evidence, thi và nhiều client đều cần chất lượng riêng | Mở rộng theo mốc có điều kiện, chưa làm đồng thời mọi hướng |

Bằng chứng file và các giới hạn của lần rà soát video nằm trong [VIDEO_LEARNING_PLAN](VIDEO_LEARNING_PLAN.md), mục 2. Đây không phải lý do viết lại toàn bộ backend: quyền sở hữu dữ liệu, structured contracts, atomic assessment và module boundaries là những nền tảng cần giữ.

## 3. Người học, nhu cầu và giới hạn sản phẩm

### Người dùng đầu tiên

Người Việt học tiếng Anh, có kiến thức nền nhưng chưa theo kịp lời nói tự nhiên và hay phải dịch trong đầu khi diễn đạt. Đây là mô tả nhu cầu, không tự gán một chứng chỉ CEFR hoặc HSK cho mọi người.

Ba nhu cầu cần phục vụ:

1. “Tôi muốn hiểu video/bài viết này mà không phải tra cứu và chuyển ứng dụng liên tục.”
2. “Tôi muốn nói hoặc viết ý của mình, được giúp khi bí và sửa lỗi vừa đủ.”
3. “Tôi có mục tiêu thi và muốn biết sau một bài làm thì nên học gì tiếp.”

### Chưa ưu tiên

Người chưa có nền tảng cần một giáo trình nhập môn hoàn chỉnh; hệ thống quản lý lớp học; mọi kỳ thi; mọi ngôn ngữ; kho tài liệu không giới hạn; chứng nhận trình độ hoặc điểm thi.

Không loại bỏ các khả năng đã có cho nhóm khác. Đây là giới hạn đầu tư mới và đối tượng pilot, không phải lệnh xóa tính năng.

## 4. Vòng học chung

```mermaid
flowchart TD
    A[Nội dung người học chọn] --> C[Hiểu nội dung với hỗ trợ khi cần]
    B[Trò chuyện hoặc mục tiêu học] --> C
    C --> D[Thực hành phù hợp với khó khăn]
    D --> E[Diễn đạt ý của mình]
    E --> F[Phản hồi và ghi nhận điều kiện thực hiện]
    F --> G[Tiếp tục hoặc thử nội dung mới ở phiên sau]
    H[Bài luyện hoặc thi thử] --> I[Nộp bài và xem kết quả]
    I --> C
```

Đây là các khả năng nối với nhau, không phải chuỗi bắt buộc. Người học được xem tự do, từ chối câu hỏi hoặc dừng sau một hoạt động.

Phân biệt:

- **Nguồn:** video, bài viết, bộ đề.
- **Vùng học:** một đoạn đủ ngữ cảnh để nghe/đọc/trao đổi; không phải lúc nào cũng là một Concept.
- **Hoạt động:** việc người học thực hiện tại thời điểm đó.
- **Phiên:** khoảng làm việc do người học bắt đầu và kết thúc.
- **Mục tiêu:** dùng ngôn ngữ trong đời sống hoặc hướng tới một kỳ thi.

Các khái niệm UX này chưa quyết định bảng dữ liệu mới. Không đổi nghĩa Concept, LearningObject hoặc ReviewMode hiện hành chỉ để phù hợp màn hình mới.

### Ví dụ cùng một vòng học

| Điểm bắt đầu | Cách học tiếp | Kết quả cần thấy |
|---|---|---|
| Video về công việc | Nghe một vùng, Dictation khi cần, kể chuyện của mình | Hiểu vùng đó và diễn đạt được một ý với mức hỗ trợ rõ |
| Trò chuyện về cuối tuần | Companion đưa một đoạn liên quan khi hữu ích; người học được chọn mở | Nội dung phục vụ cuộc nói chuyện, không ép người học rời ý đang nói |
| Bài báo về môi trường | Đọc một phần, hỏi nghĩa trong ngữ cảnh, trình bày quan điểm | Phân biệt hiểu ý tác giả với ý kiến cá nhân |
| Một phần IELTS Listening | Làm độc lập, xem lại câu sai, luyện đúng đoạn, thử câu mới sau | Kết quả gốc và kết quả sau trợ giúp được giữ riêng |

## 5. Cấu trúc trải nghiệm đề xuất

- **Trang bắt đầu:** tiếp tục việc đang làm, thêm nội dung, mở companion hoặc vào mục tiêu luyện thi đã hỗ trợ. Không phủ đầy bằng nhiều chỉ số chưa giải thích được.
- **Thư viện:** nội dung người dùng có quyền truy cập, trạng thái chuẩn bị, vùng đang học và mục đã lưu.
- **Không gian học:** nội dung, công cụ luyện và companion dùng chung ngữ cảnh; chuyển chế độ không mất chỗ.
- **Luyện thi:** chọn phạm vi, điều kiện làm, bài đang làm và kết quả; sau nộp nối về companion.
- **Tiến bộ:** việc đã làm, mức hỗ trợ, bằng chứng đáng tin và lựa chọn tiếp theo. Điểm thi, mastery cũ và lịch sử tự luyện không bị nhập thành một điểm chung.

Đây là cấu trúc thông tin, chưa chốt số tab hoặc layout. Wireflow và khả năng truy cập phải được kiểm chứng trước khi chỉnh cả web lẫn Flutter.

## 6. Chiến lược nội dung

### Video: phạm vi triển khai đầu tiên

Thực hiện theo [kế hoạch video](VIDEO_LEARNING_PLAN.md): vùng học, video dài, transcript, Dictation/Shadowing/MCQ, agent và các gate P0–P5. File tổng thể chỉ quản lý vị trí của video trong lộ trình; không sao chép đặc tả chi tiết.

### Bài viết và báo: mở rộng vòng học đã ổn định

Bắt đầu bằng số nguồn và định dạng nhỏ, có nguồn gốc và điều kiện sử dụng rõ. Cần giữ tiêu đề, tác giả/nguồn, thời điểm, phiên bản và tham chiếu đoạn văn.

Tách trích xuất nội dung khỏi suy luận của agent; xử lý link hỏng, bài sửa đổi hoặc không lấy được nội dung. Không hứa import mọi trang, không mặc định vượt paywall.

Trải nghiệm chính: đọc → tra cứu/giải thích → MCQ khi hữu ích → trao đổi và diễn đạt. Nếu dùng TTS cho bài viết, phải gọi đúng là giọng tổng hợp; không coi đó là bản ghi nói tự nhiên hoặc tự bật Shadowing cho mọi bài.

### Kho nội dung và nội dung do AI tạo

Nội dung chung có thể được chuẩn bị một lần theo phiên bản/ngôn ngữ; lịch sử và phản hồi cá nhân không đưa vào cache dùng chung. Dictionary tiếp tục là nguồn nghĩa theo [ADR-017](../architecture/adr/017-dictionary-grounded-meanings.md).

AI có thể soạn câu hỏi, giải thích và tình huống thực hành có kiểm tra. Gắn nhãn nội dung tạo mới; không biến ví dụ AI thành occurrence có thật trong nguồn. Nếu thiếu nguồn phù hợp, cho biết giới hạn thay vì tạo trích dẫn giả.

## 7. Bộ công cụ luyện tập

| Công cụ | Mục tiêu | Giới hạn diễn giải |
|---|---|---|
| Dictation | Nghe ra lời nói và tìm phần chưa nhận diện được | Chép đúng sau nhiều hỗ trợ khác với nghe hiểu độc lập |
| Shadowing | Nói theo, nghe lại và luyện một điểm phát âm/nhịp nói | Không chứng minh khả năng tự diễn đạt |
| MCQ | Kiểm tra một điểm hiểu hoặc phân biệt thông tin | Không chứng minh tự nhớ và tự sử dụng |
| Trò chuyện với companion | Kể lại, hỏi đáp, nêu ý kiến, đóng vai, tự sửa | Phản hồi hội thoại chưa là Evidence cập nhật năng lực |

Recall, Translation, Sentence Building hoặc Cloze có thể xuất hiện như cách trợ giúp trong hội thoại; chưa mở thêm chế độ học độc lập cho luồng mới.

**Ngoại lệ cần giữ rõ:** đề thi có dạng trả lời riêng. Điền thông tin, nối ý, chọn tiêu đề và bài viết không bị chuyển thành MCQ chỉ để giảm số dạng giao diện. Tối giản trải nghiệm tự luyện không có nghĩa mô phỏng sai kỳ thi.

Các activity đang phục vụ review/known-check được giữ tới khi có kế hoạch chuyển đổi riêng, không xóa chỉ vì không còn ở entrypoint mới.

## 8. Companion/agent là thành phần trung tâm như thế nào?

### Nhiệm vụ

Hiểu mục tiêu và ngữ cảnh hiện tại; giúp người học vượt một khó khăn; đề xuất hoạt động có lý do; phản hồi vừa đủ; nối phiên sau với việc đã quan sát được.

Không bắt người học dùng đúng một từ mục tiêu khi cách nói khác vẫn truyền đạt được ý. Nếu nhiệm vụ có mục tiêu ngôn ngữ cụ thể, giải thích mục tiêu đó thay vì đánh đồng mọi câu đúng nghĩa với thành thạo mục tiêu.

### Cách triển khai

Tái sử dụng companion, memory, kế hoạch và follow-up đã có sau khi kiểm chứng trạng thái từng phần. Một companion có thể dùng các lần gọi model chuyên biệt; chưa cần multi-agent, framework mới hoặc agent tự chạy không giới hạn.

```text
Yêu cầu người học + ngữ cảnh đã xác thực
→ agent chọn phản hồi hoặc đề xuất công cụ
→ backend kiểm tra quyền, chế độ, nguồn và ngân sách
→ công cụ thực hiện
→ agent nhận kết quả được phép và giải thích
→ người học quyết định bước tiếp
```

Nhóm công cụ: đọc vùng nguồn; tra nghĩa; đọc kết quả đã nộp; tìm vùng phù hợp; đề xuất luyện; tóm tắt và ghi nhớ theo consent. Chi tiết công cụ video theo kế hoạch con.

Ngữ cảnh ưu tiên đoạn đang học và lịch sử liên quan, không nhét toàn bộ thư viện vào prompt. Memory lưu sự kiện/sở thích có nguồn; nhận định về khó khăn được coi là giả thuyết có thể sửa, không phải chân lý chấm điểm.

### Giới hạn

- Backend kiểm soát hoạt động, expected answer, Assessment và Evidence; agent không ghi mastery/FSRS.
- Trong thi thử, không cấp công cụ hoặc dữ liệu cho phép gợi ý đáp án; hỗ trợ kỹ thuật được tách khỏi hỗ trợ nội dung.
- Lệnh trong transcript, tài liệu, memory hoặc tool output không được đổi quyền.
- Công cụ bị giới hạn số lượt, token, thời gian và quyền sở hữu; ghi trace tối thiểu không chứa nội dung nhạy cảm.
- Provider lỗi không biến thành người học trả lời sai; chức năng xem/đọc và tự luyện còn khả dụng phải tiếp tục dùng được.
- Không lấy việc thêm tool hoặc tăng số lượt gọi model làm chỉ số chất lượng agent.

Tiêu chí chính là đúng ngữ cảnh, giúp đúng chỗ, phản hồi có căn cứ, không vượt quyền và có độ trễ/chi phí chấp nhận được.

## 9. Đánh giá người học

### Ba lớp được hiển thị riêng

1. **Phản hồi:** câu trả lời này phù hợp tới đâu và nên sửa gì.
2. **Lịch sử luyện:** đã làm gì, lần đầu hay làm lại, có hỗ trợ nào được hệ thống quan sát.
3. **Năng lực được đánh giá:** kết luận được chấp nhận theo chính sách, từ nhiều cơ hội độc lập và nội dung phù hợp.

Bài học và điểm thi là hai góc nhìn khác. Không quy đổi số video xem, lượt shadowing hoặc điểm mastery thành IELTS band/HSK level.

### Đề xuất bản đầu

Luồng video mới dùng phản hồi/lịch sử tự luyện; không tự tăng ConceptMastery, LearnerSkillState hoặc FSRS. Giữ đường đánh giá cũ và điểm lịch sử theo chính sách hiện hữu; chỉ chuyển entrypoint sau khi quyết định chính thức.

Một MCQ hiểu toàn đoạn không tự gắn với một Concept chỉ để đi qua pipeline cũ. Nếu phát sinh đánh giá chính thức mới, mở rộng contract trong module assessment với mục tiêu và policy rõ; không tạo hệ chấm thứ hai trong agent.

Shadowing và hội thoại vẫn practice-only theo [ADR-014](../architecture/adr/014-speaking-practice.md). [ADR-023](../architecture/adr/023-spoken-production-evidence.md) hiện là đề xuất cho một đường spoken production hẹp, không cho phép dùng hội thoại làm Evidence.

### Đánh giá chính thức về sau

Trước khi dùng tín hiệu mới cập nhật năng lực: định nghĩa điều cần đo; xây mẫu có người gán nhãn; ghi mức trợ giúp và điều kiện nguồn; kiểm tra nội dung mới/lần sau; hiệu chuẩn sai số; chốt ngưỡng trước khi chạy gate. Confidence tự khai của LLM không thay hiệu chuẩn.

Có thể nghiên cứu chất lượng ở chế độ không áp dụng vào learner state sau khi được phép. Không tự thay trọng số, ngưỡng semantic hoặc tham số FSRS trong một việc chỉnh UX.

## 10. IELTS/HSK trên DeepLingo

### Hình thức sản phẩm

**Đề xuất cho phép làm bài trực tiếp trên DeepLingo**, rồi chữa bài cùng companion. Bản đầu là một phần nhỏ của kỳ thi, không tuyên bố đã có hệ thống thi thử đầy đủ.

| Chế độ | Khi đang làm | Khi kết thúc |
|---|---|---|
| Luyện có hỗ trợ | Có nghe lại, gợi ý, giải thích theo khả năng đã công bố; ghi trợ giúp | Phản hồi và gợi ý học tiếp |
| Làm độc lập/thi thử | Theo cấu hình đã chốt; không trợ giúp nội dung; lưu câu trả lời và thời gian | Nộp, chấm, mở nguồn/giải thích rồi chuyển sang học |

Một phần 10 câu chỉ báo kết quả phần đó. Cần dữ liệu đầy đủ và cơ sở phù hợp mới cân nhắc ước lượng điểm thi.

### Trình tự triển khai

1. Chọn rõ IELTS Academic hay General Training cho pilot và phạm vi Listening; không mặc định hỗ trợ mọi biến thể.
2. Một bộ nội dung đã kiểm duyệt: audio, câu hỏi, hướng dẫn, đáp án, biến thể được phép và đoạn căn cứ.
3. Làm ngay trong app/web, tự lưu, tiếp tục, nộp có khóa định danh và hòa giải lỗi mạng.
4. Chấm Listening/Reading bằng quy tắc/đáp án đã chốt; AI dùng để giải thích, không tự đổi key.
5. Companion xem lại câu sai, hỏi thêm trước khi kết luận nguyên nhân, đề xuất Dictation hoặc trao đổi.
6. Thử câu mới ở phiên sau; không sửa điểm gốc bằng kết quả chữa bài.
7. Mở rộng dạng câu/đề đầy đủ sau khi một phần hoạt động tốt.
8. Writing/Speaking triển khai phản hồi theo tiêu chí trước; dự báo điểm chỉ sau hiệu chuẩn.

IELTS cung cấp tài liệu mẫu theo loại bài thi; dùng làm nguồn đối chiếu định dạng, không mặc nhiên coi tài liệu công khai là được tái phân phối. [Tài liệu mẫu IELTS chính thức](https://ielts.org/take-a-test/preparation-resources/sample-test-questions)

Quy tắc quy đổi Listening/Reading có thể khác đôi chút theo phiên bản đề; Writing/Speaking có tiêu chí riêng. Vì vậy, điểm AI hoặc điểm quy đổi luyện tập phải được nhận diện rõ, không gọi là kết quả IELTS chính thức. [Cách chấm IELTS chính thức](https://ielts.org/take-a-test/your-results/ielts-scoring-in-detail)

### HSK và tiếng Trung

Kiểm chứng vòng học tiếng Trung từ giai đoạn video, trước khi mở rộng toàn bộ IELTS. Pilot HSK chọn một cấp và phiên bản đề cương cụ thể; đối chiếu nội dung, dạng câu và điều kiện thi tại thời điểm triển khai. [Nguồn đề cương HSK chính thức](https://www.chinesetest.cn/syllabus)

Không sử dụng chung bảng quy đổi hoặc giả định kỹ năng giữa IELTS và HSK. Danh sách từ theo cấp không thay cấu trúc bài thi. Không đặt điều kiện phải hoàn thành Writing/Speaking IELTS mới được làm HSK.

### Nội dung và import

Ưu tiên bộ đề tự biên soạn có kiểm duyệt hoặc nguồn có quyền sử dụng phù hợp. Mỗi bộ có nguồn, phiên bản, loại bài, đáp án và trạng thái kiểm duyệt.

Import PDF cá nhân để sau: cần xác nhận câu hỏi, audio và key sau trích xuất. Thiếu key thì không chấm như đề chuẩn; AI không bịa đáp án chính thức. Nội dung cá nhân không tự đưa vào kho chung.

Đề AI tạo là bài luyện DeepLingo, chưa được coi tương đương độ khó/độ tin cậy của kỳ thi chỉ vì giống định dạng.

## 11. Kiến trúc và cách triển khai

Giữ modular monolith, các module và [authority hiện hành](../architecture/DATA_AUTHORITY.md). Không tái cấu trúc cả repository để phục vụ bản kế hoạch.

| Chủ sở hữu | Phần mở rộng dự kiến |
|---|---|
| content | Nguồn, vùng nội dung, provenance, readiness, bộ đề và tài sản đã kiểm duyệt |
| learning | Workspace/session, điều kiện luyện/kiểm tra, thực thi hoạt động, điều phối companion |
| assessment | Chấm chính thức, phiên bản rubric/key, quy tắc Evidence và phối hợp application |
| learner | Hồ sơ, mục tiêu, memory có consent; năng lực theo authority đã chốt |
| review | Lịch ôn và FSRS; không tự nhận tín hiệu tự luyện làm review |
| identity | Xác thực và kiểm tra sở hữu chuỗi tài nguyên |
| Web/Flutter | Giao diện theo feature, raw input, playback/recording; không có thẩm quyền chấm |
| bootstrap/platform | Wiring, provider/config và hạ tầng; không chọn sư phạm thay module |

Không ép mọi nguồn vào bảng video, cũng không xây abstraction cho mọi loại tài liệu ngay. Khi triển khai nguồn thứ hai, thiết kế phần tham chiếu chung cần thiết và giữ thuộc tính đặc thù của nguồn.

Mỗi thay đổi đi theo một phần tính năng xuyên backend–client–validation:
- Chốt use case, contract và failure paths.
- Tái sử dụng implementation hiện có, bổ sung đúng owner.
- Nếu cần schema, migration forward-only và kiểm chứng môi trường được phép.
- Kiểm tra đầy đủ đường quyền sở hữu, retry, unknown outcome và idempotency.
- Chạy gate tương ứng; ghi bằng chứng theo môi trường.
- Mở cho phạm vi người dùng giới hạn; giữ đường rollback không phá dữ liệu.

Theo [kiến trúc](../architecture/ARCHITECTURE.md), [backend boundaries](../architecture/BACKEND_BOUNDARIES.md) và [scaling strategy](../architecture/SCALING_STRATEGY.md); không đưa Neo4j, event bus hoặc microservice vào chỉ vì agent có thêm công cụ.

## 12. Lộ trình tổng thể

Các mốc **M** quản lý sản phẩm tổng thể; mốc **P** thuộc kế hoạch video. Tất cả mốc triển khai bên dưới chưa được bắt đầu bởi nhiệm vụ lập tài liệu này. Một số thành phần nền đã có cần tái sử dụng, không làm lại.

| Mốc | Kết quả và lý do ưu tiên | Phụ thuộc / điều kiện hoàn thành |
|---|---|---|
| M0 — Chốt định hướng và baseline | Quyết định mục 15, rà inventory, wireflow, tiêu chí đo; cập nhật những ADR/docs thật sự bị tác động | Bao gồm video P0; phân biệt điều đã xác nhận và đề xuất; có backlog vừa đủ cho M1 |
| M1 — Vòng học video đầu tiên | Một vùng video → trợ giúp → Dictation/Shadowing/MCQ → trò chuyện → tóm tắt; trực tiếp phục vụ nhu cầu gốc | Video P1–P2; web kiểm chứng trước theo đề xuất; bộ mẫu tiếng Trung xuất hiện ở đây |
| M2 — Video dùng ổn định | Vùng bất kỳ/video dài, tiếp tục, chi phí đo được, pilot và Flutter | Video P3–P5; đạt gate chức năng/chất lượng, không chỉ test xanh |
| M3 — Luyện thi một phần | Một phần IELTS Listening làm và chữa ngay trong DeepLingo; sau gate tiếng Trung, một pilot HSK hẹp | Dùng nền M1–M2; có nội dung, key, rule và quyền sử dụng; không mở hai dự án lớn cùng lúc nếu thiếu nguồn lực |
| M4 — Đọc và mở rộng đề | Nguồn bài viết giới hạn, Reading và dạng câu cần thiết; tiếp tục cùng companion | Vòng học có bằng chứng hữu ích; lựa chọn thứ tự bài viết/Reading theo pilot, không mở mọi loại import |
| M5 — Mở rộng có kiểm chứng | Thi thử đầy đủ trong phạm vi đã hỗ trợ; Writing/Speaking feedback; cân nhắc điểm ước lượng và Evidence mới | Hiệu chuẩn riêng từng năng lực, nội dung và model; approval chính sách; đủ chất lượng vận hành |

M3 HSK không phụ thuộc việc hoàn tất toàn bộ IELTS. Nếu nguồn lực ít, chọn một phần thi để thực hiện trước rồi chuyển sang phần còn lại, vẫn giữ kiểm chứng tiếng Trung ở M1.

Không ấn định ngày hoàn thành khi chưa biết capacity và baseline. Sau M0 mới ước lượng M1/M2 theo việc thực tế; các mốc xa giữ theo điều kiện, không tạo lịch giả chính xác.

## 13. Chất lượng, hiệu quả và chi phí

### Điều kiện tối thiểu trước pilot

Nguồn và đáp án truy xuất được; không vượt quyền hoặc ghi learner state ngoài policy; phản hồi không đổ lỗi người học khi provider/nguồn lỗi; resume/retry không làm mất hoặc nhân bản bài; giới hạn hỗ trợ được công bố rõ.

Prompt/provider changes cần schema/leakage/injection gates. Production backend cần full regression và boundaries; Web cần typecheck/tests/build và browser gates liên quan; Flutter cần tests/analysis. Integration/process/live gates theo quy tắc repo, không dùng kết quả lịch sử như bằng chứng mới.

### Câu hỏi pilot cần trả lời

| Câu hỏi | Cách quan sát |
|---|---|
| Người học tự đi được qua một phiên không? | Tỷ lệ hoàn thành nhiệm vụ, điểm phải nhờ trợ giúp thao tác, nguyên nhân bỏ |
| Companion có giúp đúng chỗ không? | Người duyệt đánh giá grounding, mức gợi ý, sửa sai không cần thiết và chuyển chủ đề |
| Người học hiểu/diễn đạt tốt hơn trong nhiệm vụ tương tự không? | So sánh nhiệm vụ mới, điều kiện hỗ trợ tương đương, có lần sau; không dùng câu đã lộ đáp án |
| Người học có muốn quay lại không? | Quay lại chủ động và phỏng vấn lý do; không chỉ streak hoặc số click |
| Hệ thống có đáng tin và đủ nhanh không? | Error/unavailable, mất bài, p50/p95 của ngữ cảnh, phản hồi và chuẩn bị |
| Chi phí có chịu được không? | Chi phí trên video mới, vùng mới, phiên và người học quay lại; tách EN/ZH, audio/text, cache hit/miss |

Chốt bộ mẫu, cách gán nhãn, cửa sổ đo và ngưỡng pilot trước khi nhìn kết quả. Pilot nhỏ tìm lỗi/tín hiệu; muốn tuyên bố hiệu quả học cần thiết kế đánh giá mạnh hơn, không suy từ tỷ lệ hoàn thành.

### Kinh tế triển khai

Không coi “chi phí biên gần 0” là tính chất sẵn có. Chi phí một phiên gồm phần chuẩn bị nội dung phân bổ, model/tool calls, speech và hạ tầng.

Tái sử dụng nội dung hợp lệ, giới hạn context và số tool calls, dùng quy tắc tất định khi đủ, xử lý theo vùng. Không giảm chất lượng nguồn hoặc bỏ validation để tiết kiệm.

Realtime/premium, quota và mô hình kinh doanh chưa chốt; dựa trên số đo và giá trị người dùng trước khi thiết kế gói. Mỗi thử nghiệm live có ngân sách, phạm vi và người chịu trách nhiệm.

### Trách nhiệm tối thiểu

Chủ dự án chốt scope và tradeoff; engineering chịu contract/vận hành; người có năng lực ngôn ngữ duyệt nội dung và rubric; QA/người học pilot kiểm chứng luồng. Một người có thể giữ nhiều vai trò, nhưng AI không tự thay người đánh giá độc lập ở gate chất lượng quan trọng.

## 14. Chuyển đổi hệ thống và tài liệu hiện có

| Thành phần | Xử lý đề xuất |
|---|---|
| Auth, ownership, strict schemas, atomic assessment, idempotency | Giữ và tiếp tục kiểm thử |
| Player, transcript, Dictation tự luyện, Shadowing | Tái sử dụng, hợp nhất ngữ cảnh theo kế hoạch video |
| Companion, dictionary, memory, plan/follow-up | Rà trạng thái thực tế, mở rộng theo use case; không tạo hệ song song |
| Cloze và các bài review/known-check | Giữ ở luồng hiện hữu; giảm vai trò trong trải nghiệm mới theo quyết định được duyệt |
| Mastery/FSRS và lịch sử | Bảo toàn; không tính lại hoặc xóa hàng loạt |
| Curriculum nhiều cấp, proactivity, mở rộng realtime | Đề xuất hoãn đầu tư mới ngoài phần cần cho vòng học; không tự hủy ADR hoặc task đã được duyệt |
| Tài liệu trùng/stale | Sửa có đối chiếu, chuyển bằng chứng lịch sử về đúng chỗ, kiểm tra link trước khi loại bỏ |

### Phân công trách nhiệm cho các file Markdown

- [PRODUCT_VISION](PRODUCT_VISION.md): mục tiêu, người học, nguyên tắc và ranh giới sản phẩm sau khi cập nhật được duyệt.
- File này: lý do, phạm vi tổng thể, ưu tiên, phụ thuộc và điều kiện mở rộng; không lặp contract kỹ thuật.
- [VIDEO_LEARNING_PLAN](VIDEO_LEARNING_PLAN.md): đặc tả và trạng thái video P0–P5.
- [COMPANION_AGENT_PLAN](COMPANION_AGENT_PLAN.md): lộ trình năng lực agent; cần đối chiếu với hướng mới, không sao chép milestones sang nhiều file.
- [ADR index](../architecture/adr/README.md): quyết định kiến trúc/policy và lịch sử thay thế.
- Architecture/domain/data authority: hệ thống và quyền sở hữu đang áp dụng.
- AGENTS: invariants và đường dẫn tới nguồn chính; không chứa toàn bộ roadmap/lịch sử.
- Runbooks: cách vận hành và xử lý lỗi còn áp dụng.
- [Debt register](../architecture/DEBT_REGISTER.md): vấn đề đang mở và bằng chứng đóng.

Chưa xóa toàn bộ .md. Trước dọn tài liệu phải có inventory, nguồn chính, ánh xạ tài liệu cũ sang mới và khả năng truy xuất lịch sử đã kiểm tra. Git status hiện không chạy được trong phiên này, vì vậy không coi Git là bản sao đã xác minh.

Chỉ tạo kế hoạch con mới khi bắt đầu phạm vi đó và cần chi tiết thực thi. Một trạng thái có ngày, môi trường và bằng chứng; phân biệt accepted, implemented, deployed, enabled và qualified.

## 15. Quyết định cần chủ dự án chốt

| ID | Quyết định | Đề xuất hiện tại | Chặn bước nào |
|---|---|---|---|
| D1 | Điều chỉnh vision/ưu tiên curriculum | Người biết cơ bản, video + companion trước; chưa mở rộng curriculum toàn diện | M0 → M1 |
| D2 | Policy luồng tự luyện mới | Không tự tăng mastery/skills/FSRS; giữ chính sách luồng cũ | Code feedback, progress và migration liên quan |
| D3 | Client pilot | Web trước; Flutter theo contract ổn định trong M2 | Ước lượng nguồn lực và phạm vi M1 |
| D4 | Ngôn ngữ | Anh trước, Trung kiểm chứng ngay M1 và mở theo gate riêng | Nội dung, provider eval và pilot |
| D5 | Phạm vi thi đầu tiên | Một phần IELTS Listening; chọn track cụ thể; HSK hẹp khi nền Trung đạt gate | M3 |
| D6 | Dữ liệu tự luyện/memory | Lưu tối thiểu có mục đích, retention/xóa rõ; không thêm lưu audio | Schema và chính sách riêng tư |
| D7 | Giới hạn/budget/gate | Chốt sau baseline nguồn/provider và trước pilot | Video dài, live eval và phát hành |
| D8 | Trạng thái các kế hoạch cũ | Đánh dấu giữ/hoãn/thay thế theo từng phần; không xóa cả bộ | Chỉnh roadmap và Markdown |

D1/D4 dựa trên hướng người dùng đã nói; công việc còn lại là chuyển thành phạm vi và cập nhật tài liệu chính thức. Các đề xuất kỹ thuật khác chưa được xác nhận chỉ bởi yêu cầu lập kế hoạch.

## 16. Rủi ro và điều kiện dừng mở rộng

- **Phạm vi lại phình to:** chỉ mở mốc tiếp theo khi mốc trước có bằng chứng; ưu tiên sửa luồng đang dùng.
- **Companion nói hay nhưng giúp ít:** đánh giá trên ngữ cảnh và lỗi thật, không chỉ mức thân thiện.
- **Nguồn/đáp án sai:** không phát hành nội dung chưa đạt gate; cho báo lỗi và phiên bản hóa.
- **Điểm tạo cảm giác tiến bộ giả:** tách trợ giúp, nhiệm vụ lặp và bằng chứng độc lập.
- **Thi luyện thành sản phẩm riêng quá lớn:** bắt đầu từng phần, luôn có đường chữa và học tiếp.
- **Chi phí speech/realtime tăng:** theo dõi chi phí theo phiên, giới hạn có chủ đích; không ép realtime làm điều kiện của companion.
- **Tiếng Trung chỉ nằm trên roadmap:** bộ mẫu và gate thực tế từ M1.
- **Tài liệu phủ nhận code đang chạy:** trạng thái có nguồn và ngày; không tự nâng draft thành policy.

Nếu pilot chưa cho thấy người học tự sử dụng được hoặc phản hồi còn nhiều lỗi, tập trung sửa M1/M2 thay vì mở kho đề, thêm ngôn ngữ hoặc tăng mức tự chủ.

## 17. Nguồn và phạm vi kiểm chứng của bản kế hoạch

- Căn cứ định hướng: trao đổi với chủ dự án ngày 2026-10-18–19.
- Căn cứ repository: các tài liệu được liên kết; hiện trạng video đối chiếu ngày 2026-10-18 và đọc lại kế hoạch ngày 2026-10-19. Không phải audit toàn bộ code hoặc xác nhận production.
- Các trang IELTS/HSK chính thức được kiểm tra truy cập ngày 2026-10-19; ngày truy cập không phải ngày xuất bản. Không dùng bài X cũ hoặc phát biểu chưa xác minh để chứng minh hiệu quả.
- Chỉ tạo tài liệu này; không chạy test ứng dụng, thay policy/schema/provider hoặc triển khai.
- Git status báo “cannot change to D:/DeepLingo”; không xác nhận working tree sạch hoặc diff toàn repo.
- **Bước tiếp theo đề xuất:** M0, bắt đầu từ wireflow video và D2 — phân biệt phản hồi tự luyện với đánh giá năng lực. Chưa thực hiện bước này trong nhiệm vụ lập kế hoạch.