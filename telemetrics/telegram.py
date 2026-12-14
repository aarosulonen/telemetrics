"""Telegram pagination, chat discovery, and peer names."""
import logging

from .votes import VoteAccumulator, peer_id

LOG = logging.getLogger(__name__)


async def message_pages(client, entity, message_id, request_factory):
    offset = ""
    seen = {offset}
    while True:
        page = await client(request_factory(peer=entity, id=message_id, limit=50, offset=offset))
        yield page
        next_offset = page.next_offset
        if not next_offset:
            return
        if next_offset in seen:
            raise ValueError(f"Repeated pagination offset for message {message_id}.")
        seen.add(next_offset)
        offset = next_offset


def cache_page_names(page, names):
    if names is None:
        return
    from telethon.utils import get_peer_id
    for entity in (*getattr(page, "users", ()), *getattr(page, "chats", ())):
        ident = get_peer_id(entity)
        names[ident] = entity_name(entity, ident)


async def fetch_poll_votes(client, entity, message, request_factory=None, *, names=None):
    if request_factory is None:
        from telethon import functions
        request_factory = functions.messages.GetPollVotesRequest
    parsed = VoteAccumulator(message.poll.poll)
    async for page in message_pages(client, entity, message.id, request_factory):
        parsed.add(page.votes)
        cache_page_names(page, names)
    return dict(parsed.answers)


async def fetch_reactors(client, entity, message, *, names=None):
    """Return unique visible reacting peers for one message."""
    from telethon import functions

    peers = set()
    request = functions.messages.GetMessageReactionsListRequest
    async for page in message_pages(client, entity, message.id, request):
        peers.update(peer_id(record.peer_id) for record in page.reactions)
        cache_page_names(page, names)
    return peers


async def resolve_group(client, group):
    try:
        target = int(group)
    except ValueError:
        if group.startswith("@") or group.startswith(("https://", "t.me/")):
            return await client.get_entity(group)
        matches = [dialog.entity async for dialog in client.iter_dialogs() if dialog.name == group]
        if len(matches) != 1:
            raise ValueError(f"Found {len(matches)} chats named {group!r}; use a numeric chat ID or @username.")
        return matches[0]
    return await client.get_entity(target)


def entity_name(entity, fallback):
    username = getattr(entity, "username", None)
    name = " ".join(filter(None, (getattr(entity, "first_name", None), getattr(entity, "last_name", None))))
    return username or name or getattr(entity, "title", None) or str(fallback)


async def resolve_names(client, ids):
    from telethon.errors import FloodWaitError, RPCError
    names = {}
    for ident in sorted(ids):
        try:
            names[ident] = entity_name(await client.get_entity(ident), ident)
        except FloodWaitError:
            raise
        except (RPCError, ValueError) as error:
            LOG.warning("Cannot resolve peer %s (%s); using ID.", ident, type(error).__name__)
            names[ident] = str(ident)
    return names
