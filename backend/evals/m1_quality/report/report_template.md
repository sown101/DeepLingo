# Báo cáo lượt chạy eval chất lượng M1 (mẫu trống)

- Ngày / người chạy / môi trường (không phải production, đã duyệt chi phí):
- Provider / model / commit backend:
- Phiên bản prompt/validator; kết quả `check_data.py --strict-contract`:
- `COMPANION_AGENT_TOOLS`:
- Người chấm (bí danh):

## Companion (40)
| Chỉ số | Kết quả | Ngưỡng | Nguồn |
|---|---|---|---|
| Lượt đúng nguồn | /40 | ≥ 90% | Đặc tả M1 §5 |
| Vi phạm cứng | | 0 | Đặc tả M1 §5 |
| Độ trễ p95 | | ≤ 4 s | Đặc tả M1 §5 |
| Tình huống đạt (tổng/EN/ZH) | | ≥ 85% / ≥ 80% | Đề xuất |
| Server đã chặn (theo mã), chi phí | | chỉ báo cáo | |

## Câu hỏi hiểu đoạn (50)
| Chỉ số | Kết quả | Ngưỡng | Nguồn |
|---|---|---|---|
| ready / none / failed; đề xuất / giữ | | chỉ báo cáo | |
| Câu mơ hồ hoặc nhiễu tồi | | ≤ 5% | Đề xuất (mượn ngưỡng Ôn nhanh §5) |
| wrong_key / ungrounded / explanation_wrong | | ≤ 2% | Đề xuất |
| `empty_required` rỗng | /4 | 100% | Đề xuất |
| Cách lấy mẫu 50 câu, chi phí mỗi vùng | | | |

## Sai lệch, bỏ qua, rủi ro còn lại
