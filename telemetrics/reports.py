"""Render statistics reports."""

from .report_io import atomic_text_output


def write_report(output, group, provenance, summary, skip_summary, mode, names,
                 counts, sanuli, processed, common, same, min_common):
    with atomic_text_output(output) as result:
        result.write(f"Results for {group}\n{provenance}\n{summary}\nSkipped/failed: {skip_summary}\n\n")
        if mode == "sanuli":
            for user in sorted(sanuli):
                values = sanuli[user]
                correct = sum(count for index, count in values.items() if index < 6)
                mean = f"{sum((index + 1) * count for index, count in values.items() if index < 6) / correct:.2f}" if correct else "N/A"
                result.write(f"{names[user]} ({user}):\n")
                for index in range(7):
                    label = f"{index + 1} guesses" if index < 6 else "Not guessed"
                    result.write(f"  {label}: {values[index]}\n")
                failure_rate = 100 * values[6] / sum(values.values())
                result.write(f"  Failure rate on answered polls: {failure_rate:.2f}%\n")
                result.write(f"  Average guesses on successful attempts: {mean}\n  Not answered: {processed - sum(values.values())}\n\n")
        elif mode == "similarity":
            eligible = [user for user in common if common[user] >= min_common]
            for user in sorted(eligible, key=lambda user: (-same[user] / common[user], -common[user], user)):
                result.write(f"{names[user]} ({user}) -- {100 * same[user] / common[user]:.2f}% ({same[user]}/{common[user]} common polls)\n")
        else:
            for key, count in sorted(counts.items(), key=lambda item: (-item[1], str(item[0]))):
                label = key if mode == "reactions" else f"{names[key]} ({key})"
                result.write(f"{label} -- {count}\n")
