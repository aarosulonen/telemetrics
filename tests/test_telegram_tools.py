import argparse
from collections import Counter
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

import telegram_tools as tools
from telemetrics import statistics


def poll_message(ident=1, public=True, multiple=False, options=None):
    options = options or [b'\x00', b'opaque-answer']
    poll = NS(answers=[NS(option=option, text=f'Answer {i}') for i, option in enumerate(options)],
              question='Question', public_voters=public, multiple_choice=multiple, closed=False)
    return NS(id=ident, chat_id=-123, sender_id=42, reactions=None,
              poll=NS(poll=poll, results=NS(results=[])), click=AsyncMock())


def vote(user, *options):
    peer = NS(user_id=user)
    return NS(peer=peer, option=options[0]) if len(options) == 1 else NS(peer=peer, options=list(options))


class ParsingTests(unittest.TestCase):
    def test_opaque_bytes_and_multiple_choices(self):
        message = poll_message(multiple=True)
        votes = [vote(1, b'\x00'), vote(2, b'\x00', b'opaque-answer'), vote(1, b'\x00')]
        self.assertEqual(tools.parse_votes(message.poll.poll, votes), {1: {0}, 2: {0, 1}})

    def test_unknown_option_is_explicit_error(self):
        with self.assertRaisesRegex(ValueError, 'absent'):
            tools.parse_votes(poll_message().poll.poll, [vote(1, b'unknown')])

    def test_reduced_vote_is_explicit_error(self):
        with self.assertRaisesRegex(ValueError, 'no answer options'):
            tools.parse_votes(poll_message().poll.poll, [NS(peer=NS(user_id=1))])

    def test_empty_vote_is_explicit_error(self):
        with self.assertRaisesRegex(ValueError, 'no answer options'):
            tools.parse_votes(poll_message().poll.poll, [vote(1)])

    def test_duplicate_poll_options_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            tools.parse_votes(poll_message(options=[b'a', b'a']).poll.poll, [])

    def test_single_choice_rejects_conflicting_votes_across_pages(self):
        with self.assertRaisesRegex(ValueError, 'Single-choice'):
            tools.parse_votes(poll_message().poll.poll,
                              [vote(1, b'\x00'), vote(1, b'opaque-answer')])

    def test_peer_ids_do_not_collide(self):
        self.assertEqual(tools.peer_id(NS(user_id=42)), 42)
        self.assertEqual(tools.peer_id(NS(channel_id=42)), -1000000000042)
        self.assertEqual(tools.peer_id(NS(chat_id=42)), -42)

    def test_reaction_counts_use_actual_count(self):
        counts = Counter()
        tools.add_reactions(counts, NS(results=[NS(reaction=NS(document_id=123), count=17),
                                               NS(reaction=NS(emoticon='ok'), count=5)]))
        self.assertEqual(counts, {'Custom emoji 123': 17, 'ok': 5})

    def test_credentials_file_and_environment(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'api.txt'
            path.write_text('123 hash', encoding='utf-8')
            with patch.dict(os.environ, {}, clear=True):
                self.assertEqual(tools.load_credentials(path), (123, 'hash'))
            with patch.dict(os.environ, {'TELEGRAM_API_ID': '456', 'TELEGRAM_API_HASH': 'env'}, clear=True):
                self.assertEqual(tools.load_credentials(path), (456, 'env'))
            with patch.dict(os.environ, {'TELEGRAM_API_ID': '456'}, clear=True):
                with self.assertRaisesRegex(ValueError, 'both'):
                    tools.load_credentials(path)

    def test_auto_defaults_to_preview_and_limit_is_positive(self):
        parser = tools.build_parser('auto', 'group')
        args = parser.parse_args([])
        self.assertFalse(args.vote)
        self.assertIsNone(args.limit)
        with self.assertRaises(argparse.ArgumentTypeError):
            tools.positive_int('0')


class AsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_pagination_empty_and_none_terminators(self):
        for end in ('', None):
            with self.subTest(end=end):
                client = AsyncMock(side_effect=[NS(votes=[vote(1, b'\x00')], next_offset='page2'),
                                               NS(votes=[vote(2, b'opaque-answer')], next_offset=end)])
                result = await tools.fetch_poll_votes(client, 'chat', poll_message(), request_factory=lambda **kw: kw)
                self.assertEqual(result, {1: {0}, 2: {1}})
                self.assertEqual(client.await_count, 2)
                self.assertEqual(client.await_args_list[1].args[0]['offset'], 'page2')

    async def test_pagination_repeated_offset_fails(self):
        client = AsyncMock(side_effect=[NS(votes=[], next_offset='same'), NS(votes=[], next_offset='same')])
        with self.assertRaisesRegex(ValueError, 'Repeated'):
            await tools.fetch_poll_votes(client, 'chat', poll_message(), request_factory=lambda **kw: kw)
        self.assertEqual(client.await_count, 2)

    async def test_actual_telethon_vote_objects_and_requests(self):
        from telethon import functions, types
        message = poll_message(multiple=True)
        client = AsyncMock(return_value=types.messages.VotesList(
            count=2,
            votes=[types.MessagePeerVote(types.PeerUser(1), b'\x00', None),
                   types.MessagePeerVoteMultiple(types.PeerChannel(2), [b'\x00', b'opaque-answer'], None)],
            chats=[], users=[], next_offset=''))
        result = await tools.fetch_poll_votes(client, types.InputPeerSelf(), message)
        self.assertEqual(result, {1: {0}, -1000000000002: {0, 1}})
        request = client.await_args.args[0]
        self.assertIsInstance(request, functions.messages.GetPollVotesRequest)
        self.assertEqual(request.id, message.id)
        self.assertEqual(request.offset, '')

    async def test_real_message_click_sends_opaque_options(self):
        from datetime import datetime, timezone
        from telethon import functions, types
        from telethon.tl.custom.message import Message
        # Deserializing also checks compatibility with the installed TL schema.
        from telethon.extensions import BinaryReader
        poll = types.Poll(id=1, question=types.TextWithEntities('Question', []), hash=0,
                          answers=[types.PollAnswer(types.TextWithEntities('A', []), b'\x00'),
                                   types.PollAnswer(types.TextWithEntities('B', []), b'opaque-answer')],
                          multiple_choice=True, public_voters=True)
        with BinaryReader(bytes(poll)) as reader:
            poll = reader.tgread_object()
        message = Message(id=1, peer_id=types.PeerUser(2), date=datetime.now(timezone.utc),
                          message='', media=types.MessageMediaPoll(poll, types.PollResults()))
        client = AsyncMock(return_value=NS())
        message._client = client
        message._input_chat = types.InputPeerSelf()
        with patch('builtins.input', return_value='1,2'):
            self.assertTrue(await tools.answer_poll(message, 'interactive', NS()))
        request = client.await_args.args[0]
        self.assertIsInstance(request, functions.messages.SendVoteRequest)
        self.assertEqual(request.options, [b'\x00', b'opaque-answer'])

    async def test_name_lookup_failure_preserves_id_but_rate_limit_stops(self):
        from telethon.errors import FloodWaitError
        client = NS(get_entity=AsyncMock(side_effect=ValueError('not cached')))
        self.assertEqual(await tools.resolve_names(client, [123]), {123: '123'})
        client.get_entity.side_effect = FloodWaitError(request=None, capture=120)
        with self.assertRaises(FloodWaitError):
            await tools.resolve_names(client, [123])

    async def test_missing_and_duplicate_groups_are_clear_errors(self):
        class Client:
            async def iter_dialogs(self):
                yield NS(name='duplicate', entity=1)
                yield NS(name='duplicate', entity=2)
        for group in ('missing', 'duplicate'):
            with self.assertRaisesRegex(ValueError, 'numeric chat ID'):
                await tools.resolve_group(Client(), group)

    async def test_auto_preview_does_not_vote(self):
        message = poll_message()
        result = await tools.answer_poll(message, 'auto', NS(option=1, vote=False))
        self.assertFalse(result)
        message.click.assert_not_awaited()

    async def test_explicit_auto_vote_and_closed_or_answered_skip(self):
        message = poll_message()
        self.assertTrue(await tools.answer_poll(message, 'auto', NS(option=2, vote=True)))
        message.click.assert_awaited_once_with(i=1)
        message.click.reset_mock()
        message.poll.poll.closed = True
        self.assertFalse(await tools.answer_poll(message, 'auto', NS(option=1, vote=True)))
        message.poll.poll.closed = False
        message.poll.results.results = [NS(chosen=True)]
        self.assertFalse(await tools.answer_poll(message, 'auto', NS(option=1, vote=True)))
        message.click.assert_not_awaited()

    async def test_interactive_multiple_choice_and_skip(self):
        message = poll_message(multiple=True)
        with patch('builtins.input', return_value='1,2'):
            self.assertTrue(await tools.answer_poll(message, 'interactive', NS()))
        message.click.assert_awaited_once_with(i=[0, 1])
        message.click.reset_mock()
        with patch('builtins.input', return_value=''):
            self.assertFalse(await tools.answer_poll(message, 'interactive', NS()))
        message.click.assert_not_awaited()


class ReportTests(unittest.IsolatedAsyncioTestCase):
    async def run_report(self, mode, messages, answers=None, **options):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        output = Path(directory.name) / ('output.csv' if mode == 'export' else 'output.txt')
        args = NS(output=output, group='group', limit=None, min_common=1, **options)

        class Client:
            get_me = AsyncMock(return_value=NS(id=1))
            get_entity = AsyncMock(side_effect=lambda ident: NS(username=f'user{ident}'))

            async def iter_messages(self, entity, limit):
                for message in messages:
                    yield message

        with patch.object(statistics, 'fetch_poll_votes', AsyncMock(side_effect=answers)):
            await tools.collect(Client(), 'chat', args, mode)
        return output.read_text(encoding='utf-8')

    async def test_participation_once_per_poll_and_anonymous_excluded(self):
        result = await self.run_report('voters', [poll_message(multiple=True), poll_message(public=False)],
                                       [{1: {0, 1}, 2: {1}}])
        self.assertIn('user1 (1) -- 1', result)
        self.assertIn('user2 (2) -- 1', result)
        self.assertIn('anonymous: 1', result)

    async def test_bad_poll_excluded_in_full(self):
        result = await self.run_report('voters', [poll_message(), poll_message()],
                                       [ValueError('bad option'), {2: {0}}])
        self.assertIn('ValueError: 1', result)
        self.assertIn('processed 1 voter lists', result)
        self.assertIn('user2 (2) -- 1', result)

    async def test_similarity_exact_sets_and_joint_denominator(self):
        result = await self.run_report('similarity', [poll_message() for _ in range(3)],
                                       [{1: {0, 1}, 2: {0, 1}}, {1: {0}, 2: {1}}, {2: {0}}])
        self.assertIn('50.00% (1/2 common polls)', result)

    async def test_sanuli_no_success_and_missing_polls(self):
        messages = [poll_message(options=[bytes([i]) for i in range(7)]) for _ in range(2)]
        result = await self.run_report('sanuli', messages, [{2: {6}}, {}])
        self.assertIn('Average guesses on successful attempts: N/A', result)
        self.assertIn('Not answered: 1', result)

    async def test_sanuli_mean_excludes_failed_attempts(self):
        messages = [poll_message(options=[bytes([i]) for i in range(7)]) for _ in range(3)]
        result = await self.run_report('sanuli', messages, [{2: {0}}, {2: {2}}, {2: {6}}])
        self.assertIn('Average guesses on successful attempts: 2.00', result)
        self.assertIn('Not answered: 0', result)

    async def test_rate_limit_is_not_reported_as_missing_votes(self):
        from telethon.errors import FloodWaitError
        with self.assertRaises(FloodWaitError):
            await self.run_report('voters', [poll_message()], [FloodWaitError(request=None, capture=120)])

    async def test_export_header_and_all_selected_answers(self):
        result = await self.run_report('export', [poll_message(multiple=True)], [{2: {0, 1}}])
        self.assertEqual(result.splitlines(), ['chat_id,poll_id,answer_index,user_id,username',
                                              '-123,1,0,2,user2', '-123,1,1,2,user2'])

    async def test_failed_export_preserves_previous_report(self):
        from telethon.errors import FloodWaitError
        with TemporaryDirectory() as directory:
            output = Path(directory) / 'report.csv'
            output.write_text('previous report', encoding='utf-8')
            args = NS(output=output, group='group', limit=None)

            class Client:
                get_entity = AsyncMock(return_value=NS(username='user2'))

                async def iter_messages(self, entity, limit):
                    yield poll_message()
                    yield poll_message(ident=2)

            with patch.object(statistics, 'fetch_poll_votes', AsyncMock(side_effect=[
                    {2: {0}}, FloodWaitError(request=None, capture=120)])):
                with self.assertRaises(FloodWaitError):
                    await tools.collect(Client(), 'chat', args, 'export')
            self.assertEqual(output.read_text(encoding='utf-8'), 'previous report')
            self.assertEqual(list(Path(directory).iterdir()), [output])

    async def test_message_and_poll_count_handle_channel_senders(self):
        message = poll_message()
        message.sender_id = -1000000000042
        for mode in ('messages', 'polls'):
            result = await self.run_report(mode, [message])
            self.assertIn('(-1000000000042) -- 1', result)


if __name__ == '__main__':
    unittest.main()
