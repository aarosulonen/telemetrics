import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from telemetrics.meetings import meeting_counts, opening_minute, read_meeting_cache
from telemetrics.session_lock import session_lock
from telemetrics.statistics import collect
from telemetrics.telegram import fetch_reactors


class MeetingTests(unittest.TestCase):
    def test_exact_candidates_and_invalid_times(self):
        examples = {
            "meeting opening in 2024": None,
            "meeting opening at 12345": None,
            "meeting opening at 10:99 then 11:30": 690,
            "ovet avataan klo 17:00": None,
            "vokous avattii klo 2218": 1338,
            "Kokous avataan 15.03. klo 20.10": 1210,
            "Kokous alkaa 19:00, mutta ovet avataan klo 18:00": 1140,
            "Ovet avataan klo 18:00 ja kokous alkaa 19:00": 1140,
            "1. Kokouksen avaus\n19.08": 1148,
            "1) Kokouksen avaus\n\nKlo 20.10": 1210,
            "1. Kokouksen avaus\n2. Kokouksen päättäminen klo 21:00": None,
            "Ovet avataan 18:00\n1. Kokouksen avaus\nKlo 20:30": 1230,
            "Kokous alkaa 18:00\n1. Kokouksen avaus\nKlo 20:30": 1230,
            "1. Kokouksen avaus": None,
            "19.08": None,
        }
        for line, expected in examples.items():
            with self.subTest(line=line):
                self.assertEqual(opening_minute(line), expected)

    def test_filter_applies_to_entire_hours_before_binning(self):
        observations = [{"minute": minute} for minute in [15, 390, 599, 600, 1439]]
        self.assertEqual(meeting_counts(observations, {6, 7, 8, 9}, 10),
                         {1450: 1, 600: 1, 1430: 1})
        self.assertEqual(meeting_counts([], (), 60), {})

    def test_legacy_cache_does_not_carry_heading_between_messages(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.json"
            path.write_text(json.dumps({"message_texts": [
                "1. Kokouksen avaus", "19.08", "meeting opening at 20:30"
            ]}), encoding="utf-8")
            self.assertEqual(read_meeting_cache(path), [{"minute": 1230}])
            path.write_text('{"message_texts": [null]}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "list of message texts"):
                read_meeting_cache(path)


class ReactorTests(unittest.IsolatedAsyncioTestCase):
    async def test_pages_count_distinct_reactors_not_entity_metadata(self):
        from telethon.types import PeerChannel, PeerUser, User

        pages = [
            NS(reactions=[NS(peer_id=PeerUser(5))], users=[User(id=5, first_name="Visible"),
               User(id=6, first_name="Metadata only")], chats=[], next_offset="more"),
            NS(reactions=[NS(peer_id=PeerUser(5)), NS(peer_id=PeerChannel(5))],
               users=[], chats=[], next_offset=None),
        ]
        client = AsyncMock(side_effect=pages)
        names = {}
        self.assertEqual(await fetch_reactors(client, "chat", NS(id=11), names=names),
                         {5, -1000000000005})
        self.assertEqual(names[5], "Visible")
        self.assertEqual(client.await_args.args[0].offset, "more")

    async def test_failed_message_never_reuses_previous_reactors(self):
        from telethon.types import MessageReactions, ReactionCount, ReactionEmoji

        class Client:
            get_entity = AsyncMock(side_effect=lambda ident: NS(username=f"user{ident}"))

            async def iter_messages(self, entity, limit):
                reactions = MessageReactions([ReactionCount(ReactionEmoji("👍"), 1)], can_see_list=True)
                yield NS(id=7, reactions=reactions)
                yield NS(id=8, reactions=reactions)

        with TemporaryDirectory() as directory:
            output = Path(directory) / "reactors.txt"
            args = NS(output=output, group="group", limit=None)
            with patch("telemetrics.statistics.fetch_reactors", AsyncMock(
                    side_effect=[{5}, ValueError("invalid page")])):
                await collect(Client(), "chat", args, "reactors")
            report = output.read_text(encoding="utf-8")
            self.assertIn("user5 (5) -- 1", report)
            self.assertIn("ValueError: 1", report)

    async def test_tags_are_excluded_and_hidden_lists_only_count_in_emoji_totals(self):
        from telethon.types import MessageReactions, ReactionCount, ReactionEmoji, ReactionPaid

        class Client:
            get_entity = AsyncMock(return_value=NS(username="visible"))

            async def iter_messages(self, entity, limit):
                yield NS(id=1, reactions=MessageReactions(
                    [ReactionCount(ReactionEmoji("👍"), 99)], reactions_as_tags=True))
                yield NS(id=2, reactions=MessageReactions(
                    [ReactionCount(ReactionEmoji("👍"), 10), ReactionCount(ReactionPaid(), 25)]))
                yield NS(id=3, reactions=MessageReactions(
                    [ReactionCount(ReactionEmoji("👍"), 5)], can_see_list=True))

        with TemporaryDirectory() as directory:
            output = Path(directory) / "report.txt"
            args = NS(output=output, group="group", limit=None)
            await collect(Client(), "chat", args, "reactions")
            report = output.read_text(encoding="utf-8")
            self.assertIn("👍 -- 15", report)
            self.assertIn("Telegram Stars (paid reactions) -- 25", report)
            with patch("telemetrics.statistics.fetch_reactors", AsyncMock(return_value={5})) as fetch:
                await collect(Client(), "chat", args, "reactors")
                fetch.assert_awaited_once()
                self.assertEqual(fetch.await_args.args[2].id, 3)
            report = output.read_text(encoding="utf-8")
            self.assertIn("reactor list unavailable: 1", report)
            self.assertIn("visible (5) -- 1", report)


class SessionTests(unittest.TestCase):
    def test_same_session_cannot_be_opened_twice_and_unlocks_on_exit(self):
        with TemporaryDirectory() as directory:
            session = str(Path(directory) / "account")
            with session_lock(session):
                with self.assertRaisesRegex(ValueError, "Cannot lock session"):
                    with session_lock(session + ".session"):
                        self.fail("Duplicate session acquired")
            with session_lock(session):
                pass
