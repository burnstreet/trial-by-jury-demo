"""Build web/data/script.json from the karaoke lyrics: one scene per number (its song cue, then its text line by
line), a line per lyric line, spoken by the role of its [Role] tag; choir tags speak as chorus.

Run after scripts/build.py (needs the songs in sources/config.json), engine venv, this repo's root:
    python scripts/script.py
Then render the speech locally: ./mp.ps1 tool script_render
"""

import json
from pathlib import Path

from build import SOLO, Score

ROOT = Path.cwd()


def lines(score):
    """(role, text) per lyric line in sung order; a tag change inside a line starts a new one."""
    events = sorted(
        [(t, 1, s) for t, s in score.lyrics.items()] + [(t, 0, g) for t, g in score.tags] + [(t, 2, None) for t in score.breaks]
    )
    out, role, pending, words = [], "chorus", None, []

    def flush():
        text = " ".join(words).replace("- ", "").strip()
        if text and (not out or out[-1] != (role, text)):  # sung repeats are spoken once
            out.append((role, text))
        words.clear()

    for _, kind, value in events:
        if kind == 0:  # a tag inside a word ("Hosan-" [tag] "na") takes over after the word
            pending = SOLO.get(value, "chorus")
            if words and words[-1].endswith("-"):
                continue
        elif kind == 1:
            words.append(value)
            if not pending or value.endswith("-"):
                continue
        else:
            flush()
            continue
        if pending != role:
            flush()
            role = pending
        pending = None
    flush()
    return out


def main():
    cfg = json.loads((ROOT / "sources" / "config.json").read_text(encoding="utf-8"))
    scenes = []
    for n, song in enumerate(cfg["songs"], 1):
        score = Score(ROOT / "sources" / "midi" / f"tbj{song['id']}.kar")
        items = [{"id": f"c{song['id']}", "type": "song", "songId": song["id"]}]
        items += [{"id": f"l{song['id']}-{k}", "type": "line", "role": r, "text": t} for k, (r, t) in enumerate(lines(score), 1)]
        scenes.append({"id": f"s{n}", "title": song["title"], "items": items})
    out = ROOT / "web" / "data" / "script.json"
    out.write_text(json.dumps({"scenes": scenes}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{out}: {len(scenes)} scenes, {sum(len(s['items']) - 1 for s in scenes)} lines")


if __name__ == "__main__":
    main()
