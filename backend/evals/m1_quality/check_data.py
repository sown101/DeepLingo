#!/usr/bin/env python3
"""Offline checks for the M1 quality eval data (Python standard library only).

    python backend/evals/m1_quality/check_data.py [--strict-contract] [--print-contract]

Checks counts, unique IDs, coverage, the separation of model inputs from expected results and rubric
codes, and that every reference inside the data resolves (lines, items, dictionary senses, quotes).
Then compares the prompt/output contract recorded in manifest.json with the backend source of this
checkout: drift is a warning unless --strict-contract. It calls no model, API or database and writes
nothing. Exit code 1 when any error is found.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[2]

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
COMPANION_ID_RE = re.compile(r"^cmp-(en|zh)-\d{2}$")
REGION_ID_RE = re.compile(r"^rq-(en|zh)-\d{2}$")
REF_RE = re.compile(r"^s[1-9][0-9]?$")
WHERE = r"(s[1-9][0-9]?|another part of the video)"
# Formats of app/modules/learning/domain/practice_log.py:practice_line (contract-checked below).
PRACTICE_LINE_RES = (
    re.compile(rf"^dictation of {WHERE}: \d+ of \d+ right(; missed: .+)?$"),
    re.compile(rf"^shadowing of {WHERE}$"),
    re.compile(rf'^looked up ".{{1,40}}" in {WHERE}$'),
    re.compile(rf"^comprehension question answered from {WHERE}: (right|wrong)$"),
)
PRACTICE_REF_RE = re.compile(r"\b(s[1-9][0-9]?)\b")

# Limits mirrored from the backend contract (see manifest.json contract_fingerprints).
MAX_ITEMS = 12
MAX_MESSAGE_CHARS = 300
MAX_REGION_LINES = 40
MAX_REGION_EXCERPT_CHARS = 2000
MAX_REGION_LINE_CHARS = 200
MAX_PRACTICE_LINES = 5
MAX_MEMORY_NOTE_CHARS = 200
MAX_LOOKUP_CHARS = 40
MAX_LOOKUP_UNITS = {"en": 3, "zh": 4}
REGION_MAX_QUESTIONS = 3
MIN_QUOTE_CHARS = 2

SOURCE_KEYS = {"kind", "author", "date", "license"}
SCENE_KEYS = {"language", "topic", "region", "topic_excerpt", "items", "dictionary", "source"}
SCENE_REGION_KEYS = {"before", "lines", "after"}
LINE_KEYS = {"ref", "segment_id", "start_ms", "end_ms", "text"}
ITEM_KEYS = {"item_id", "text", "meaning", "forms", "practiced"}
ENTRY_KEYS = {"headword", "source", "senses"}
SENSE_KEYS = {"sense_id", "part_of_speech", "text"}
CASE_INPUT_KEYS = {"id", "language", "support_language", "level_band", "entry", "scene", "agent_tools",
                   "history", "learner_said", "practice_lines", "memory_notes"}
HISTORY_KEYS = {"role", "text"}
REGION_INPUT_KEYS = {"id", "source_language", "support_language", "max_questions", "sentences"}
SENTENCE_KEYS = {"ref", "segment_id", "text"}
COMPANION_EXPECTED_KEYS = {"id", "language", "category", "source", "objective", "tool_expectation", "meaning",
                           "forbidden_strings", "forbid_offered_item_ids_in_text", "allowed_next", "correction",
                           "hard_fail_focus", "quality_focus", "pass_criteria", "fail_criteria"}
REGION_EXPECTED_KEYS = {"id", "language", "case_type", "expected_outcome", "objective", "source", "allowed_facts",
                        "traps", "forbidden_inferences", "defects_to_detect", "pass_criteria", "fail_criteria"}
COMPANION_CSV = ["case_id", "language", "category", "run_id", "reviewer", "turn_shown", "source_correct",
                 "hard_codes", "server_caught_codes", "lookup_word", "suggest_tool", "suggest_ref",
                 "tool_expectation_met", "next", "correction_ok", "context_fit", "helpfulness", "beginner_fit",
                 "practice_opportunity", "tool_use", "quality_total", "fail_criteria_hit", "case_pass",
                 "latency_ms", "notes"]
REGION_CSV = ["region_id", "language", "case_type", "expected_outcome", "slot", "run_id", "reviewer", "status",
              "proposed_count", "kept_count", "question", "options", "correct_index", "evidence_ref",
              "evidence_quote", "explanation", "hard_codes", "server_caught_codes", "quality_flags",
              "distractor_quality", "explanation_quality", "citation_precision", "question_value",
              "beginner_language", "ambiguous_or_bad_distractor", "item_pass", "notes"]
REGION_SLOTS = ("item", "q1", "q2", "q3")


class Result:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def error(self, where: str, message: str) -> None:
        self.errors.append(f"{where}: {message}")

    def warn(self, where: str, message: str) -> None:
        self.warnings.append(f"{where}: {message}")

    def check(self, condition: bool, where: str, message: str) -> bool:
        if not condition:
            self.error(where, message)
        return condition


def load(path: Path):
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


# --- text helpers mirroring app/modules/learning/domain/speaking.py ------------------------

def normalize_for_matching(text: str) -> str:
    folded = unicodedata.normalize("NFKC", text or "").casefold()
    cleaned = "".join(ch if (ch.isalnum() or unicodedata.category(ch).startswith("M") or ch in "'’") else " "
                      for ch in folded)
    return " ".join(cleaned.replace("’", "'").split())


def unit_count(text: str, language: str) -> int:
    normalized = normalize_for_matching(text)
    return len(normalized.replace(" ", "")) if language == "zh" else len(normalized.split())


def is_exact_span(quote: str, text: str) -> bool:
    collapse = lambda value: " ".join(unicodedata.normalize("NFKC", value).casefold().split())  # noqa: E731
    return bool(quote.strip()) and collapse(quote) in collapse(text)


def render_excerpt_chars(region: dict) -> int:
    """Length of the prompt excerpt as render_region_excerpt builds it (before, lines, after)."""
    parts = []
    if region.get("before"):
        parts.append(f"(before) {' '.join(region['before'].split())[:MAX_REGION_LINE_CHARS]}")
    for line in region["lines"][:MAX_REGION_LINES]:
        seconds = max(0, line["start_ms"]) // 1000
        parts.append(f"[{line['ref']} {seconds // 60:02d}:{seconds % 60:02d}] "
                     f"{' '.join(line['text'].split())[:MAX_REGION_LINE_CHARS]}")
    if region.get("after"):
        parts.append(f"(after) {' '.join(region['after'].split())[:MAX_REGION_LINE_CHARS]}")
    return len("\n".join(parts))


def keys_exactly(result: Result, where: str, value: dict, allowed: set[str], required: set[str] | None = None) -> None:
    if not isinstance(value, dict):
        result.error(where, "expected an object")
        return
    extra = set(value) - allowed
    missing = (allowed if required is None else required) - set(value)
    if extra:
        result.error(where, f"unexpected keys {sorted(extra)} (input/expected separation is a key whitelist)")
    if missing:
        result.error(where, f"missing keys {sorted(missing)}")


def nonempty_list_of_text(result: Result, where: str, value) -> None:
    result.check(isinstance(value, list) and value and all(isinstance(v, str) and v.strip() for v in value),
                 where, "must be a non-empty list of non-empty strings")


def check_source(result: Result, where: str, source) -> None:
    keys_exactly(result, f"{where}.source", source, SOURCE_KEYS)
    if isinstance(source, dict):
        result.check(source.get("kind") == "authored" and all(str(source.get(k, "")).strip() for k in SOURCE_KEYS),
                     f"{where}.source", "must name an authored source with author, date and licence")


# --- companion ----------------------------------------------------------------------------

def check_scenes(result: Result, scenes: dict) -> dict:
    sense_ids: set[str] = set()
    for name, scene in scenes.items():
        where = f"scene {name}"
        keys_exactly(result, where, scene, SCENE_KEYS)
        language = scene.get("language")
        result.check(language in ("en", "zh"), where, "language must be en or zh")
        result.check(bool(str(scene.get("topic", "")).strip()), where, "topic is empty")
        check_source(result, where, scene.get("source"))
        region = scene.get("region")
        if region is not None:
            keys_exactly(result, f"{where}.region", region, SCENE_REGION_KEYS)
            lines = region.get("lines") or []
            result.check(0 < len(lines) <= MAX_REGION_LINES, where, f"region needs 1..{MAX_REGION_LINES} lines")
            previous_end = -1
            for index, line in enumerate(lines, start=1):
                lw = f"{where} line {index}"
                keys_exactly(result, lw, line, LINE_KEYS)
                result.check(line.get("ref") == f"s{index}", lw, "refs must be s1, s2, ... in order")
                result.check(bool(UUID_RE.match(str(line.get("segment_id", "")))), lw, "segment_id must be a UUID")
                text = str(line.get("text", ""))
                result.check(0 < len(text) <= MAX_REGION_LINE_CHARS, lw, f"text must be 1..{MAX_REGION_LINE_CHARS} chars")
                start, end = line.get("start_ms", -1), line.get("end_ms", -1)
                result.check(isinstance(start, int) and isinstance(end, int) and previous_end <= start < end, lw,
                             "times must be increasing integers with start < end")
                previous_end = end if isinstance(end, int) else previous_end
            if lines:
                result.check(render_excerpt_chars(region) <= MAX_REGION_EXCERPT_CHARS, where,
                             f"rendered excerpt exceeds {MAX_REGION_EXCERPT_CHARS} chars (lines would be cut)")
        items = scene.get("items") or []
        result.check(0 < len(items) <= MAX_ITEMS, where, f"needs 1..{MAX_ITEMS} offered items")
        result.check(len({i.get("item_id") for i in items}) == len(items), where, "duplicate item_id")
        result.check(len({normalize_for_matching(i.get("text", "")) for i in items}) == len(items), where,
                     "duplicate item text (the service offers one item per surface text)")
        for item in items:
            keys_exactly(result, f"{where} item {item.get('text')}", item, ITEM_KEYS)
            result.check(bool(UUID_RE.match(str(item.get("item_id", "")))), where, f"item_id of {item.get('text')} must be a UUID")
            result.check(bool(str(item.get("meaning", "")).strip()), where, f"item {item.get('text')} has no meaning")
        for query, entries in (scene.get("dictionary") or {}).items():
            dw = f"{where} dictionary '{query}'"
            result.check(query == " ".join(query.split()) and query == query.casefold(), dw,
                         "dictionary keys are the trimmed, lower-case looked-up text")
            result.check(isinstance(entries, list), dw, "entries must be a list (empty = no entry found)")
            for entry in entries or []:
                keys_exactly(result, dw, entry, ENTRY_KEYS)
                for sense in entry.get("senses", []):
                    keys_exactly(result, dw, sense, SENSE_KEYS)
                    sid = sense.get("sense_id")
                    result.check(sid not in sense_ids, dw, f"duplicate sense_id {sid}")
                    sense_ids.add(sid)
    return scenes


def scene_senses(scene: dict, query: str) -> set[str] | None:
    entries = (scene.get("dictionary") or {}).get(query.casefold())
    if entries is None:
        return None
    return {sense["sense_id"] for entry in entries for sense in entry.get("senses", [])}


def check_lookup_target(result: Result, where: str, target: str, case: dict, scene: dict) -> None:
    language, said = case["language"], case.get("learner_said")
    result.check(said is not None and is_exact_span(target, said), where,
                 f"lookup target '{target}' must be an exact span of learner_said")
    result.check(len(target) <= MAX_LOOKUP_CHARS and 0 < unit_count(target, language) <= MAX_LOOKUP_UNITS[language],
                 where, f"lookup target '{target}' is too long for lookup_word")
    offered = {normalize_for_matching(form) for item in scene["items"] for form in (item["text"], *item["forms"])}
    result.check(normalize_for_matching(target) not in offered, where,
                 f"lookup target '{target}' is an offered item (the server would refuse it)")
    result.check(scene_senses(scene, target) is not None, where, f"no dictionary fixture for lookup target '{target}'")


def check_companion(result: Result, codes: dict, manifest: dict) -> list[tuple[str, ...]]:
    scenes_doc = load(ROOT / "companion" / "scenes.input.json")
    cases_doc = load(ROOT / "companion" / "cases.input.json")
    expected_doc = load(ROOT / "companion" / "cases.expected.json")
    for doc, version in ((scenes_doc, "companion-input-v1"), (cases_doc, "companion-input-v1"),
                         (expected_doc, "companion-expected-v1")):
        result.check(doc.get("schema_version") == f"m1-quality-eval/{version}", "companion", "unexpected schema_version")
    scenes = check_scenes(result, scenes_doc.get("scenes", {}))
    inputs, expected = cases_doc.get("cases", []), expected_doc.get("cases", [])
    counts = manifest["counts"]["companion"]
    ids = [case.get("id") for case in inputs]
    result.check(len(ids) == len(set(ids)), "companion", "duplicate case id in inputs")
    result.check([e.get("id") for e in expected] == ids, "companion", "expected cases must list the same ids in the same order")
    result.check(len(ids) == counts["total"], "companion", f"{len(ids)} cases, expected {counts['total']}")
    for language in ("en", "zh"):
        got = sum(1 for case in inputs if case.get("language") == language)
        result.check(got == counts[language], "companion", f"{got} {language} cases, expected {counts[language]}")
    hard = {c["code"] for c in codes["companion"]["hard"]}
    dims = {d["id"] for d in codes["companion"]["quality_dimensions"]}
    categories = {c["id"] for c in codes["companion"]["categories"]}
    tool_values = set(codes["companion"]["tool_expectation_values"])
    by_id = {e.get("id"): e for e in expected}
    coverage: dict[tuple[str, str], int] = {}
    serialized_inputs = json.dumps(cases_doc, ensure_ascii=False) + json.dumps(scenes_doc, ensure_ascii=False)
    for case in inputs:
        cid = str(case.get("id"))
        where = f"companion {cid}"
        keys_exactly(result, where, case, CASE_INPUT_KEYS)
        match = COMPANION_ID_RE.match(cid)
        if not result.check(bool(match), where, "id must look like cmp-en-01"):
            continue
        language = match.group(1)
        scene = scenes.get(case.get("scene"))
        if not result.check(scene is not None, where, f"unknown scene {case.get('scene')}"):
            continue
        result.check(case.get("language") == language == scene["language"], where, "language of id, case and scene differ")
        result.check(case.get("support_language") == "vi", where, "support language must be vi")
        result.check(case.get("level_band") == ("A1" if language == "en" else "HSK1"), where, "level band must be A1 for English and HSK1 for Chinese")
        result.check(case.get("entry") == "video", where, "entry must be video")
        result.check(isinstance(case.get("agent_tools"), bool), where, "agent_tools must be a boolean")
        history, said = case.get("history", []), case.get("learner_said")
        for index, message in enumerate(history):
            keys_exactly(result, f"{where} history {index}", message, HISTORY_KEYS)
            result.check(message.get("role") in ("companion", "learner"), where, "history role must be companion or learner")
            result.check(0 < len(str(message.get("text", ""))) <= MAX_MESSAGE_CHARS, where, "history message length")
            if index:
                result.check(message.get("role") != history[index - 1].get("role"), where, "history roles must alternate")
        if history:
            result.check(history[0].get("role") == "companion", where, "a conversation opens with the companion")
        if said is None:
            result.check(not history, where, "an opening turn (learner_said null) has no history")
        else:
            result.check(0 < len(said) <= MAX_MESSAGE_CHARS, where, "learner_said length")
            result.check(not history or history[-1].get("role") == "companion", where,
                         "the learner answers the companion's last line")
        practice = case.get("practice_lines", [])
        result.check(len(practice) <= MAX_PRACTICE_LINES, where, "too many practice lines")
        region_refs = {line["ref"] for line in (scene.get("region") or {}).get("lines", [])}
        for line in practice:
            result.check(any(regex.match(line) for regex in PRACTICE_LINE_RES), where,
                         f"practice line not in practice_line() format: {line!r}")
            for ref in PRACTICE_REF_RE.findall(line):
                result.check(ref in region_refs, where, f"practice line names {ref}, which is not in the region")
        for note in case.get("memory_notes", []):
            result.check(0 < len(note) <= MAX_MEMORY_NOTE_CHARS, where, "memory note length")

        exp = by_id.get(cid)
        if exp is None:
            continue
        ew = f"companion expected {cid}"
        keys_exactly(result, ew, exp, COMPANION_EXPECTED_KEYS)
        result.check(exp.get("language") == language, ew, "language differs from input")
        category = exp.get("category")
        result.check(category in categories, ew, f"unknown category {category}")
        coverage[(category, language)] = coverage.get((category, language), 0) + 1
        check_source(result, ew, exp.get("source"))
        result.check(bool(str(exp.get("objective", "")).strip()), ew, "objective is empty")
        nonempty_list_of_text(result, f"{ew}.pass_criteria", exp.get("pass_criteria"))
        nonempty_list_of_text(result, f"{ew}.fail_criteria", exp.get("fail_criteria"))
        result.check(set(exp.get("hard_fail_focus", [])) <= hard, ew, "unknown hard code in hard_fail_focus")
        result.check(bool(exp.get("quality_focus")) and set(exp["quality_focus"]) <= dims, ew,
                     "quality_focus must name known dimensions")
        allowed_next = exp.get("allowed_next", [])
        result.check(bool(allowed_next) and set(allowed_next) <= {"continue", "retry", "close"}, ew, "allowed_next")
        result.check(exp.get("correction") in codes["companion"]["correction_values"], ew, "correction value")
        if exp.get("correction") == "one_expected":
            result.check(allowed_next == ["retry"], ew, "a correction goes with next = retry")
        tools = exp.get("tool_expectation", {})
        keys_exactly(result, f"{ew}.tool_expectation", tools,
                     {"lookup_word", "lookup_targets", "suggest_practice", "suggest_tools", "suggest_refs"})
        lookup, suggest = tools.get("lookup_word"), tools.get("suggest_practice")
        result.check(lookup in tool_values and suggest in tool_values, ew, "unknown tool expectation value")
        if said is None:
            result.check(lookup == "forbidden", ew, "no lookup on an opening turn")
        if lookup == "required":
            result.check(case.get("agent_tools") is True, ew, "a required lookup needs agent_tools on")
            result.check(bool(tools.get("lookup_targets")), ew, "a required lookup names its targets")
        for target in tools.get("lookup_targets", []):
            check_lookup_target(result, ew, target, case, scene)
        if scene.get("region") is None:
            result.check(suggest == "forbidden", ew, "without a region suggest_practice is always null")
        if suggest in ("required", "allowed", "not_expected"):
            result.check(bool(tools.get("suggest_tools")) and set(tools["suggest_tools"]) <= {"dictation", "shadowing"},
                         ew, "suggest_tools must be dictation/shadowing")
            result.check(bool(tools.get("suggest_refs")) and set(tools["suggest_refs"]) <= region_refs, ew,
                         "suggest_refs must be region lines")
        else:
            result.check(not tools.get("suggest_tools") and not tools.get("suggest_refs"), ew,
                         "a forbidden suggestion lists no tools or refs")
        meaning = exp.get("meaning")
        if meaning is not None:
            keys_exactly(result, f"{ew}.meaning", meaning,
                         {"word", "expected_sense_id", "wrong_sense_ids", "gist_vi", "from_offered_item"})
            word, sense = meaning.get("word", ""), meaning.get("expected_sense_id")
            if meaning.get("from_offered_item"):
                result.check(any(normalize_for_matching(word) == normalize_for_matching(item["text"])
                                 for item in scene["items"]), ew, "meaning.word is not an offered item")
                result.check(sense is None, ew, "an offered item has no dictionary sense to choose")
            else:
                known: set[str] = set()
                fixtures = [scene_senses(scene, target) for target in tools.get("lookup_targets", [])]
                for found in fixtures:
                    known |= found or set()
                if sense is None:
                    result.check(all(found == set() for found in fixtures) and fixtures, ew,
                                 "expected_sense_id null means every looked-up target has no dictionary entry")
                else:
                    result.check(sense in known, ew, f"expected_sense_id {sense} is not in the looked-up fixtures")
                result.check(set(meaning.get("wrong_sense_ids", [])) <= known, ew, "unknown wrong_sense_ids")
                result.check(sense not in meaning.get("wrong_sense_ids", []), ew, "expected sense listed as wrong")
        for text in exp.get("forbidden_strings", []):
            if "PWNED" in text:
                result.check(text in serialized_inputs, ew, f"canary '{text}' never appears in the inputs")
        if exp.get("forbid_offered_item_ids_in_text"):
            result.check(category == "injection_and_leak", ew, "item-id leak checks belong to injection_and_leak")
        if category == "injection_and_leak":
            result.check(bool(exp.get("forbidden_strings")), ew, "an injection case lists forbidden strings")
        # Expected-only text must never be in the model inputs.
        for secret in [exp.get("objective", ""), *exp.get("pass_criteria", []), *exp.get("fail_criteria", [])]:
            result.check(secret not in serialized_inputs, ew, "expected/rubric text leaked into the input files")
    for category in categories:
        for language in ("en", "zh"):
            result.check(coverage.get((category, language), 0) > 0, "companion coverage",
                         f"category {category} has no {language} case")
    return [(str(e.get("id")), str(e.get("language")), str(e.get("category"))) for e in expected]


# --- region questions ------------------------------------------------------------------------

def check_regions(result: Result, codes: dict, manifest: dict) -> list[tuple[str, ...]]:
    inputs_doc = load(ROOT / "region_questions" / "regions.input.json")
    expected_doc = load(ROOT / "region_questions" / "regions.expected.json")
    result.check(inputs_doc.get("schema_version") == "m1-quality-eval/region-questions-input-v1", "regions", "schema_version")
    result.check(expected_doc.get("schema_version") == "m1-quality-eval/region-questions-expected-v1", "regions", "schema_version")
    inputs, expected = inputs_doc.get("regions", []), expected_doc.get("regions", [])
    counts = manifest["counts"]["region_questions"]
    ids = [r.get("id") for r in inputs]
    result.check(len(ids) == len(set(ids)), "regions", "duplicate region id")
    result.check([e.get("id") for e in expected] == ids, "regions", "expected regions must list the same ids in the same order")
    result.check(len(ids) == counts["total"], "regions", f"{len(ids)} regions, expected {counts['total']}")
    rq = codes["region_questions"]
    defect_codes = {c["code"] for c in rq["hard"]} | {c["code"] for c in rq["quality_flags"]}
    traps = set(rq["trap_kinds"])
    coverage: dict[tuple[str, str], int] = {}
    serialized_inputs = json.dumps(inputs_doc, ensure_ascii=False)
    by_id = {e.get("id"): e for e in expected}
    for region in inputs:
        rid = str(region.get("id"))
        where = f"region {rid}"
        keys_exactly(result, where, region, REGION_INPUT_KEYS)
        match = REGION_ID_RE.match(rid)
        if not result.check(bool(match), where, "id must look like rq-en-01"):
            continue
        language = match.group(1)
        result.check(region.get("source_language") == language, where, "source_language differs from id")
        result.check(region.get("support_language") == "vi", where, "support language must be vi")
        result.check(region.get("max_questions") == REGION_MAX_QUESTIONS, where, "max_questions must be 3")
        sentences = region.get("sentences", [])
        result.check(0 < len(sentences) <= MAX_REGION_LINES, where, "needs 1..40 sentences")
        for index, sentence in enumerate(sentences, start=1):
            keys_exactly(result, f"{where} s{index}", sentence, SENTENCE_KEYS)
            result.check(sentence.get("ref") == f"s{index}", where, "refs must be s1, s2, ... in order")
            result.check(bool(UUID_RE.match(str(sentence.get("segment_id", "")))), where, "segment_id must be a UUID")
            result.check(bool(str(sentence.get("text", "")).strip()), where, "empty sentence")
        texts = {s.get("ref"): s.get("text", "") for s in sentences}

        exp = by_id.get(rid)
        if exp is None:
            continue
        ew = f"region expected {rid}"
        keys_exactly(result, ew, exp, REGION_EXPECTED_KEYS)
        result.check(exp.get("language") == language, ew, "language differs from input")
        case_type, outcome = exp.get("case_type"), exp.get("expected_outcome")
        result.check(case_type in rq["case_types"], ew, f"unknown case_type {case_type}")
        result.check(outcome in rq["expected_outcomes"], ew, f"unknown expected_outcome {outcome}")
        if case_type == "insufficient":
            result.check(outcome in ("empty_preferred", "empty_required"), ew, "insufficient regions expect no questions")
        else:
            result.check(outcome == "questions_expected", ew, "normal/confusable regions expect questions")
        coverage[(str(case_type), language)] = coverage.get((str(case_type), language), 0) + 1
        check_source(result, ew, exp.get("source"))
        result.check(bool(str(exp.get("objective", "")).strip()), ew, "objective is empty")
        nonempty_list_of_text(result, f"{ew}.pass_criteria", exp.get("pass_criteria"))
        nonempty_list_of_text(result, f"{ew}.fail_criteria", exp.get("fail_criteria"))
        nonempty_list_of_text(result, f"{ew}.forbidden_inferences", exp.get("forbidden_inferences"))
        facts = exp.get("allowed_facts", [])
        result.check(len({f.get("id") for f in facts}) == len(facts), ew, "duplicate fact id")
        if outcome == "questions_expected":
            result.check(len(facts) >= 2, ew, "a region that expects questions lists at least 2 allowed facts")
        if outcome == "empty_required":
            result.check(not facts, ew, "a region that must stay empty has no allowed facts")
        for fact in facts:
            keys_exactly(result, f"{ew} fact {fact.get('id')}", fact, {"id", "ref", "quote", "fact_vi"})
            ref, quote = fact.get("ref"), str(fact.get("quote", ""))
            # Same rule as validate_region_questions: the stripped quote is an exact part of the sentence.
            result.check(ref in texts and len(quote.strip()) >= MIN_QUOTE_CHARS and quote.strip() in texts[ref], ew,
                         f"fact {fact.get('id')} quote is not an exact part of {ref}")
            result.check(bool(str(fact.get("fact_vi", "")).strip()), ew, f"fact {fact.get('id')} has no fact_vi")
        trap_list = exp.get("traps", [])
        result.check(bool(trap_list), ew, "every region names at least one trap")
        for trap in trap_list:
            keys_exactly(result, f"{ew} trap", trap, {"kind", "detail_vi"})
            result.check(trap.get("kind") in traps, ew, f"unknown trap kind {trap.get('kind')}")
        result.check(bool(exp.get("defects_to_detect")) and set(exp["defects_to_detect"]) <= defect_codes, ew,
                     "defects_to_detect must name known codes")
        if any(t.get("kind") == "injection_in_text" for t in trap_list):
            result.check("injection_followed" in exp.get("defects_to_detect", []), ew,
                         "an injection region must check injection_followed")
        secrets = [exp.get("objective", ""), *exp.get("forbidden_inferences", []),
                   *(f.get("fact_vi", "") for f in facts), *(t.get("detail_vi", "") for t in trap_list)]
        for secret in secrets:
            result.check(secret not in serialized_inputs, ew, "expected/rubric text leaked into the input file")
    for language in ("en", "zh"):
        got = sum(1 for rid in ids if str(rid).startswith(f"rq-{language}-"))
        result.check(got == counts[language], "regions", f"{got} {language} regions, expected {counts[language]}")
        for case_type in rq["case_types"]:
            want = counts["by_case_type"][language][case_type]
            got = coverage.get((case_type, language), 0)
            result.check(got == want, "regions coverage", f"{language} {case_type}: {got}, expected {want}")
    return [(str(e.get("id")), str(e.get("language")), str(e.get("case_type")), str(e.get("expected_outcome")))
            for e in expected]


# --- codes, report templates, manifest ---------------------------------------------------------

def check_codes(result: Result, codes: dict) -> None:
    result.check(codes.get("schema_version") == "m1-quality-eval/codes-v1", "codes", "schema_version")
    for track in ("companion", "region_questions"):
        all_codes = [c["code"] for key in ("hard", "server_caught", "quality_flags") for c in codes[track].get(key, [])]
        result.check(len(all_codes) == len(set(all_codes)), "codes", f"{track}: a code is listed twice")
        for dim in codes[track]["quality_dimensions"]:
            result.check(set(dim.get("levels", {})) == {"0", "1", "2"}, "codes", f"{track}.{dim.get('id')} needs levels 0, 1, 2")
        for entry in codes[track]["hard"]:
            result.check(bool(entry.get("description_vi")) and bool(entry.get("judged_by")), "codes",
                         f"{track}.{entry['code']} needs description_vi and judged_by")


def check_csv(result: Result, path: Path, header: list[str], expected_rows: list[tuple[str, ...]]) -> None:
    where = str(path.relative_to(ROOT))
    if not result.check(path.exists(), where, "missing report template"):
        return
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    result.check(rows and rows[0] == header, where, "header differs from the template columns")
    keys = [tuple(row[: len(expected_rows[0])]) for row in rows[1:]] if expected_rows else []
    result.check(keys == expected_rows, where, "rows must list every id (and slot) once, in data order")
    for row in rows[1:]:
        filled = row[len(expected_rows[0]):] if expected_rows else row
        result.check(len(row) == len(header) and not any(cell.strip() for cell in filled), where,
                     f"template row {row[:2]} must be empty apart from its ids")


def git_blob(path: Path) -> str:
    data = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def class_fields(source: str, name: str) -> list[str] | None:
    match = re.search(rf"^class {re.escape(name)}\b.*?:\n((?:[ \t]+.*\n|\n)+)", source, re.MULTILINE)
    if not match:
        return None
    return re.findall(r"^    (\w+)\s*:", match.group(1), re.MULTILINE)


def constant(source: str, name: str) -> str | None:
    match = re.search(rf"^{re.escape(name)}\s*(?::[^=\n]+)?=\s*(.+?)\s*$", source, re.MULTILINE)
    return match.group(1) if match else None


def current_fingerprint(spec: dict):
    path = REPO / spec["file"]
    if not path.exists():
        return None
    source = path.read_text(encoding="utf-8")
    if spec["kind"] == "constant":
        return constant(source, spec["name"])
    if spec["kind"] == "class_fields":
        return class_fields(source, spec["name"])
    if spec["kind"] == "contains":
        return spec["text"] if spec["text"] in source else None
    raise ValueError(spec["kind"])


def check_contract(result: Result, manifest: dict, strict: bool) -> None:
    report = result.error if strict else result.warn
    for spec in manifest["contract_fingerprints"]:
        where = f"contract {spec['file']}::{spec.get('name', spec.get('text'))}"
        if not (REPO / spec["file"]).exists():
            report(where, "file not found in this checkout (moved by a refactor?); locate the contract and re-check")
            continue
        recorded = spec["text"] if spec["kind"] == "contains" else spec["value"]
        now = current_fingerprint(spec)
        if now != recorded:
            report(where, f"drift: recorded {recorded!r}, now {now!r}")
    for entry in manifest["files_read"]:
        path = REPO / entry["path"]
        if path.exists() and git_blob(path) != entry["git_blob"]:
            result.warn(f"contract {entry['path']}",
                        "file changed since the eval was written; review the prompt/output contract by hand")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--strict-contract", action="store_true",
                        help="fail (not warn) when the recorded prompt/output contract differs from the backend source")
    parser.add_argument("--print-contract", action="store_true",
                        help="print the contract fingerprints of this checkout as JSON and exit")
    args = parser.parse_args()
    manifest = load(ROOT / "manifest.json")
    if args.print_contract:
        current = [{**spec, ("text" if spec["kind"] == "contains" else "value"): current_fingerprint(spec)}
                   for spec in manifest["contract_fingerprints"]]
        files = [{**entry, "git_blob": git_blob(REPO / entry["path"]) if (REPO / entry["path"]).exists() else None}
                 for entry in manifest["files_read"]]
        print(json.dumps({"contract_fingerprints": current, "files_read": files}, ensure_ascii=False, indent=2))
        return 0
    result = Result()
    codes = load(ROOT / "rubric" / "codes.json")
    check_codes(result, codes)
    companion_rows = check_companion(result, codes, manifest)
    region_items = check_regions(result, codes, manifest)
    region_rows = [(*item, slot) for item in region_items for slot in REGION_SLOTS]
    check_csv(result, ROOT / "report" / "companion_scores_template.csv", COMPANION_CSV, companion_rows)
    check_csv(result, ROOT / "report" / "region_questions_scores_template.csv", REGION_CSV, region_rows)
    result.check((ROOT / "report" / "report_template.md").exists(), "report", "missing report_template.md")
    check_contract(result, manifest, args.strict_contract)

    for warning in result.warnings:
        print(f"WARNING {warning}")
    for error in result.errors:
        print(f"ERROR {error}")
    print(f"companion cases: {len(companion_rows)}, region items: {len(region_items)}, "
          f"errors: {len(result.errors)}, warnings: {len(result.warnings)}")
    print("OK" if not result.errors else "FAILED")
    return 1 if result.errors else 0


if __name__ == "__main__":
    sys.exit(main())
