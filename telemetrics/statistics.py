"""Collect and aggregate Telegram history."""
from collections import Counter, defaultdict
from contextlib import ExitStack
import csv
from datetime import datetime, timezone
import logging

from .config import ROOT
from .report_io import atomic_text_output
from .reports import write_report
from .telegram import fetch_poll_votes, fetch_reactors, resolve_names
from .voting import answer_poll

LOG = logging.getLogger(__name__)


def add_reactions(counts, reactions):
    for result in reactions.results:
        emoji = getattr(result.reaction, "emoticon", None)
        if emoji is None:
            document_id = getattr(result.reaction, "document_id", None)
            reaction_type = type(result.reaction).__name__
            if document_id is not None:
                emoji = f"Custom emoji {document_id}"
            else:
                emoji = "Telegram Stars (paid reactions)" if reaction_type == "ReactionPaid" else reaction_type
        counts[emoji] += result.count


async def collect(client, entity, args, mode):
    from telethon.errors import FloodWaitError, RPCError
    counts = Counter()
    same = Counter()
    common = Counter()
    sanuli = defaultdict(Counter)
    skipped = Counter()
    started = datetime.now(timezone.utc)
    from telethon.utils import get_peer_id
    try:
        chat_id = get_peer_id(entity)
    except TypeError:
        chat_id = "unavailable"
    provenance = f"Chat ID: {chat_id}. Scan started: {started.isoformat()}."
    scanned = polls = processed = submitted = reacted = 0
    my_id = (await client.get_me()).id if mode == "similarity" else None
    name_cache = {}
    output = getattr(args, "output", None)
    output_dir = getattr(args, "output_dir", None)
    if getattr(args, "new_run", False):
        output_dir = ROOT / "results" / started.strftime("%Y%m%dT%H%M%S.%fZ")
    with ExitStack() as outputs:
        if mode == "export":
            output = output or (output_dir or ROOT) / "answers_data.csv"
            export_file = outputs.enter_context(atomic_text_output(output, newline=""))
            writer = csv.writer(export_file)
            writer.writerow(["chat_id", "poll_id", "answer_index", "user_id", "username"])
        async for message in client.iter_messages(entity, limit=args.limit):
            scanned += 1
            if mode == "messages":
                if message.sender_id is not None:
                    counts[message.sender_id] += 1
                continue
            if mode in {"reactions", "reactors"}:
                reactions = message.reactions
                if reactions is None or not reactions.results:
                    continue
                if reactions.reactions_as_tags:
                    skipped["message tags"] += 1
                    continue
                reacted += 1
                if mode == "reactions":
                    add_reactions(counts, reactions)
                    continue
                if not reactions.can_see_list:
                    skipped["reactor list unavailable"] += 1
                    continue
                try:
                    reactors = await fetch_reactors(client, entity, message, names=name_cache)
                except FloodWaitError:
                    raise
                except (RPCError, ValueError) as error:
                    skipped[type(error).__name__] += 1
                    LOG.warning("Skipped reaction list for message %s: %s", message.id, error)
                else:
                    counts.update(reactors)
                    processed += 1
                continue
            if not message.poll:
                continue
            polls += 1
            if mode == "polls":
                if message.sender_id is not None:
                    counts[message.sender_id] += 1
                continue
            if mode in {"interactive", "auto"}:
                try:
                    submitted += await answer_poll(message, mode, args)
                except FloodWaitError:
                    raise
                except RPCError as error:
                    skipped[type(error).__name__] += 1
                    LOG.warning("Vote failed for message %s: %s", message.id, type(error).__name__)
                continue
            poll = message.poll.poll
            if not poll.public_voters:
                skipped["anonymous"] += 1
                continue
            if mode == "sanuli" and (len(poll.answers) != 7 or poll.multiple_choice):
                skipped["not a single-choice, seven-answer poll"] += 1
                continue
            try:
                answers = await fetch_poll_votes(client, entity, message, names=name_cache)
            except FloodWaitError:
                raise
            except (RPCError, ValueError) as error:
                skipped[type(error).__name__] += 1
                LOG.warning("Skipped message %s: %s", message.id, error)
                continue
            processed += 1
            if mode == "voters":
                counts.update(answers.keys())
            elif mode == "similarity" and my_id in answers:
                for user, choices in answers.items():
                    if user != my_id:
                        common[user] += 1
                        same[user] += choices == answers[my_id]
            elif mode == "sanuli":
                for user, choices in answers.items():
                    sanuli[user].update(choices)
            elif mode == "export":
                name_cache.update(await resolve_names(client, answers.keys() - name_cache.keys()))
                for user, choices in sorted(answers.items()):
                    for choice in sorted(choices):
                        writer.writerow([message.chat_id, message.id, choice, user, name_cache[user]])
    summary = f"Scanned {scanned} messages; found {polls} polls; processed {processed} voter lists."
    if mode in {"reactions", "reactors"}:
        summary = f"Scanned {scanned} messages. Found {reacted} with reactions."
        if mode == "reactors":
            summary += f" Processed {processed} visible reaction lists."
    skip_summary = ", ".join(f"{reason}: {count}" for reason, count in sorted(skipped.items())) or "none"
    print(summary)
    print(f"Skipped/failed: {skip_summary}")
    if mode in {"auto", "interactive"}:
        print(f"Submitted {submitted} votes.")
        return
    if mode == "export":
        print(f"Results: {output}")
        return
    filenames = {"reactors": "reactor_leaderboard.txt", "voters": "poll_vote_results.txt", "polls": "poll_counter_results.txt", "messages": "message_counter_results.txt", "reactions": "reaction_counter_results.txt", "similarity": "same_answers_percentage_results.txt", "sanuli": "sanuli_stats_results.txt"}
    output = output or (output_dir or ROOT / "results") / filenames[mode]
    ids = set(sanuli) if mode == "sanuli" else set(user for user in common if common[user] >= args.min_common) if mode == "similarity" else set(counts)
    names = {}
    if mode != "reactions":
        names = {ident: name_cache[ident] for ident in ids & name_cache.keys()}
        names.update(await resolve_names(client, ids - names.keys()))
    min_common = getattr(args, "min_common", 1)
    write_report(output, args.group, provenance, summary, skip_summary, mode, names,
                 counts, sanuli, processed, common, same, min_common)
    if getattr(args, "show", False):
        with output.open(encoding="utf-8") as report:
            for line in report:
                print(line, end="")
    print(f"Results: {output}")
