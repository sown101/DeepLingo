# DeepLingo

DeepLingo là ứng dụng web giúp người Việt học ngoại ngữ (tiếng Anh và tiếng Trung) từ nội dung thật: video YouTube có phụ đề. Người học xem video, tra và lưu từ, ôn lại bằng lịch ôn cách quãng, và luyện nói với **Tata**, một trợ lý học tập dùng AI. Tata trò chuyện bằng giọng nói hoặc bằng chữ, gợi ý khi người học bí, sửa lỗi và có thể sửa kế hoạch học trong ngày.

Toàn bộ logic dạy học nằm ở backend. Web client chỉ hiển thị và gửi thao tác của người học.

## Tính năng chính

| Nhóm | Chức năng |
|---|---|
| Học từ video | Thêm video YouTube vào thư viện; xem video kèm phụ đề và chọn đoạn để học; tra nghĩa từ và cụm từ ngay trên phụ đề; đánh giá độ phủ từ vựng theo trình độ; luyện chép chính tả, nói đuổi (shadowing) và trả lời câu hỏi theo từng đoạn |
| Chuẩn bị nội dung | Worker nền tách từ và cụm từ, gắn nghĩa theo từ điển và dịch sang ngôn ngữ giải thích; khi người học dùng một ngôn ngữ giải thích mới, cả video được chuẩn bị lại theo lô |
| Sổ tay và ôn tập | Lưu từ vào sổ tay theo chủ đề; nhập danh sách từ hàng loạt; ôn bằng thẻ theo thuật toán FSRS; câu điền; bậc thành thạo của từ cập nhật theo bằng chứng dùng từ |
| Trợ lý Tata | Một màn hội thoại dùng chung cho nói và gõ (Gemini Live; khi Live không dùng được thì chuyển sang chat chữ); gợi ý câu trả lời, giải thích ngữ pháp, sửa câu; ghi nhớ về người học; sửa kế hoạch học hôm nay và cho phép hoàn tác đúng lần sửa |
| Ngữ pháp | Giải thích ngữ pháp ngay trên phụ đề; bài ôn ngữ pháp trắc nghiệm soạn sẵn theo khung CEFR-J (tiếng Anh) và HSK (tiếng Trung) |
| Phát âm | Chấm phát âm khi nói đuổi và trong hội thoại (Azure Speech); lưu điểm phát âm để xem tiến bộ |
| Tiến bộ | Trang tiến bộ: chuỗi ngày học, thời gian nói, số thẻ và thẻ đến hạn, điểm phát âm theo ngày |
| Tài khoản và quyền riêng tư | Đăng nhập Supabase; hồ sơ ngôn ngữ và trình độ tự khai; đồng ý giọng nói và đồng ý lưu bản ghi lời nói riêng, thu hồi được; xuất toàn bộ dữ liệu cá nhân; xóa tài khoản |

## Kiến trúc

```
Trình duyệt (React)  ──HTTPS/WebSocket──>  API FastAPI  ──>  PostgreSQL (Supabase, schema v3)
                                              │  └──> Redis (hàng đợi, giới hạn, trần chi phí AI)
                                              ├──> Celery worker + Beat (chuẩn bị nội dung, phân tích phiên nói)
                                              └──> Dịch vụ AI: Gemini (văn bản, Live), Azure Speech (phát âm, đọc to)
```

- **Backend** là một *modular monolith*. Mỗi mô-đun có các tầng `domain/`, `application/`, `infrastructure/`, `api/` và một tệp `contracts.py` là điểm duy nhất mô-đun khác được import. Ranh giới giữa các mô-đun được `import-linter` kiểm tra (23 hợp đồng) ngay trong bộ test.
- **Ghi dữ liệu** chỉ đi qua backend bằng service role. Mọi bảng đều bật RLS, và vai trò ẩn danh không có quyền gì. Các thao tác nhiều bước nằm trong hàm SQL (RPC) để chạy trong một giao dịch.
- **Hai kênh hội thoại** `TextChannel` (chat chữ: vé ký theo lượt, lưu trạng thái giữa các lượt) và `VoiceChannel` (Gemini Live: một kết nối có thể nối lại) dùng chung `ChannelBase`, `AgentCore` và `ConversationSetup`.

