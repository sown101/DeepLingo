"""ADR-018 phase-2 qualification on the development project: memory across two conversations.

Session 1 (memory temporarily allowed) ends through `finish`, which stores validated notes;
session 2 starts with those notes in its context. Afterwards the learner's memory notes are
deleted and the consent row is restored to its previous state. Learner turns are Azure-
synthesised speech, as in qualify_companion.py.

    venv/Scripts/python.exe -m scripts.learning.qualify_companion_memory --user <uuid> \
        --library-item <uuid> --language en --turns "I like fly." "I work in farm last summer."
"""
import argparse
import sys
from types import SimpleNamespace
from uuid import UUID

from app.bootstrap.wiring.learner import get_companion_memory_service
from app.bootstrap.wiring.speaking import get_companion_service
from app.modules.identity.contracts import CurrentUser
from app.modules.learning.domain.companion import CompanionEntry
from app.platform.config import settings
from scripts.learning.qualify_companion import learner_audio


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--user", required=True, type=UUID)
    parser.add_argument("--library-item", required=True, type=UUID)
    parser.add_argument("--language", required=True)
    parser.add_argument("--turns", nargs="+", required=True)
    args = parser.parse_args()
    if settings.ENVIRONMENT == "production":
        print("refused: qualification runs on development only")
        return 2

    memory = get_companion_memory_service()
    previous = memory.settings.get(args.user)
    if previous is not None and previous.memory_enabled:
        print("refused: this learner already uses memory; run on a learner without stored notes")
        return 2
    service = get_companion_service()
    profile = SimpleNamespace(language_code=args.language, support_language_code="vi")
    service.preferences = SimpleNamespace(get_profile_for_user=lambda user_id: profile)
    user = CurrentUser(id=args.user)
    try:
        memory.set_enabled(args.user, True)
        view = service.start(user, CompanionEntry.VIDEO, args.library_item)
        print(f"session 1 memory_status={view.memory_status}\n  companion: {view.reply}")
        for text in args.turns:
            view = service.turn(user, view.session_ticket, learner_audio(text, args.language))
            print(f"  learner  : {view.learner_transcript}\n  companion: {view.reply}")
            if view.session_ticket is None:
                break
        if view.session_ticket:
            print(f"finish remembered={service.finish(user, view.session_ticket).remembered}")
        print("stored notes:")
        for note in memory.view(args.user).notes:
            print(f"  [{note.kind.value}] {note.text}" + (f' | "{note.example_quote}"' if note.example_quote else "")
                  + (f" x{note.usage_count}" if note.kind.value == "practised_item" else ""))
        second = service.start(user, CompanionEntry.HOME, None)
        print(f"session 2 memory_status={second.memory_status}\n  companion: {second.reply}\n"
              f"  vi       : {second.reply_support}")
        notes_in_ticket = service.tickets.read(second.session_ticket).memory_notes
        print(f"  memory notes in session 2 context: {len(notes_in_ticket)}")
    finally:
        memory.notes.delete_all(args.user)
        if previous is None:
            memory.settings.table().delete().eq("user_id", str(args.user)).execute()
        else:
            memory.settings.set_enabled(args.user, False)
        print(f"cleanup: notes deleted, consent restored to {memory.status(args.user)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
