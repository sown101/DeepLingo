"""Import an open dictionary into v3.dictionary_entries (ADR-017).

Dry run by default: parses the file and prints counts and a sample, writing nothing.
Writing requires --apply and --confirm-project matching the configured Supabase
project reference, so a wrong environment cannot be written by accident.

    venv/Scripts/python.exe -m scripts.content.import_dictionary --source cc-cedict \
        --file scripts/content/data/cedict_ts.u8
    venv/Scripts/python.exe -m scripts.content.import_dictionary --source cc-cedict \
        --file scripts/content/data/cedict_ts.u8 --apply --confirm-project <project-ref>
"""
import argparse
import json
import sys
from urllib.parse import urlparse

from app.modules.content.infrastructure.dictionaries import cc_cedict

SOURCES = {"cc-cedict"}


def load_rows(source: str, path: str) -> list[dict]:
    if source != "cc-cedict":
        raise SystemExit(f"Unsupported source: {source}")
    with open(path, encoding="utf-8") as handle:
        lines = handle.readlines()
    return cc_cedict.build_rows(lines, source_date=cc_cedict.header_value(lines, "date"))


def project_ref(url: str) -> str:
    host = urlparse(url).hostname or ""
    return host.split(".")[0] if host.endswith(".supabase.co") else host


def summarize(rows: list[dict]) -> dict:
    senses = sum(len(row["definitions"]) for row in rows)
    size = sum(len(json.dumps(row, ensure_ascii=False).encode("utf-8")) for row in rows)
    return {"rows": len(rows), "senses": senses, "approx_payload_mb": round(size / 1e6, 1)}


def main(argv: list[str] | None = None, *, repository=None, settings=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", required=True, choices=sorted(SOURCES))
    parser.add_argument("--file", required=True)
    parser.add_argument("--apply", action="store_true", help="write to the configured database")
    parser.add_argument("--confirm-project", default="", help="Supabase project ref that must match configuration")
    parser.add_argument("--batch-size", type=int, default=500)
    args = parser.parse_args(argv)

    rows = load_rows(args.source, args.file)
    summary = summarize(rows)
    print(json.dumps({"source": args.source, **summary}, ensure_ascii=False))
    sample = next((row for row in rows if row["headword"] == "你好"), rows[0] if rows else None)
    if sample:
        print("sample:", json.dumps({k: sample[k] for k in ("headword", "pronunciation")}, ensure_ascii=False),
              json.dumps(sample["definitions"][:2], ensure_ascii=False))
    if not args.apply:
        print("dry run: nothing written (use --apply --confirm-project <ref> to write)")
        return 0

    if settings is None:
        from app.platform.config import settings as configured
        settings = configured
    configured_ref = project_ref(settings.SUPABASE_URL)
    if not args.confirm_project or args.confirm_project != configured_ref:
        print(f"refused: --confirm-project must equal the configured project ref ({configured_ref or 'unset'})")
        return 2
    if settings.ENVIRONMENT == "production":
        print("refused: dictionary imports are not run against ENVIRONMENT=production by this script")
        return 2
    if repository is None:
        from app.modules.content.infrastructure.repositories.dictionary_entries import DictionaryEntryRepository
        from app.platform.supabase import supabase_service
        repository = DictionaryEntryRepository(supabase_service)
    written = 0
    for start in range(0, len(rows), args.batch_size):
        written += repository.upsert_many(rows[start:start + args.batch_size])
        print(f"\rwritten {written}/{len(rows)}", end="", flush=True)
    print(f"\ndone: {written} rows upserted into v3.dictionary_entries ({configured_ref})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
