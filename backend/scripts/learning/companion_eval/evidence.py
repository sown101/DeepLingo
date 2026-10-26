"""Local write-ahead evidence for one eval run. Inspection never resumes execution.

Immutable JSON files are published using a same-directory hard link after fsync.
Unsupported filesystems fail closed; no overwrite/rename fallback is used.
"""
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
import json
import os
from pathlib import Path
from uuid import UUID, uuid4


def atomic_json_new(path: Path, value: dict) -> None:
    """Publish a complete new file exclusively. Existing evidence is never replaced."""
    raw = (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
    temp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        with temp.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temp, path)  # atomic publication, EEXIST even under concurrent creation
        if os.name != "nt":
            fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    finally:
        temp.unlink(missing_ok=True)


def read_run(path: Path) -> dict:
    """Reconstruct reservations even if the process died before a report checkpoint."""
    if not (path / "identity.json").exists():
        raise ValueError("Run identity incomplete; keep the claimed directory, do not restart this ID")
    manifest = json.loads((path / "identity.json").read_text(encoding="utf-8"))
    attempts = []
    for reservation in sorted(path.glob("request-*.reserved.json")):
        item = json.loads(reservation.read_text(encoding="utf-8"))
        if item["request"] != len(attempts) + 1 or item["run_id"] != manifest["run_id"]:
            raise ValueError("Inconsistent request evidence")
        reserved = Decimal(item["reserved_usd"])
        if not reserved.is_finite() or reserved <= 0:
            raise ValueError("Invalid reservation evidence")
        result = path / f"request-{item['request']:06d}.outcome.json"
        outcome = json.loads(result.read_text(encoding="utf-8")) if result.exists() else {"outcome": "unknown"}
        if result.exists() and (outcome["run_id"] != manifest["run_id"] or outcome["request"] != item["request"]):
            raise ValueError("Inconsistent outcome evidence")
        attempts.append({**item, **outcome})
    expected_outcomes = {f"request-{a['request']:06d}.outcome.json" for a in attempts}
    if any(p.name not in expected_outcomes for p in path.glob("request-*.outcome.json")):
        raise ValueError("Outcome without reservation")
    cases = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(path.glob("case-*.json"))]
    terminal = path / "terminal.json"
    completed_cases = {c["case_id"] for c in cases}
    return {"identity": manifest, "requests": len(attempts),
        "reserved_usd": str(sum((Decimal(a["reserved_usd"]) for a in attempts), Decimal(0))),
        "attempts": attempts, "cases": cases,
        "terminal": json.loads(terminal.read_text(encoding="utf-8")) if terminal.exists() else None,
        "incomplete_cases": sorted({a["case_id"] for a in attempts if a.get("case_id")} - completed_cases),
        "execution_resumable": False}


class RunEvidence:
    def __init__(self, path: Path, manifest: dict):
        self.path, self.manifest = path, manifest
        self.sequence = 0
        self.case_id = None

    @classmethod
    def create(cls, out: Path, run_id: str, package: dict) -> RunEvidence:
        run_id = str(UUID(run_id))
        out = out.resolve()
        # No mkdir(parents=True): the owner must select an existing output directory.
        if not out.parent.is_dir() or out.exists():
            raise FileExistsError("Output parent missing or output already exists")
        root = out.parent / "companion-evidence"
        root.mkdir(exist_ok=True)
        path = root / run_id
        path.mkdir()  # exclusive run claim; abandoned/incomplete IDs cannot be reused
        manifest = {**package, "run_id": run_id, "created_at": datetime.now(UTC).isoformat(),
            "evidence_version": "companion-eval-evidence-v1", "execution_resumable": False}
        atomic_json_new(path / "identity.json", manifest)
        evidence = cls(path, manifest)
        evidence.checkpoint()
        atomic_json_new(out, {"run_id": run_id, "evidence_directory": str(path), "execution_resumable": False})
        # Read back the actual on-disk files before the caller constructs a provider.
        if read_run(path)["identity"] != manifest:
            raise OSError("Evidence readback mismatch")
        return evidence

    def reserve(self, item: dict) -> None:
        atomic_json_new(self.path / f"request-{item['request']:06d}.reserved.json",
                        {**item, "run_id": self.manifest["run_id"], "case_id": self.case_id,
                         "reserved_at": datetime.now(UTC).isoformat(), "outcome": "unknown"})

    def outcome(self, number: int, outcome: dict) -> None:
        atomic_json_new(self.path / f"request-{number:06d}.outcome.json",
                        {**outcome, "run_id": self.manifest["run_id"], "request": number,
                         "observed_at": datetime.now(UTC).isoformat()})

    def begin_case(self, case_id: str) -> None:
        self.case_id = case_id

    def case_result(self, number: int, result: dict) -> None:
        atomic_json_new(self.path / f"case-{number:06d}.json", result)
        self.checkpoint()

    def checkpoint(self) -> None:
        self.sequence += 1
        atomic_json_new(self.path / f"report-{self.sequence:06d}.json", read_run(self.path))

    def finish(self, status: str) -> None:
        atomic_json_new(self.path / "terminal.json", {"status": status})
        self.checkpoint()