## Cấu trúc thư mục

| Đường dẫn | Nội dung |
|---|---|
| `backend/app/` | Mã backend: `main.py`, `bootstrap/` (API, worker, wiring), `platform/`, `kernel/`, `modules/{identity,content,learner,learning,review,practice,progress,activity}/` |
| `backend/supabase/migrations/` | 167 migration PostgreSQL, chạy theo thứ tự tên tệp |
| `backend/tests/` | Test Python theo mô-đun, test kiến trúc (`tests/architecture`), ca SQL (`tests/postgres`) |
| `backend/content/` | Ngân hàng bài ngữ pháp soạn sẵn |
| `backend/scripts/` | Script công cụ (nạp giáo trình, nhập từ điển, đánh giá agent) |
| `deeplingo_web/src/` | Mã web: `app/`, `design/`, `features/` (video, words, review, companion, progress, account…), `i18n/`, `lib/` |
| `deeplingo_web/e2e/` | Test trình duyệt Playwright (giả lập dịch vụ, không gọi AI thật) |

## Công nghệ

- **Backend:** Python 3.13, FastAPI, Pydantic, Celery 5.4 + Redis, Supabase (PostgreSQL 17), thư viện `fsrs` 6.3, PyJWT, `pypinyin`, Langfuse (tùy chọn, để truy vết).
- **AI:** Gemini qua API tương thích OpenAI (tách từ, làm giàu nghĩa, hội thoại), Gemini Live (nói thời gian thực), Azure Speech (chấm phát âm, đọc to). Chi tiêu AI bị chặn bởi một trần theo ngày (`AI_DAILY_BUDGET_USD`, mặc định 2 USD).
- **Web:** React 19, TypeScript, Vite 5, React Router 6, TanStack Query 5, GSAP và Lenis cho chuyển động; Vitest và Playwright để kiểm thử. Node 22 trở lên.

## Chạy trên máy

### Yêu cầu
- Python 3.13 và Node.js 22 trở lên.
- Một project Supabase (hoặc PostgreSQL 17 có schema `auth` tối thiểu) và một Redis.
- Khóa API cho Gemini và Azure Speech, nếu muốn chạy các tính năng AI thật. Không cần khóa nào để chạy test.

### Backend
```bash
cd backend
python -m venv venv
venv/Scripts/python -m pip install -r requirements.lock   # Linux/macOS: venv/bin/python
# tạo backend/.env với các biến ở mục "Biến môi trường"
venv/Scripts/python -m uvicorn app.main:app --port 8000
```
Content worker (chạy trên Linux):
```bash
celery -A app.bootstrap.worker worker --pool=prefork
celery -A app.bootstrap.worker:celery_app beat
```

### Cơ sở dữ liệu
Áp các tệp trong `backend/supabase/migrations/` theo thứ tự tên tệp. Với PostgreSQL thuần, chạy `backend/tests/postgres/fixtures/auth.sql` trước để có schema `auth` và các vai trò `anon`, `authenticated`, `service_role`. Các script nạp giáo trình và nhập từ điển nằm trong `backend/scripts/`.

### Web
```bash
cd deeplingo_web
npm ci
cp .env.example .env.local   # điền VITE_API_BASE_URL, VITE_SUPABASE_URL, VITE_SUPABASE_PUBLISHABLE_KEY
npm run dev
```
Cấu hình phía trình duyệt chỉ được chứa khóa công khai (publishable/anon) của Supabase, không bao giờ chứa service role hay khóa AI.

## Biến môi trường backend (chính)

