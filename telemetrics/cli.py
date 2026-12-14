"""Command-line entry points for Telemetrics."""
import argparse
import asyncio
import logging
import os
from pathlib import Path

from .config import load_credentials, session_path
from .meetings import collect_meetings, read_meeting_cache, render_meetings
from .session_lock import session_lock
from .statistics import collect
from .telegram import resolve_group


def positive_int(value):
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def add_options(parser, mode, group=None, session=None):
    parser.add_argument("--group", default=os.environ.get("TELEGRAM_GROUP", group), help="Exact title, numeric ID, or @username")
    parser.add_argument("--limit", type=positive_int, help="Maximum messages scanned (default: all history)")
    default_session = session_path("Answer_polls" if mode == "interactive" else "poll_voters")
    parser.add_argument("--session", default=str(session or default_session))
    if mode not in {"interactive", "auto"}:
        parser.add_argument("--output", type=Path, help="Output path")
    if mode not in {"interactive", "auto", "meetings"}:
        paths = parser.add_mutually_exclusive_group()
        paths.add_argument("--output-dir", type=Path, help="Directory for the default report filename")
        paths.add_argument("--new-run", action="store_true", help="Use a new timestamped output directory")
    if mode == "similarity":
        parser.add_argument("--min-common", type=positive_int, default=20, help="Minimum jointly answered polls")
    if mode in {"reactions", "reactors"}:
        parser.add_argument("--show", action=argparse.BooleanOptionalAction, default=False,
                            help="Print the completed reaction report to the terminal")
    if mode == "auto":
        parser.add_argument("--vote", action="store_true", help="Submit votes; default only previews unanswered polls")
        parser.add_argument("--option", type=positive_int, default=1, help="Answer number, starting at 1 (default: 1)")
    if mode == "meetings":
        source = parser.add_mutually_exclusive_group()
        source.add_argument("--input-cache", type=Path, help="Read a JSON cache offline")
        source.add_argument("--refresh", action="store_true", help="Fetch fresh data instead of using the cache")
        parser.add_argument("--cache-dir", type=Path, help="Directory for live history caches")
        parser.add_argument("--exclude-hours", type=int, nargs="+", choices=range(24),
                            default=(), metavar="HOUR", help="Exclude complete clock hours (0–23)")
        parser.add_argument("--bin-minutes", type=int, choices=(10, 30, 60), default=60)
        parser.add_argument("--plot", action=argparse.BooleanOptionalAction, default=False,
                            help="Show a chart with the optional plotting dependency")


def build_parser(mode, group=None, session=None):
    parser = argparse.ArgumentParser(description=f"Telegram {mode.replace('_', ' ')}")
    add_options(parser, mode, group, session)
    return parser


def execute(parser, args, mode):
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    if mode == "meetings" and args.input_cache:
        if args.limit is not None:
            parser.error("--limit applies only to live history scans")
        try:
            print(f"Reading meeting cache: {args.input_cache}", flush=True)
            render_meetings(read_meeting_cache(args.input_cache), args)
        except (ValueError, OSError) as error:
            parser.exit(1, f"Meeting report failed: {error}\n")
        return
    if getattr(args, "output", None) and (getattr(args, "output_dir", None) or getattr(args, "new_run", False)):
        parser.error("--output cannot be combined with --output-dir or --new-run")
    if not args.group:
        parser.error("set --group or TELEGRAM_GROUP for a live Telegram scan")
    try:
        api_id, api_hash = load_credentials()
        from telethon import TelegramClient
        from telethon.errors import FloodWaitError, RPCError
    except ImportError as error:
        parser.exit(2, f"Setup error: {error}\n"
                    "Install dependencies from the repository root with "
                    "python -m pip install -r requirements.txt, or use the existing virtual environment.\n")
    except (ValueError, OSError) as error:
        parser.exit(2, f"Setup error: {error}\n")

    async def main():
        async with TelegramClient(args.session, api_id, api_hash, raise_last_call_error=True) as client:
            entity = await resolve_group(client, args.group)
            if mode == "meetings":
                return await collect_meetings(client, entity, args)
            await collect(client, entity, args, mode)
    try:
        with session_lock(args.session):
            observations = asyncio.run(main())
        if mode == "meetings":
            render_meetings(observations, args)
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.")
    except FloodWaitError as error:
        parser.exit(1, f"Telegram rate limit: retry after {error.seconds} seconds. This run is incomplete.\n")
    except (RPCError, ValueError, OSError) as error:
        parser.exit(1, f"Run failed ({type(error).__name__}): {error}\n")


def run(mode, group=None, *, session=None, defaults=None, legacy_cache_dir=None):
    parser = build_parser(mode, group, session)
    if defaults:
        parser.set_defaults(**defaults)
    args = parser.parse_args()
    if (legacy_cache_dir is not None and args.input_cache is None and not args.refresh
            and args.limit is None and args.cache_dir is None and args.group
            and not any(separator in args.group for separator in ("/", "\\", ":"))):
        legacy_cache = legacy_cache_dir / f"{args.group.replace(' ', '_')}_messages.json"
        if legacy_cache.is_file():
            args.input_cache = legacy_cache
    execute(parser, args, mode)


COMMANDS = {
    "voters": "Count participants in visible polls",
    "polls": "Count polls posted by each sender",
    "messages": "Count messages by sender",
    "reactions": "Count reactions by emoji",
    "reactors": "Count messages reacted to by each visible peer",
    "similarity": "Compare choices on jointly answered polls",
    "sanuli": "Summarize Sanuli poll results",
    "export": "Export visible poll votes",
    "interactive": "Choose poll answers interactively",
    "auto": "Preview or submit a fixed poll answer",
    "meetings": "Summarize candidate meeting opening times",
}


def main():
    parser = argparse.ArgumentParser(prog="telemetrics")
    subcommands = parser.add_subparsers(dest="mode", required=True)
    for mode, description in COMMANDS.items():
        command = subcommands.add_parser(mode, help=description, description=description)
        add_options(command, mode)
        command.set_defaults(command_parser=command)
    args = parser.parse_args()
    execute(args.command_parser, args, args.mode)
