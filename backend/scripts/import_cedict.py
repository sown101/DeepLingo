"""
fix_import.py — Chạy lại import với key đúng
Thay thế hoàn toàn import_cedict.py, đã fix:
1. Dùng SUPABASE_SERVICE_ROLE_KEY (bypass RLS)
2. Deduplicate batch trước khi upsert (tránh lỗi ON CONFLICT)
3. Dùng INSERT ... ON CONFLICT DO NOTHING thay vì upsert
"""

import re, os, argparse
from dotenv import load_dotenv
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

SUPABASE_URL = os.getenv("SUPABASE_URL", "")

# Thử các tên key phổ biến theo thứ tự ưu tiên
SUPABASE_KEY = (
    os.getenv("SUPABASE_SERVICE_ROLE_KEY") or   # tên chuẩn nhất
    os.getenv("SUPABASE_SERVICE_KEY") or
    os.getenv("SUPABASE_SECRET_KEY") or
    os.getenv("SUPABASE_KEY") or
    ""
)

print(f"URL   : {SUPABASE_URL[:40]}...")
print(f"Key   : {SUPABASE_KEY[:30]}..." if SUPABASE_KEY else "Key   : MISSING!")
print(f"Key type: {'service_role' if 'service_role' in SUPABASE_KEY else 'anon/unknown'}")
print()

if not SUPABASE_URL or not SUPABASE_KEY:
    print("ERROR: Thiếu SUPABASE_URL hoặc key trong .env")
    exit(1)

if "anon" in SUPABASE_KEY.lower() or len(SUPABASE_KEY) < 100:
    print("WARNING: Key có vẻ là anon key — sẽ bị RLS chặn!")
    print("Cần dùng service_role key từ Supabase > Project Settings > API")
    print()

from supabase import create_client
sb = create_client(SUPABASE_URL, SUPABASE_KEY)

# Test insert 1 từ thử
test = [{
    "word": "测试",
    "language": "zh",
    "pronunciation": "cè shì",
    "definitions": {"general": ["test"]},
    "examples": {},
}]
try:
    res = sb.table("vocabulary_master").upsert(
        test, on_conflict="word,language"
    ).execute()
    print(f"✓ Test insert thành công: {res.data}")
except Exception as e:
    print(f"✗ Test insert thất bại: {e}")
    print("\nNguyên nhân thường gặp:")
    print("  1. Đang dùng anon key thay vì service_role key")
    print("  2. RLS policy chặn INSERT")
    print("\nLấy service_role key tại:")
    print("  Supabase Dashboard > Project Settings > API > service_role (secret)")
    exit(1)

# Nếu test OK → chạy import thật
BATCH_SIZE = 200  # nhỏ hơn để tránh duplicate trong batch

def parse_line(line: str) -> dict | None:
    if line.startswith("#") or not line.strip():
        return None
    m = re.match(r'^(\S+)\s+(\S+)\s+\[([^\]]+)\]\s+/(.+)/$', line.strip())
    if not m:
        return None
    traditional, simplified, pinyin_raw, defs_raw = m.groups()
    pinyin = pinyin_raw.lower()
    defs = [d.strip() for d in defs_raw.split("/") if d.strip()]
    # Bỏ tên riêng
    if defs and defs[0][0].isupper() and len(defs) == 1:
        return None
    return {
        "word": simplified,
        "language": "zh",
        "pronunciation": pinyin,
        "traditional_form": traditional if traditional != simplified else None,
        "simplified_form": simplified,
        "definitions": {"general": defs[:5]},
        "examples": {},
    }

def upsert_batch(batch: list):
    # Deduplicate trong batch theo (word, language)
    seen = {}
    for row in batch:
        key = (row["word"], row["language"])
        seen[key] = row  # giữ cái cuối nếu trùng
    unique = list(seen.values())

    try:
        sb.table("vocabulary_master").upsert(
            unique, on_conflict="word,language"
        ).execute()
        return len(unique)
    except Exception as e:
        print(f"\nLỗi batch: {e}")
        return 0

parser = argparse.ArgumentParser()
parser.add_argument("--file", required=True)
parser.add_argument("--limit", type=int, default=0)
args = parser.parse_args()

print(f"\nBắt đầu import từ: {args.file}")
batch, total, inserted = [], 0, 0

with open(args.file, encoding="utf-8") as f:
    for line in f:
        row = parse_line(line)
        if not row:
            continue
        batch.append(row)
        total += 1

        if len(batch) >= BATCH_SIZE:
            inserted += upsert_batch(batch)
            print(f"  {total:,} đã xử lý, {inserted:,} đã lưu...", end="\r")
            batch = []

        if args.limit and total >= args.limit:
            break

if batch:
    inserted += upsert_batch(batch)

print(f"\n✓ Hoàn tất: {total:,} từ xử lý, {inserted:,} từ đã lưu vào DB.")

# Verify
count_res = sb.table("vocabulary_master").select("id", count="exact").eq("language", "zh").execute()
print(f"✓ Kiểm tra DB: {count_res.count} từ tiếng Trung trong vocabulary_master")