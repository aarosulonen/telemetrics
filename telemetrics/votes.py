"""Normalize Telegram poll votes into sets of answer indices."""
from collections import defaultdict


def peer_id(peer):
    """Use Telegram's marked IDs so users and channels cannot collide."""
    if getattr(peer, "user_id", None) is not None:
        return peer.user_id
    if getattr(peer, "channel_id", None) is not None:
        return -(1_000_000_000_000 + peer.channel_id)
    if getattr(peer, "chat_id", None) is not None:
        return -peer.chat_id
    raise ValueError(f"Unsupported peer type: {type(peer).__name__}")


def parse_votes(poll, votes):
    """Return one set of answer indices per voter; option bytes are opaque IDs."""
    parsed = VoteAccumulator(poll)
    parsed.add(votes)
    return dict(parsed.answers)


class VoteAccumulator:
    """Keep normalized choices across pages and validate each incoming batch."""

    def __init__(self, poll):
        self.indices = {answer.option: index for index, answer in enumerate(poll.answers)}
        if len(self.indices) != len(poll.answers):
            raise ValueError("Poll definition contains duplicate answer options.")
        self.multiple = getattr(poll, "multiple_choice", False)
        self.answers = defaultdict(set)

    def add(self, votes):
        for vote in votes:
            options = getattr(vote, "options", None)
            if options is None:
                option = getattr(vote, "option", None)
                if option is None:
                    raise ValueError(f"Vote has no answer options: {type(vote).__name__}")
                options = [option]
            if not options:
                raise ValueError("Vote has no answer options.")
            if any(option not in self.indices for option in options):
                raise ValueError("Vote references an option absent from the poll definition.")
            choices = self.answers[peer_id(vote.peer)]
            choices.update(self.indices[option] for option in options)
            if not self.multiple and len(choices) > 1:
                raise ValueError("Single-choice poll contains multiple answers for a voter.")
