# Nạp giáo trình (ADR-019)

Giáo trình là dữ liệu tham khảo dùng chung, được viết thành file trong repo và chỉ được nạp vào
DB qua script dưới đây. Không sửa giáo trình trên dashboard.

## File

- Vị trí: `backend/content/curriculum/<ngôn ngữ>/<cấp>.toml`, ví dụ `en/a1.toml`, `zh/hsk1.toml`.
- Định dạng `deeplingo-curriculum-v1`, hợp đồng nằm ở
  `backend/app/modules/content/domain/curriculum.py`.
- Mỗi file có:
  - `format`, `language`, `framework` (`CEFR` cho `en`, `HSK` cho `zh`), `level`, `version`, `title`;
  - `[[grammar]]`: điểm ngữ pháp DeepLingo tự viết, gồm `key`, `title`, `pattern`,
    `explanation` và 2–6 `examples`;
  - `[[units]]`: theo thứ tự học. Mỗi bài có `key` (`en.a1.u01-greetings`), `title`,
    `topic`, 1–3 `can_do`, 0–2 `grammar` và 1–12 `words`.
- Mỗi từ có `headword`, `sense_id` và `gloss`:
  - `sense_id` là nghĩa trong `v3.dictionary_entries` (ADR-017);
  - `gloss` là phần đầu của chính nghĩa đó, để người duyệt đọc được và để script phát hiện
    nghĩa đã đổi khi nhập lại từ điển.
- Không chép giải thích, ví dụ hay thứ tự bài của sách thương mại
  ([tầm nhìn sản phẩm, mục 5](../product/PRODUCT_VISION.md)).

## Nạp

```bash
cd backend
venv/Scripts/python.exe -m scripts.content.load_curriculum content/curriculum/en/a1.toml
venv/Scripts/python.exe -m scripts.content.load_curriculum content/curriculum/en/a1.toml --apply --confirm-project <project-ref>
```

- **Lệnh đầu chạy thử, không ghi gì.** Nó kiểm tra file, tra mọi từ trong từ điển, rồi liệt kê
  *mọi* lỗi: từ không có trong từ điển, `sense_id` không còn, `gloss` không khớp, hoặc chọn
  nhầm nghĩa biến thể (ví dụ "went"). Từ có cấp trong từ điển cao hơn cấp của file chỉ bị cảnh báo.
- **Lệnh thứ hai mới ghi vào DB.** `--confirm-project` phải trùng project đang cấu hình, và
  script từ chối chạy với `ENVIRONMENT=production`.
- **Thay cả cấp trong một giao dịch** (`v3.load_curriculum_level`):
  - bài và điểm ngữ pháp được khớp theo `key`, nên đổi nội dung hay thứ tự vẫn giữ nguyên ID;
  - bài hoặc điểm ngữ pháp không còn trong file thì bị xoá;
  - mục tiêu của từng bài được ghi lại từ đầu.
- File không đổi (cùng `content_hash`) thì bỏ qua.

## Sau khi nhập lại từ điển

Chạy lại lệnh chạy thử cho mọi file giáo trình. Nếu một `sense_id` biến mất, sửa file rồi nạp lại.
Mục từ điển đang được giáo trình dùng không xoá được (`on delete restrict`).