| Nhóm | Biến |
|---|---|
| Chung | `ENVIRONMENT`, `PORT`, `BACKEND_CORS_ORIGINS`, `REDIS_URL` |
| Supabase | `SUPABASE_URL`, `SUPABASE_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_ISSUER`, `SUPABASE_JWT_JWKS_URL`, `SUPABASE_JWT_VERIFICATION_MODE` |
| AI văn bản | `AI_PROVIDER`, `AI_API_KEY` hoặc `GEMINI_API_KEY`, `AI_BASE_URL`, `AI_MODEL_NAME`, `COMPANION_MODEL`, `AI_DAILY_BUDGET_USD` |
| Nội dung | `CONTENT_TRANSCRIPT_SOURCE`, `YOUTUBE_DATA_API_KEY`, `AI_PREPARATION_SUPPORT_LANGUAGE`, `AI_PREPARATION_MAX_SEGMENTS` |
| Giọng nói | `AGENT_CHANNELS` (`text`, `voice`), `COMPANION_REALTIME_PROJECT`, `COMPANION_REALTIME_REGION`, `COMPANION_REALTIME_MODEL`, `AZURE_SPEECH_KEY`, `AZURE_SPEECH_REGION`, `SPEAKING_TICKET_SECRET` (ít nhất 32 ký tự; bắt buộc để ký vé hội thoại) |
| Truy vết (tùy chọn) | `LANGFUSE_ENABLED`, `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` |

Danh sách đầy đủ và giá trị mặc định nằm trong `backend/app/platform/config.py`. Không commit tệp `.env`.

## Kiểm thử

| Lệnh | Phạm vi | Kết quả gần nhất (`main`, 2026-11-26) |
|---|---|---|
| `cd backend && python -m pytest -q` | Toàn bộ backend, không cần mạng hay khóa AI | 2.370 đạt, 1 bỏ qua |
| `python -m pytest -q tests/architecture` và `lint-imports` | Ranh giới mô-đun | 101 đạt; 23/23 hợp đồng |
| `cd deeplingo_web && npm run typecheck && npm run lint` | Kiểu và lint web | đạt |
| `npm test` | Unit test web (Vitest) | 630/630 |
| `npm run test:e2e:deterministic` | Playwright, giả lập dịch vụ | 265/265 |
| `npm run build && npm run check:bundle` | Build và giới hạn bundle (145 KiB gzip) | 137,4 KiB |

Các ca SQL trong `backend/tests/postgres/` (24 tệp và 3 kịch bản nâng cấp) chạy trên một PostgreSQL 17.6 dùng một lần với dữ liệu giả. CI trên GitHub chạy pytest (không mạng), so khớp tiến độ giữa SQL và Python, các kiểm tra web và Playwright.

## Giới hạn hiện tại

- Mới hỗ trợ học tiếng Anh và tiếng Trung, giải thích bằng tiếng Việt (có thể chọn ngôn ngữ giải thích khác).
- Hội thoại giọng nói với Gemini Live chưa được thử đầy đủ bằng giọng người thật trên thiết bị thật.
- Chuẩn bị nội dung cho một video dài mất vài phút cho mỗi lô 20 câu.
- Đây là dự án học tập; chưa rà soát pháp lý về bản quyền nội dung và quyền riêng tư cho việc phát hành công khai.

## Triển khai

Dự án đang chạy ở môi trường **development** (dùng để phát triển và kiểm thử, không phải production).

| Thành phần | Địa chỉ | Hạ tầng |
|---|---|---|
| Ứng dụng web | https://project-c9cce631-2bba-4b32-a76.web.app | Firebase Hosting |
| API backend | https://34-143-205-183.sslip.io/api/v1/v3 (kiểm tra sống: https://34-143-205-183.sslip.io/health) | VM Google Cloud `asia-southeast1`, Docker Compose (API FastAPI, Celery worker và Beat, Redis), Caddy làm HTTPS và reverse proxy |
| Cơ sở dữ liệu và đăng nhập | Supabase (PostgreSQL 17, Auth) | Supabase Cloud |

**Lưu ý khi mở thử:** để giữ chi phí AI trong giới hạn, API chỉ nhận yêu cầu từ IP của người kiểm thử. Từ mạng khác, trang web vẫn tải được nhưng các chức năng cần dữ liệu (đăng nhập, thư viện, Tata…) sẽ báo lỗi. Muốn thử trực tiếp, liên hệ chủ dự án để được mở quyền truy cập.
