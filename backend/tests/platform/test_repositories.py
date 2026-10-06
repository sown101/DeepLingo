from uuid import UUID

from app.modules.content.infrastructure.repositories.languages import LanguageRepository
from app.modules.learner.infrastructure.profiles import ProfileRepository
from app.modules.learner.infrastructure.user_language_preferences import (
    UserLanguagePreferenceRepository,
)
from app.modules.content.infrastructure.repositories.videos import VideoRepository


USER_ID = UUID("11111111-1111-1111-1111-111111111111")


class Result:
    def __init__(self, data):
        self.data = data


class FakeQuery:
    def __init__(self, data):
        self.data = data
        self.calls = []

    def select(self, value):
        self.calls.append(("select", value))
        return self

    def update(self, value):
        self.calls.append(("update", value))
        return self

    def insert(self, value):
        self.calls.append(("insert", value))
        return self

    def upsert(self, value, **kwargs):
        self.calls.append(("upsert", value, kwargs))
        return self

    def eq(self, field, value):
        self.calls.append(("eq", field, value))
        return self

    def order(self, field, **kwargs):
        self.calls.append(("order", field, kwargs))
        return self

    def limit(self, value):
        self.calls.append(("limit", value))
        return self

    def execute(self):
        return Result(self.data)


class FakeSupabaseClient:
    def __init__(self, data):
        self.data = data
        self.schema_name = None
        self.table_name = None
        self.query = None
        self.queries = []

    def schema(self, name):
        self.schema_name = name
        return self

    def table(self, name):
        self.table_name = name
        self.query = FakeQuery(self.data)
        self.queries.append(self.query)
        return self.query


def test_language_repository_targets_v3_schema_and_maps_rows():
    client = FakeSupabaseClient(
        [
            {
                "code": "en",
                "name_en": "English",
                "name_native": "English",
                "script": "Latin",
                "is_active": True,
                "display_order": 1,
            }
        ]
    )
    repo = LanguageRepository(client)

    rows = repo.list_active()

    assert repo.qualified_table_name == "v3.languages"
    assert client.schema_name == "v3"
    assert client.table_name == "languages"
    assert rows[0].code == "en"
    assert ("eq", "is_active", True) in client.query.calls


def test_profile_repository_scopes_lookup_to_authenticated_user_id():
    client = FakeSupabaseClient(
        [
            {
                "id": str(USER_ID),
                "display_name": "Ada",
                "timezone": "UTC",
            }
        ]
    )
    repo = ProfileRepository(client)

    profile = repo.get_by_user_id(USER_ID)

    assert client.schema_name == "v3"
    assert client.table_name == "profiles"
    assert ("eq", "id", str(USER_ID)) in client.query.calls
    assert profile.id == USER_ID


def test_language_preference_repository_enforces_user_ownership_in_query():
    preference_id = UUID("33333333-3333-3333-3333-333333333333")
    client = FakeSupabaseClient(
        [
            {
                "id": str(preference_id),
                "user_id": str(USER_ID),
                "language_code": "en",
                "is_primary": True,
                "preferences": {},
            }
        ]
    )
    repo = UserLanguagePreferenceRepository(client)

    preference = repo.get_for_user(preference_id, USER_ID)

    assert client.schema_name == "v3"
    assert client.table_name == "user_language_preferences"
    assert ("eq", "id", str(preference_id)) in client.query.calls
    assert ("eq", "user_id", str(USER_ID)) in client.query.calls
    assert preference.user_id == USER_ID


def test_language_profile_upsert_demotes_only_current_user_and_is_idempotent():
    client = FakeSupabaseClient(
        [
            {
                "id": "33333333-3333-3333-3333-333333333333",
                "user_id": str(USER_ID),
                "language_code": "ja",
                "support_language_code": "vi",
                "is_primary": True,
                "preferences": {},
            }
        ]
    )
    repo = UserLanguagePreferenceRepository(client)

    profile = repo.upsert_profile_for_user(
        user_id=USER_ID,
        learning_language="ja",
        support_language="vi",
    )

    assert ("eq", "user_id", str(USER_ID)) in client.queries[0].calls
    assert ("eq", "is_primary", True) in client.queries[0].calls
    upsert_call = next(call for call in client.queries[1].calls if call[0] == "upsert")
    assert upsert_call[1]["user_id"] == str(USER_ID)
    assert upsert_call[1]["language_code"] == "ja"
    assert upsert_call[1]["support_language_code"] == "vi"
    assert upsert_call[2] == {"on_conflict": "user_id,language_code"}
    assert profile.support_language_code == "vi"


def test_video_processing_claim_is_atomic_on_pending_status():
    video_id = UUID("55555555-5555-5555-5555-555555555555")
    client = FakeSupabaseClient(
        [
            {
                "id": str(video_id),
                "source": "youtube",
                "external_video_id": "shared123",
                "original_language_code": "ja",
                "title": "Video",
                "processing_status": "processing",
            }
        ]
    )
    repo = VideoRepository(client)

    claimed = repo.claim_pending_processing(video_id)

    assert claimed.processing_status == "processing"
    assert ("eq", "id", str(video_id)) in client.query.calls
    assert ("eq", "processing_status", "pending") in client.query.calls
