# Telemetrics

Telemetrics is a Python command-line tool that turns Telegram chat history into
reports on messages, reactions, and polls. It can rank poll participation,
measure voting agreement, and export visible votes to CSV for further analysis.
It also extracts candidate meeting opening times from Finnish and English text.

## Try it offline

From the repository root, run the meeting report against
[synthetic messages](examples/meeting_messages.json). This demo requires Python
3.10+ and runs before you install dependencies or configure a Telegram account.

**Linux**

~~~bash
python3 -m telemetrics meetings --input-cache examples/meeting_messages.json --bin-minutes 30 --exclude-hours 6
~~~

**Windows PowerShell**

~~~powershell
py -m telemetrics meetings --input-cache examples/meeting_messages.json --bin-minutes 30 --exclude-hours 6
~~~

~~~text
Candidate meeting opening times (up to one per message)
Included 4 of 5 candidates.
18:00  2
19:00  1
00:30  1
~~~

## Install

Run the following from the repository root with Python 3.10 or later.

**Linux**

~~~bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -c constraints-tested.txt .
telemetrics --help
~~~

**Windows PowerShell**

~~~powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c constraints-tested.txt .
.\.venv\Scripts\telemetrics.exe --help
~~~

## Analyze a Telegram chat

Get your own API ID and hash from [Telegram's API development tools](https://my.telegram.org).
On the first live run, Telethon prompts for your phone number, login code, and
two-step verification password if enabled. Keep credentials, session files,
caches, and reports private. Exports can contain member IDs and names.

Use a chat title, numeric ID, or `@username` as `--group`. When several chats
have the same title, use an ID or username. You can set `TELEGRAM_GROUP` as
a default. `--limit` caps the number of messages scanned. Omitting it scans
all accessible history.

**Linux**

~~~bash
export TELEGRAM_API_ID='YOUR_API_ID'
export TELEGRAM_API_HASH='YOUR_API_HASH'
telemetrics voters --group "Your group" --limit 1000
telemetrics export --group "Your group" --limit 1000 --output results/votes.csv
~~~

**Windows PowerShell**

~~~powershell
$env:TELEGRAM_API_ID = 'YOUR_API_ID'
$env:TELEGRAM_API_HASH = 'YOUR_API_HASH'
.\.venv\Scripts\telemetrics.exe voters --group "Your group" --limit 1000
.\.venv\Scripts\telemetrics.exe export --group "Your group" --limit 1000 --output results/votes.csv
~~~

You can also put the API ID and hash in a local `api.txt`, separated by
whitespace. Set both variables when configuring through the environment.
Existing checkouts can reuse credentials and sessions under `poll_voters/`
when the corresponding files at the root are absent. Pass `--session PATH`
to select a session. Telemetrics locks the session during a live run.

## Command reference

| Command | Output or action |
| --- | --- |
| `messages` | Messages per sender |
| `polls` | Poll messages per sender |
| `voters` | Polls answered per visible voter |
| `similarity` | Exact answer-set agreement across jointly answered polls |
| `export` | One CSV row per visible vote selection |
| `reactions` | Totals by emoji, including custom emoji and paid reactions |
| `reactors` | Messages reacted to by each visible peer, once per message |
| `sanuli` | Guesses, failure rates, and unanswered counts for seven-option Sanuli polls |
| `meetings` | Counts of candidate opening times from chat history or offline JSON |
| `interactive` | Select answers with one-based numbers, Enter to skip, or `q` to quit |
| `auto` | Preview a fixed answer. Add `--vote` to submit to eligible polls |

Use `telemetrics COMMAND --help` for command-specific options. The original
Python launchers still map to the same commands and take `--group` or
`TELEGRAM_GROUP` for live scans.

### Reports and interpretation

- Text reports and CSV exports are saved under `results/` by default. Choose
  `--output PATH`, `--output-dir PATH`, or `--new-run` for a new timestamped
  report directory. File reports are replaced only after a successful write.
  Meeting reports print by default and accept `--output PATH`.
- CSV columns are `chat_id,poll_id,answer_index,user_id,username`. The answer
  index starts at zero. The username column falls back to a display name or ID.
  Interactive answer numbers start at one.
- Telegram exposes voter lists for accessible, non-anonymous polls and may
  require the account to have already voted. Analytics commands only read data.
  Reports summarize skipped lists. Similarity defaults to 20 jointly answered
  polls and reports the sample size alongside the percentage.
- Sanuli treats options 1–6 as successful guess counts and option 7 as failure.
  Choose a chat where seven-option polls follow that convention.
- Meeting counts describe candidate messages. Repeated announcements and planned
  starts can contribute to the totals. Live scans reuse a cache for seven days
  unless you pass `--refresh`. Install with `python -m pip install ".[meetings]"`
  and pass `--plot` for a chart.

## Development

The CLI in `telemetrics/cli.py` dispatches commands. Telegram requests and
pagination live in `telegram.py`, poll validation in `votes.py`, aggregation
in `statistics.py`, and report rendering in `reports.py` and `meetings.py`.
The [CI workflow](.github/workflows/test.yml) installs the package and runs
the offline suite on Linux and Windows.

**Linux**

~~~bash
source .venv/bin/activate
python -m unittest discover -s tests -v
~~~

**Windows PowerShell**

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
~~~
