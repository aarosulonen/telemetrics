"""Extract and summarize candidate meeting opening times."""

from collections import Counter
from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
import re

from .config import ROOT
from .report_io import atomic_text_output


OPENING = re.compile(
    r"\b(?:avataan|avattii[n]?|avattu|avasi|avaa|avaus|alkaa|alkoi|aloitetaan|aloitettiin|"
    r"aloitettu|aloitti|aloitus|alku|start(?:ing|taa|taus|taaminen|taamme)?|"
    r"begin(?:ning|s)?|begun|open(?:ing|ed)?)\b", re.IGNORECASE
)
MEETING = re.compile(r"\b(?:[kv]okou(?:s|ksen|sta|kseen|ksessa)|meetings?)\b", re.IGNORECASE)
HEADING = re.compile(r"\s*1[.)]\s+(?:[kv]okouksen\s+avaus|meeting\s+opening)\b\s*[:.]?\s*",
                     re.IGNORECASE)
AGENDA_ITEM = re.compile(r"\s*\d+[.)]\s+(?=[^\W\d_])")
CLAUSE_BREAK = re.compile(r"[;,]|\s+(?:ja|mutta|and|but)\s+", re.IGNORECASE)
CLOCK_MARKER = r"(?:klo\.?|kello|at)"
CLOCK = re.compile(r"(?<![\w:.])([01]?\d|2[0-3])[:.]([0-5]\d)(?![\w:]|\.\d)")
MARKED_CLOCK = re.compile(
    rf"\b{CLOCK_MARKER}\s*[:=]?\s*(?:{CLOCK.pattern}|([01]\d|2[0-3])([0-5]\d)(?![\w:.]))",
    re.IGNORECASE
)
PARSER_VERSION = 2


def clock_minute(line):
    marked = MARKED_CLOCK.search(line)
    if marked:
        hour, minute = marked.group(1, 2) if marked[1] else marked.group(3, 4)
        return int(hour) * 60 + int(minute)
    match = CLOCK.search(line)
    return int(match[1]) * 60 + int(match[2]) if match else None


def opening_minute(text):
    """Prefer the opening agenda item, then a line about opening a meeting."""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        heading = HEADING.match(line)
        if not heading:
            continue
        # A heading can carry the time itself or introduce the first body line.
        minute = clock_minute(CLAUSE_BREAK.split(line[heading.end():], maxsplit=1)[0])
        if minute is not None:
            return minute
        for body in lines[index + 1:]:
            if not body.strip():
                continue
            if not AGENDA_ITEM.match(body):
                minute = clock_minute(CLAUSE_BREAK.split(body, maxsplit=1)[0])
                if minute is not None:
                    return minute
            break
    for line in lines:
        for clause in CLAUSE_BREAK.split(line):
            if OPENING.search(clause) and MEETING.search(clause):
                minute = clock_minute(clause)
                if minute is not None:
                    return minute
    return None


def read_meeting_cache(path, identity=None):
    with Path(path).open(encoding="utf-8") as stream:
        data = json.load(stream)
    if not isinstance(data, dict):
        raise ValueError("Meeting cache must contain an object.")
    if identity is None and "message_texts" in data:
        texts = data["message_texts"]
        if not isinstance(texts, list) or not all(isinstance(text, str) for text in texts):
            raise ValueError("Legacy meeting cache must contain a list of message texts.")
        return [{"minute": minute} for text in texts
                if (minute := opening_minute(text)) is not None]
    if data.get("schema") != 1:
        raise ValueError("Meeting cache schema does not match.")
    if identity is not None and (
        data.get("identity") != identity or data.get("parser_version") != PARSER_VERSION
    ):
        raise ValueError("Meeting cache identity or parser version does not match.")
    rows = data.get("observations")
    if not isinstance(rows, list) or any(
        not isinstance(row, dict)
        or type(row.get("minute")) is not int or not 0 <= row["minute"] < 1440
        or type(row.get("message_id")) is not int
        or not isinstance(row.get("sent_at"), str)
        for row in rows
    ):
        raise ValueError("Meeting cache contains invalid observations.")
    if len({row["message_id"] for row in rows}) != len(rows):
        raise ValueError("Meeting cache contains duplicate message IDs.")
    for row in rows:
        if datetime.fromisoformat(row["sent_at"]).utcoffset() is None:
            raise ValueError("Meeting cache timestamps must include an offset.")
    return rows


async def collect_meetings(client, entity, args):
    from telethon.utils import get_peer_id

    identity = {"account": (await client.get_me()).id, "chat": get_peer_id(entity),
                "limit": args.limit}
    cache_dir = args.cache_dir or ROOT / "cache"
    limit = args.limit if args.limit is not None else "all"
    path = cache_dir / f"meetings-{identity['account']}-{identity['chat']}-{limit}.json"
    now = datetime.now(timezone.utc)
    if not args.refresh:
        try:
            modified = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
            if now - modified < timedelta(days=7):
                return read_meeting_cache(path, identity)
        except (OSError, ValueError):
            pass
    observations = {}
    async for message in client.iter_messages(entity, limit=args.limit):
        minute = opening_minute(message.message or "")
        if minute is not None:
            observations[message.id] = {
                "minute": minute, "message_id": message.id, "sent_at": message.date.isoformat()
            }
    rows = list(observations.values())
    with atomic_text_output(path) as stream:
        json.dump({"schema": 1, "parser_version": PARSER_VERSION,
                   "identity": identity, "observations": rows}, stream)
    return rows


def meeting_counts(observations, excluded_hours, bin_minutes):
    """Apply the time filter before binning and put early hours after midnight."""
    counts = Counter()
    for observation in observations:
        minute = observation["minute"]
        if minute // 60 in excluded_hours:
            continue
        if minute < 8 * 60:
            minute += 24 * 60
        counts[minute // bin_minutes * bin_minutes] += 1
    return counts


def render_meetings(observations, args):
    counts = meeting_counts(observations, args.exclude_hours, args.bin_minutes)
    included = sum(counts.values())
    lines = [
        "Candidate meeting opening times (up to one per message)",
        f"Included {included} of {len(observations)} candidates.",
    ]
    minutes = sorted(counts)
    labels = [f"{minute // 60 % 24:02d}:{minute % 60:02d}" for minute in minutes]
    values = [counts[minute] for minute in minutes]
    lines.extend(f"{label}  {value}" for label, value in zip(labels, values))
    if not counts:
        lines.append("No matching opening times.")
    if args.output:
        with atomic_text_output(args.output) as stream:
            stream.write("\n".join(lines) + "\n")
    else:
        print("\n".join(lines))
    if args.plot and counts:
        try:
            import matplotlib.pyplot as plt
        except ImportError:
            logging.getLogger(__name__).warning(
                'Chart unavailable. Install the plotting extra with pip install ".[meetings]". '
                'The text report is complete.'
            )
            return
        figure, axis = plt.subplots(figsize=(11, 5))
        axis.bar(minutes, values, width=args.bin_minutes * 0.9, align="edge")
        axis.set(xlabel="Clock time", ylabel="Candidate messages", title=lines[0])
        first_hour = minutes[0] // 60 * 60
        last_hour = (minutes[-1] + args.bin_minutes + 59) // 60 * 60
        ticks = list(range(first_hour, last_hour + 1, 60))
        axis.set_xticks(ticks, [f"{minute // 60 % 24:02d}:00" for minute in ticks])
        axis.tick_params(axis="x", labelrotation=60)
        figure.tight_layout()
        plt.show()
