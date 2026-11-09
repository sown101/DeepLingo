"""Compare Flutter adapter URL templates with the mounted backend routes."""
import re
from pathlib import Path

from fastapi.routing import APIRoute

from app.main import app

ROOT = Path(__file__).resolve().parents[3]
# Literal HTTP methods, including ApiClient.request and multipart uploads.
_START = r"\b(?:_?api|_?client)\.(?:(get|post|postMultipart|put|delete|patch)\(|request\(\s*['\"](GET|POST|PUT|DELETE|PATCH)['\"]\s*,)\s*"
CALL = re.compile(_START + r"(['\"])(.*?)\3", re.S)
HELPER_CALL = re.compile(_START + r"(_\w+)\(", re.S)
HELPER = re.compile(r"String\s+(_\w+)\([^)]*\)\s*=>\s*(['\"])(/.*?)\2", re.S)
PARAMETER = re.compile(r"\$\{[^}]+\}|\$[A-Za-z_]\w*|\{[^}]+\}")


def _shape(path):
    return PARAMETER.sub("{}", path.split("?", 1)[0])


def test_flutter_http_calls_are_mounted():
    mounted = {
        (method, _shape(route.path.removeprefix("/api/v1/v3")))
        for route in app.routes
        if isinstance(route, APIRoute)
        for method in route.methods
    }
    calls = []
    for source in (ROOT / "deeplingo_app/lib/features").rglob("*.dart"):
        text = source.read_text(encoding="utf-8")
        prefixes = {name: _shape(path) for name, _, path in HELPER.findall(text)}
        for match in CALL.finditer(text):
            method, explicit_method, _, path = match.groups()
            # Dart concatenates adjacent literals, including Shadowing's multipart URL.
            rest = text[match.end():]
            while adjacent := re.match(r"\s*(['\"])(.*?)\1", rest, re.S):
                path += adjacent[2]
                rest = rest[adjacent.end():]
            path = re.sub(
                r"\$\{(_\w+)\([^}]*\)\}",
                lambda part: prefixes.get(part[1], part[0]), path,
            )
            assert path.startswith("/"), (source, path)
            verb = explicit_method or method.replace("Multipart", "").upper()
            calls.append((source.relative_to(ROOT), verb, _shape(path)))
        for method, explicit_method, helper in HELPER_CALL.findall(text):
            assert helper in prefixes, (source, helper)
            verb = explicit_method or method.replace("Multipart", "").upper()
            calls.append((source.relative_to(ROOT), verb, prefixes[helper]))
    assert len(calls) >= 60, "The extractor must cover the real Flutter adapters"
    missing = [(str(source), method, path) for source, method, path in calls
               if (method, path) not in mounted]
    assert not missing, missing
