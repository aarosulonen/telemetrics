"""Preview and submit votes."""
import asyncio
import logging

LOG = logging.getLogger(__name__)


def display_text(value):
    return getattr(value, "text", str(value))


async def answer_poll(message, mode, args):
    poll = message.poll.poll
    if getattr(poll, "closed", False):
        return False
    results = getattr(message.poll.results, "results", None) or []
    if any(getattr(result, "chosen", False) for result in results):
        return False
    print(f"\nMessage {message.id}: {display_text(poll.question)}")
    for index, answer in enumerate(poll.answers, 1):
        print(f"  {index}. {display_text(answer.text)}")
    if mode == "auto":
        if args.option > len(poll.answers):
            LOG.warning("Message %s has no option %s; skipped.", message.id, args.option)
            return False
        if not args.vote:
            print(f"Preview: would choose option {args.option}. Use --vote to submit.")
            return False
        selected = [args.option - 1]
    else:
        while True:
            raw = await asyncio.to_thread(input, "Choose answer number(s), comma-separated; Enter skips, q quits: ")
            if raw.strip().lower() == "q":
                raise EOFError
            if not raw.strip():
                return False
            try:
                selected = sorted({int(item.strip()) - 1 for item in raw.split(",")})
                if not selected or any(index < 0 or index >= len(poll.answers) for index in selected):
                    raise ValueError
                if len(selected) > 1 and not getattr(poll, "multiple_choice", False):
                    raise ValueError
                break
            except ValueError:
                print("Enter valid answer numbers; this poll may allow only one answer.")
    await message.click(i=selected if len(selected) > 1 else selected[0])
    print("Vote submitted.")
    return True
