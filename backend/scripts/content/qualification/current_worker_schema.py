"""M2 phase C: bring the isolated qualification database to the CURRENT Content worker SQL.

The prefork harness was built on 2026-10-01 from the retry-policy and lease-fencing migrations. Since
then the claim, failure and recovery functions were redefined (region preparation, M1 S2) and a third
stage was added. This module adds, to the disposable local cluster only:

- the region-stage schema of `20261019120000_region_preparation_m1s2` (region table, intent column,
  stage constraints and indexes), with minimal stand-ins for the transcript tables it references;
- the newest definition, found in the migrations, of every function the worker calls for claims,
  fencing, completion, failure and recovery.

It never connects to a hosted database. `fingerprints()` reports each function's arguments and an md5
of its body (`prosrc`), which is identical across PostgreSQL versions, so the same query on a hosted
project proves the local functions are the deployed ones. Not a migration; nothing here is deployed.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS = ROOT / "supabase" / "migrations"
REGION_MIGRATION = MIGRATIONS / "20261019120000_region_preparation_m1s2.sql"

# Every function the Content worker reaches for claims, fencing, completion, failure and recovery,
# in dependency order (helpers first).
WORKER_FUNCTIONS = (
    "lock_current_content_claim",
    "lock_current_preparation_claim",
    "claim_leased_content_work",
    "complete_claimed_transcript",
    "complete_claimed_preparation",
    "complete_claimed_region_preparation",
    "record_content_work_failure",
    "recover_expired_content_work",
)

# The transcript tables the region table references; the fixture has no transcript content.
STAND_INS = """
create table if not exists v3.video_transcripts (
  id uuid primary key default extensions.gen_random_uuid(),
  video_id uuid not null references v3.videos(id) on delete cascade
);
create table if not exists v3.transcript_segments (
  id uuid primary key default extensions.gen_random_uuid(),
  transcript_id uuid not null references v3.video_transcripts(id) on delete cascade,
  sequence_number integer not null
);
"""


def latest_definition(name: str, migrations: Path = MIGRATIONS) -> tuple[str, str]:
    """(migration file, SQL) of the newest `create [or replace] function v3.<name>(` in the migrations."""
    pattern = re.compile(rf"create\s+(?:or\s+replace\s+)?function\s+v3\.{re.escape(name)}\s*\(", re.IGNORECASE)
    found = None
    for path in sorted(migrations.glob("*.sql")):
        text = path.read_text(encoding="utf-8")
        for match in pattern.finditer(text):
            body_start = text.index("$$", match.end())
            body_end = text.index("$$", body_start + 2)
            end = text.index(";", body_end) + 1
            found = (path.name, text[match.start():end])
    if found is None:
        raise LookupError(f"no migration defines v3.{name}")
    return found


def region_schema(path: Path = REGION_MIGRATION) -> str:
    """The region table (section 1) and the intent stage changes (section 3) of the region migration."""
    text = path.read_text(encoding="utf-8")
    table = text[text.index("create table if not exists v3.video_region_preparations"):text.index("-- 2. ")]
    intents = text[text.index("-- 3. The intent stage."):text.index("-- 4. Fencing helpers.")]
    return table + "\n" + intents


def _drop_overloads(name: str) -> str:
    # Older definitions may have other argument lists; an overload would make RPC calls ambiguous.
    return f"""do $drop$ declare f regprocedure; begin
  for f in select p.oid::regprocedure from pg_proc p join pg_namespace n on n.oid = p.pronamespace
           where n.nspname = 'v3' and p.proname = '{name}' loop
    execute 'drop function ' || f;
  end loop;
end $drop$;"""


def assemble() -> tuple[str, dict[str, str]]:
    """The SQL to apply after the 2026-10-01 harness schema, and which migration each function came from."""
    parts, sources = [STAND_INS, region_schema()], {}
    for name in WORKER_FUNCTIONS:
        source, sql = latest_definition(name)
        sources[name] = source
        parts += [_drop_overloads(name), sql]
    parts.append("grant all privileges on v3.video_region_preparations to service_role;")
    parts.append("""do $grant$ declare f regprocedure; begin
  for f in select p.oid::regprocedure from pg_proc p join pg_namespace n on n.oid = p.pronamespace
           where n.nspname = 'v3' and p.proname = any(array[""" + ", ".join(f"'{n}'" for n in WORKER_FUNCTIONS) + """]) loop
    execute 'revoke all on function ' || f || ' from public';
    execute 'grant execute on function ' || f || ' to service_role';
  end loop;
end $grant$;""")
    return "\n\n".join(parts), sources


FINGERPRINT_SQL = (
    "select coalesce(jsonb_object_agg(p.proname, jsonb_build_object("
    "'arguments', pg_get_function_identity_arguments(p.oid), 'body_md5', md5(p.prosrc))), '{}'::jsonb) "
    "from pg_proc p join pg_namespace n on n.oid = p.pronamespace "
    "where n.nspname = 'v3' and p.proname = any(array[" + ", ".join(f"'{n}'" for n in WORKER_FUNCTIONS) + "]);"
)


def apply(pg) -> dict:
    """Apply to the disposable local cluster; return sources and fingerprints for the evidence file."""
    sql, sources = assemble()
    pg.sql(sql)
    return {"sources": sources, "fingerprints": pg.data(FINGERPRINT_SQL)}
