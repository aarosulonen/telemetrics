"""Compatibility imports for the original scripts and Python callers."""

from telemetrics.cli import build_parser, positive_int, run
from telemetrics.config import ROOT, load_credentials
from telemetrics.statistics import add_reactions, collect
from telemetrics.telegram import entity_name, fetch_poll_votes, resolve_group, resolve_names
from telemetrics.votes import parse_votes, peer_id
from telemetrics.voting import answer_poll, display_text
