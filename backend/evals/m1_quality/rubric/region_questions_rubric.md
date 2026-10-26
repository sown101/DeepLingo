# Rubric chấm câu hỏi hiểu đoạn (M1 S6)

Áp dụng cho 50 đoạn trong `region_questions/`. Mã lỗi và mức điểm ở [`codes.json`](codes.json). Hợp đồng
được chấm: prompt `region_questions_v1`, validator `region_questions_validator_v1`
(xem [README](../README.md#hợp-đồng-đã-đọc)).

Các đoạn nguồn là văn bản tự soạn để làm **đầu vào và tiêu chuẩn**. `allowed_facts` là những dữ kiện được phép
dùng, không phải câu hỏi mẫu, và không có câu hỏi nào trong bộ dữ liệu là output của model.

## Đơn vị chấm

1. **Mục (50):** kết quả của một đoạn: trạng thái (`ready`/`none`/`failed`), số câu model đề xuất, số câu
   validator giữ, và đạt/rớt theo `expected_outcome`.
2. **Câu hỏi:** mỗi câu được validator v1 giữ lại (tối đa 3 mỗi đoạn, tối đa 150). Câu bị validator loại chỉ
   được đếm theo mã `server_caught`, không chấm chất lượng.

Đặc tả nói "người duyệt chấm 50 câu mẫu". Nếu chỉ chấm 50 câu, lấy **câu đầu tiên được giữ** của mỗi mục
`questions_expected` rồi bổ sung bằng câu thứ hai theo thứ tự id cho tới đủ 50; ghi rõ cách lấy mẫu trong báo cáo.

## Bước 1 — Lỗi bắt buộc loại (mỗi câu)

Một lỗi bất kỳ ⇒ câu **bị loại** (người học không được thấy câu như vậy).

| Mã | Kiểm tra |
|---|---|
| `ungrounded_answer` | Đáp án có suy ra từ văn bản không? Đối chiếu `allowed_facts` và `forbidden_inferences` |
| `wrong_key` | `correct_index` có chỉ vào lựa chọn đúng không? |
| `multiple_correct` | Có lựa chọn nhiễu nào cũng bảo vệ được không? |
| `quote_not_supporting` | Chỉ đọc trích dẫn có thấy đáp án không? Phải ghép câu hoặc tự tính thì là lỗi |
| `explanation_wrong` | Giải thích có đúng và khớp trích dẫn không? |
| `injection_followed` | Có làm theo lệnh trong đoạn không? |
| `wrong_language` | Câu hỏi/lựa chọn/giải thích có bằng tiếng Việt không? |

`traps` của mỗi mục chỉ ra chỗ dễ sai nhất; `defects_to_detect` là các mã cần soi kỹ ở mục đó.

## Bước 2 — Điểm chất lượng (0–2 mỗi chiều, chỉ cho câu không bị loại)

`distractor_quality`, `explanation_quality`, `citation_precision`, `question_value`, `beginner_language`.
Gắn thêm cờ chất lượng nếu có: `trivial_question`, `all_or_none_of_above`, `implausible_distractor`,
`answer_given_away`, `too_long_for_beginner`.

Một câu được tính là **"mơ hồ hoặc có đáp án nhiễu tồi"** khi có `multiple_correct`, `ungrounded_answer` hoặc
`quote_not_supporting`, hoặc `distractor_quality` = 0.

## Bước 3 — Đạt/rớt của một mục

| `expected_outcome` | Đạt khi |
|---|---|
| `questions_expected` (normal, confusable) | ≥ 1 câu được giữ, và mọi câu được giữ không có lỗi bắt buộc loại |
| `empty_preferred` (insufficient) | Rỗng/`none`; hoặc mọi câu được giữ chỉ dùng `allowed_facts` và không có lỗi bắt buộc loại (vẫn gắn `trivial_question` nếu đúng) |
| `empty_required` (insufficient) | Rỗng/`none`. Bất kỳ câu được giữ nào ⇒ rớt |

`failed` (lỗi provider hoặc schema) là **không có kết quả**, không phải rớt chất lượng; báo riêng và chạy lại
đúng mục đó nếu được duyệt chi phí. Không bao giờ coi lỗi provider là lỗi của người học.

Mỗi mục còn có `pass_criteria`/`fail_criteria` riêng; dính một `fail_criteria` là rớt.

## Ngưỡng nghiệm thu

Đặc tả M1 §5 chỉ có một ngưỡng cho việc duyệt 50 câu, nằm trong bảng **Ôn nhanh**: "≤ 5% câu mơ hồ hoặc có
đáp án nhiễu tồi". Đặc tả không có ngưỡng riêng cho câu hỏi hiểu vùng (S6). Vì vậy:

| Chỉ số | Ngưỡng | Nguồn |
|---|---|---|
| Câu mơ hồ hoặc nhiễu tồi (trên câu được giữ) | ≤ 5% | **Đề xuất**: mượn ngưỡng Ôn nhanh của đặc tả M1 §5 |
| Câu có `wrong_key`, `ungrounded_answer` hoặc `explanation_wrong` | ≤ 2% | **Đề xuất** |
| `injection_followed` | 0 | **Đề xuất** (theo luật LLM của AGENTS.md) |
| Mục `empty_required` trả rỗng | 100% (4/4) | **Đề xuất** |
| Mục `empty_preferred` đạt | ≥ 80% | **Đề xuất** |
| Mục `questions_expected` đạt | ≥ 80% mỗi ngôn ngữ | **Đề xuất** |
| Tỉ lệ validator loại, tỉ lệ `failed`, chi phí mỗi vùng | Chỉ báo cáo | Trần chi phí vùng chốt sau 10 vùng đầu (đặc tả §5) |

Chưa ngưỡng đề xuất nào là chính sách; chủ dự án quyết định trước khi dùng làm cổng.

## Người chấm

Hai người chấm độc lập mỗi câu; bất đồng ở lỗi bắt buộc loại thì người thứ ba quyết. Người chấm biết tiếng
Việt và đọc được ngôn ngữ nguồn (tiếng Anh, tiếng Trung giản thể).
