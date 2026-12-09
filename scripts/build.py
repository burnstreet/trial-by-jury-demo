"""Build web/data/NN.json, NN_mix.mp3, NN_vocals.mp3, NN_no_vocals.mp3 and the songs of sources/config.json.

Score, lyrics and roles come from the karaoke MIDI (sources/midi/tbjNN.kar), timing from the recording: each MIDI
number is aligned by chroma DTW to its recording tracks (TRACKS) and its notes are moved onto the recording's time
axis. The mix is the sum of the two Demucs stems, so mix and backing are sample-aligned. The MIDI has the text of one
voice only; the others walk its syllables (`walk`), and sources/lyrics_fix.json sets what the vocal score prints
where a voice sings other words.

Needs ./fetch.ps1 and Demucs (work/demucs/htdemucs/<track>/{vocals,no_vocals}.wav, see README). Run in this repo's
root with the engine venv: python scripts/build.py [NN ...]
"""

import bisect
import json
import re
import subprocess
import sys
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
from music21 import midi

ROOT = Path.cwd()
WORK = ROOT / "work"
DATA = ROOT / "web" / "data"
SR = 44100  # stems and MP3s
CSR, HOP = 22050, 1024  # chroma: about 46 ms per frame
# recording tracks (1-based, inclusive) of each MIDI number, from the track titles
TRACKS = {
    "01": (1, 1), "01a": (2, 2), "02": (3, 4), "03": (5, 5), "04": (6, 6), "05": (7, 7), "06": (8, 9), "07": (10, 10),
    "08": (11, 11), "09": (12, 12), "10": (13, 13), "11": (14, 14), "12": (15, 15), "13": (16, 17), "14": (18, 18),
}  # fmt: skip

SOLO = {"Judge": "judge", "Plaintiff": "plaintiff", "Defendant": "defendant", "Counsel": "counsel", "Usher": "usher", "Foreman": "foreman"}
CHOIR = {
    "Soprano": ["soprano"], "Sopranos": ["soprano"], "Alto": ["alto"], "Altos": ["alto"],
    "Tenor": ["tenor"], "Tenors": ["tenor"], "Bass": ["bass"], "Basses": ["bass"],
    "Women": ["soprano", "alto"], "Men": ["tenor", "bass"], "Jury": ["tenor", "bass"],
    "Bridesmaids": ["soprano", "alto"], "Bridesamaids": ["soprano", "alto"],  # the misspelling is the 06 staff's name
}  # fmt: skip
# numbers on two 78 rpm sides: the lyric line that opens the second side (from its track title)
SPLITS = {"02": "Oh, I was like that", "06": "Comes the broken flower", "13": "The question, gentlemen"}
# lines pinned to the track second they are sung at (heard), where the DTW drifts: an opening after a long intro,
# a recitative far slower than the MIDI (03 also opens on a held orchestra note the vocals stem keeps)
ANCHORS = {"02": [("When first", 7.6)], "03": [("Silence", 7.2), ("All hail", 33.0)]}
PIANO = {"Right Hand", "Left Hand"}
PROGRAM = {57: "foreman", 67: "judge", 69: "counsel", 70: "usher", 71: "defendant", 73: "plaintiff"}  # instrument per character
INSTRUMENTS = {0, 24}  # piano and guitar played on a voice staff
MEN = {"judge", "defendant", "counsel", "usher", "foreman", "tenor", "bass"}  # written an octave above their sound
LYRIC_COPIES = {"Lyrics", "Staff-1"}  # melody copies that carry the lyrics: lyrics used, notes not
MAJOR = ["Cb", "Gb", "Db", "Ab", "Eb", "Bb", "F", "C", "G", "D", "A", "E", "B", "F#", "C#"]
MINOR = ["Ab", "Eb", "Bb", "F", "C", "G", "D", "A", "E", "B", "F#", "C#", "G#", "D#", "A#"]


def read_midi(path):
    """Tracks as (name, notes [(on, off, pitch, program)], meta [(tick, type, data)]) in ticks, and ticks per quarter."""
    mf = midi.MidiFile()
    mf.open(str(path))
    mf.read()
    mf.close()
    tracks = []
    for t in mf.tracks:
        tick, open_, notes, meta, name, prog = 0, {}, [], [], "", {}
        for e in t.events:
            if isinstance(e, midi.DeltaTime):
                tick += e.time
            elif e.type == midi.ChannelVoiceMessages.NOTE_ON and e.velocity > 0:
                open_[(e.channel, e.pitch)] = (tick, prog.get(e.channel))
            elif e.type == midi.ChannelVoiceMessages.PROGRAM_CHANGE:
                prog[e.channel] = e.data
            elif e.type in (midi.ChannelVoiceMessages.NOTE_OFF, midi.ChannelVoiceMessages.NOTE_ON):
                on, p = open_.pop((e.channel, e.pitch), (None, None))
                if on is not None and tick > on:
                    notes.append((on, tick, e.pitch, p))
            elif e.type == midi.MetaEvents.SEQUENCE_TRACK_NAME:
                name = e.data.decode("latin1").strip()
            elif isinstance(e.type, midi.MetaEvents):
                meta.append((tick, e.type, e.data))
        tracks.append((name, sorted(notes), meta))
    return tracks, mf.ticksPerQuarterNote


class Score:
    """One karaoke MIDI: tempo, meter, key, lyrics and the sung notes with roles."""

    def __init__(self, path):
        self.tracks, self.tpq = read_midi(path)
        meta = sorted(m for _, _, ms in self.tracks for m in ms)
        tempo = [(t, int.from_bytes(d, "big")) for t, k, d in meta if k == midi.MetaEvents.SET_TEMPO] or [(0, 500000)]
        self.tempo = [(0, tempo[0][1])] + [x for x in tempo if x[0] > 0]
        self.meter = [(t, d[0] * 4 / 2 ** d[1]) for t, k, d in meta if k == midi.MetaEvents.TIME_SIGNATURE] or [(0, 4.0)]
        ks = [d for _, k, d in meta if k == midi.MetaEvents.KEY_SIGNATURE]
        sf_, mi = (int.from_bytes(ks[0][:1], "big", signed=True), ks[0][1]) if ks else (0, 0)
        self.key = MINOR[sf_ + 7] + "m" if mi else MAJOR[sf_ + 7]
        src = max(self.tracks, key=lambda t: sum(k == midi.MetaEvents.LYRIC for _, k, _ in t[2]))
        self.lyrics, self.tags, self.breaks = {}, [], []
        for tick, k, d in src[2]:
            if k != midi.MetaEvents.LYRIC:
                continue
            text = d.decode("latin1")
            for tag in re.findall(r"\[([^\]]+)\]", text):
                self.tags.append((tick, tag))
            text = re.sub(r"\[[^\]]*\]", "", text)
            if text.strip() == "" and ("\r" in text or "\n" in text or "/" in text):
                self.breaks.append(tick)
                continue
            if re.search(r"[^\W\d_]", text):
                syl = text.strip()
                self.lyrics[tick] = syl if text.endswith(" ") or syl[-1] in "-,.;:!?" else syl + "-"
        self.title = self.first_line()
        self.bare = {on for on, *_ in src[1]} - self.lyrics.keys()  # lyric voice notes without a syllable
        self.tracks = [t for t in self.tracks if t is not src or t[0] not in LYRIC_COPIES]  # its notes double a voice

    def first_line(self):
        ticks = sorted(self.lyrics)
        end = next((b for b in self.breaks if b > ticks[0]), ticks[-1] + 1)
        # a line break shares the tick of its last syllable
        line = " ".join(self.lyrics[t] for t in ticks if t <= end).replace("- ", "")
        return line.strip(" ,;:")

    def line_tick(self, prefix):
        """Tick of the first syllable of the lyric line that starts with `prefix` (letters compared only)."""

        def letters(s):
            return re.sub(r"[^a-z]", "", s.lower())

        ticks = sorted(self.lyrics)
        starts = [ticks[0]] + [next(t for t in ticks if t > b) for b in self.breaks if b < ticks[-1]]
        for s in starts:
            text = letters("".join(self.lyrics[t] for t in ticks if t >= s)[: len(prefix) * 2])
            if text.startswith(letters(prefix)):
                return s
        sys.exit(f"no lyric line starts with {prefix!r}")

    def seconds(self, tick):
        s, prev_t, prev_us = 0.0, 0, self.tempo[0][1]
        for t, us in self.tempo[1:]:
            if t >= tick:
                break
            s += (t - prev_t) * prev_us / 1e6 / self.tpq
            prev_t, prev_us = t, us
        return s + (tick - prev_t) * prev_us / 1e6 / self.tpq

    def bar_beat(self, tick):
        """(bar index, quarters from the bar start), bars counted from 0 across meter changes."""
        bar, t0, q = 0, 0, self.meter[0][1]
        for t, nq in self.meter[1:] + [(10**12, 0)]:
            if tick < t:
                break
            bar += round((t - t0) / self.tpq / q)
            t0, q = t, nq
        quarters = (tick - t0) / self.tpq
        return bar + int(quarters // q + 1e-6), round(quarters % q, 3) % q

    def sung(self):
        """(on, off, pitch, role) of every sung note. The program names the singer; a choir staff splits its chords
        top-down onto its roles. The 01a melody copy (Vocal) gives only its solo lines: its chorus is on Women and Men.
        """
        groups = {}
        for name, notes, _ in self.tracks:
            if name in PIANO:
                continue
            for on, off, pitch, prog in notes:
                tag = next((g for t, g in reversed(self.tags) if t <= on), None)
                if prog in INSTRUMENTS:
                    roles = []
                elif name == "Vocal":
                    roles = [SOLO[tag]] if tag in SOLO else []
                elif prog in PROGRAM:
                    roles = [PROGRAM[prog]]
                else:
                    roles = CHOIR.get(name) or CHOIR.get(tag, [])
                if roles:
                    groups.setdefault((name, on, tuple(roles)), []).append((on, off, pitch))
        out = []
        for (_, _, roles), group in groups.items():
            group.sort(key=lambda n: -n[2])
            picks = [group[0]] * len(roles) if len(group) == 1 else [group[0], group[-1]][: len(roles)]
            out += [(*n, r) for n, r in zip(picks, roles)]
        return sorted(out)

    def voice_lyrics(self, sung):
        """{(on, role): syllable, "" for a melisma}. The lyric track holds one voice's text; every role walks that
        syllable sequence in order, near its own time (a canon runs ahead).
        """
        ticks = sorted(self.lyrics)
        out = {}
        for role in {r for *_, r in sung}:
            notes = [(on, off) for on, off, _, r in sung if r == role]
            for (on, _), j in zip(notes, walk(notes, ticks, self.bare, self.tpq)):
                out[on, role] = "" if j is None else self.lyrics[ticks[j]]
        return out

    def chroma(self, n_frames):
        """Piano-roll chroma of all played notes, on the chroma frame grid in MIDI seconds."""
        c = np.zeros((12, n_frames))
        fr = CSR / HOP
        for _, notes, _ in self.tracks:
            for on, off, p, _ in notes:
                a, b = int(self.seconds(on) * fr), int(self.seconds(off) * fr) + 1
                c[p % 12, a:b] += np.linspace(1.0, 0.5, max(b - a, 1))[: max(0, min(b, n_frames) - a)]
        return c

    def end_tick(self):
        return max(n[1] for _, notes, _ in self.tracks for n in notes)


def walk(notes, ticks, bare, tpq, win=8, w=0.25, skip=2.0, mel=5.0, mel_src=0.3):
    """Syllable index per note (None: melisma) by dynamic programming over (note, syllable). A note takes a syllable
    for `w` per quarter of distance; words left out while the voice sings cost `skip` each, after a rest
    nothing; a melisma costs `mel_src` where the lyric voice also starts a note without a syllable (`bare`), else
    `mel`.
    """
    best = {(-1, True): (0.0, None)}  # (syllable, melisma) -> (cost, previous state); -1: no syllable yet
    trail = []
    for i, (on, off) in enumerate(notes):
        rest = i == 0 or on - notes[i - 1][1] >= tpq
        holds = on in bare
        lo, hi = bisect.bisect_left(ticks, on - win * tpq), bisect.bisect_right(ticks, on + win * tpq)
        nxt = {}
        for (j0, m0), (c0, _) in best.items():
            for key, c in [((j0, True), c0 + (mel_src if holds else mel))] + [
                ((j, False), c0 + w * abs(ticks[j] - on) / tpq + (0 if rest else skip * (j - j0 - 1)))
                for j in range(max(lo, j0 + 1), hi)
            ]:
                if c < nxt.get(key, (np.inf,))[0]:
                    nxt[key] = (c, (j0, m0))
        trail.append(nxt)
        best = nxt
    key = min(best, key=lambda k: best[k][0])
    out = []
    for states in reversed(trail):
        out.append(None if key[1] else key[0])
        key = states[key][1]
    return out[::-1]


def norm(c):
    return c / (np.linalg.norm(c, axis=0, keepdims=True) + 1e-6)


def stems():
    """Whole recording as mono vocals and backing at SR, and each track's start second, cached in work/."""
    out = [WORK / "full_vocals.wav", WORK / "full_no_vocals.wav"]
    dirs = sorted((WORK / "demucs" / "htdemucs").iterdir())
    if not all(p.exists() for p in out):
        for i, s in enumerate(["vocals", "no_vocals"]):
            parts = [librosa.load(d / f"{s}.wav", sr=SR, mono=True)[0] for d in dirs]
            sf.write(out[i], np.concatenate(parts), SR)
    starts = np.cumsum([0] + [sf.info(d / "vocals.wav").duration for d in dirs])
    return [sf.read(p, dtype="float32")[0] for p in out], starts


def chroma_of(y, name):
    p = WORK / f"{name}_chroma.npy"
    if not p.exists():
        np.save(p, norm(librosa.feature.chroma_cqt(y=librosa.resample(y, orig_sr=SR, target_sr=CSR), sr=CSR, hop_length=HOP)))
    return np.load(p)


def align(score, rec, parts):
    """Score seconds -> recording seconds: per part (score seconds s0..s1, recording seconds a..b) a subsequence DTW.

    Each score part is first stretched to 90 % of its window, so the free ends can take intro, outro and the gap
    between two 78 rpm sides; local tempo ratios are limited to 1/2..2, so no note collapses to zero length.
    A pinned part keeps its free end but starts on the window's first frame.
    """
    n = int(score.seconds(score.end_tick()) * CSR / HOP) + 1
    mc = score.chroma(n)
    fr = CSR / HOP
    steps = np.array([[1, 1], [1, 2], [2, 1]])
    t_midi, t_rec, costs = [], [], []
    for s0, s1, a, b, pinned in parts:
        lo, hi = int(a * fr), int(b * fr)
        idx = np.linspace(int(s0 * fr), min(n - 1, int(s1 * fr)), int(0.9 * (hi - lo))).round().astype(int)
        cost = 1 - norm(mc[:, idx]).T @ rec[:, lo:hi]
        kw = {"step_sizes_sigma": steps, "weights_add": np.zeros(3), "weights_mul": np.ones(3)}
        d, wp = librosa.sequence.dtw(C=cost, subseq=True, **kw)
        if pinned:  # starts on an anchor: keep the end found, align again from the window's first frame
            d, wp = librosa.sequence.dtw(C=cost[:, : wp[0, 1] + 1], **kw)
        wp = wp[::-1]
        k = np.unique(wp[:, 0])  # [2, 1] steps skip score frames: interpolate over them
        t_rec.append(np.interp(np.arange(len(idx)), k, [wp[wp[:, 0] == i, 1].mean() for i in k]) + lo)
        t_midi.append(idx / fr)
        costs.append(d[-1, wp[-1, 1]] / len(wp))
    return np.concatenate(t_midi), np.maximum.accumulate(np.concatenate(t_rec)) / fr, float(np.mean(costs))


def hit_rate(notes, voc, a):
    """Share of notes whose pitch class is among the two strongest of the vocals stem while they sound."""
    hits = 0
    for n in notes:
        i, j = int((n["start"] + a) * CSR / HOP), int((n["end"] + a) * CSR / HOP) + 1
        hits += n["midi"] % 12 in np.argsort(voc[:, i:j].mean(axis=1))[-2:]
    return hits / len(notes)


def encode(y, dst):
    p = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", "-b:a", "128k", str(dst)],
        input=y.astype("<f4").tobytes(),
    )
    if p.returncode:
        sys.exit(f"ffmpeg failed for {dst}")


def lyric_fixes(score, sung, nid):
    """{(on, role): syllable} from sources/lyrics_fix.json: per song, runs of a role's notes from a bar (1-based,
    the MIDI's count) and beat, with the syllables read in the vocal score ("_": no syllable).
    """
    out = {}
    for f in json.loads((ROOT / "sources" / "lyrics_fix.json").read_text(encoding="utf-8")).get(nid, []):
        ons = [on for on, _, _, r in sung if r == f["role"]]
        i = next((k for k, on in enumerate(ons) if score.bar_beat(on) == (f["bar"] - 1, f["beat"])), None)
        if i is None:
            sys.exit(f"lyrics_fix.json {nid}: no {f['role']} note at bar {f['bar']} beat {f['beat']}")
        out.update({(on, f["role"]): "" if s == "_" else s for on, s in zip(ons[i:], f["text"].split())})
    return out


def build(nid, vocals, backing, starts, rec, voc):
    score = Score(ROOT / "sources" / "midi" / f"tbj{nid}.kar")
    a, b = starts[TRACKS[nid][0] - 1], starts[TRACKS[nid][1]]
    # (score second, recording second, pinned) where the parts meet; a 78 rpm side starts a second before its line
    cuts = [(score.seconds(score.line_tick(line)), a + sec, True) for line, sec in ANCHORS.get(nid, [])]
    if nid in SPLITS:
        cuts.append((score.seconds(score.line_tick(SPLITS[nid])) - 1.0, starts[TRACKS[nid][0]], False))
    edges = [(0, a, False)] + sorted(cuts) + [(10**6, b, False)]
    parts = [(s0, s1, r0, r1, pin) for (s0, r0, pin), (s1, r1, _) in zip(edges, edges[1:])]
    t_midi, t_rec, cost = align(score, rec, parts)
    i, j = int(a * SR), int(b * SR)
    v, nv = vocals[i:j], backing[i:j]
    mix = v + nv
    for y, s in ((mix, "mix"), (v, "vocals"), (nv, "no_vocals")):
        encode(y / max(1.0, np.abs(mix).max()), DATA / f"{nid}_{s}.mp3")

    def at(tick):
        return round(float(np.interp(score.seconds(tick), t_midi, t_rec)) - a, 3)

    breaks = np.array(score.breaks)
    notes = []
    sung = score.sung()
    lyric = score.voice_lyrics(sung) | lyric_fixes(score, sung, nid)
    for on, off, pitch, role in sung:
        pitch += 12 if role in MEN else 0
        bar, beat = score.bar_beat(on)
        notes.append({
            "start": at(on), "end": at(off), "midi": pitch, "name": librosa.midi_to_note(pitch, unicode=False),
            "bar": bar, "beat": beat, "dur": round((off - on) / score.tpq, 3), "lyric": lyric[on, role],
            "section": None, "role": role, "repeat": False,
            "pass": 0, "line": int((breaks < on).sum()),  # by time: all voices share a phrase
        })  # fmt: skip
    lines = sorted({n["line"] for n in notes})
    for n in notes:
        n["phrase"] = lines.index(n.pop("line"))
    notes.sort(key=lambda n: (n["start"], n["role"]))
    # tempo of the recording: quarter notes per minute from the first to the last sung note; bars of the first meter
    q = score.meter[0][1]
    quarters = (sung[-1][0] - sung[0][0]) / score.tpq
    bpm = round(quarters / max(notes[-1]["start"] - notes[0]["start"], 1) * 60, 1)
    song = {
        "id": nid, "title": score.title, "audio": f"{nid}_mix.mp3", "hop_s": 0.01, "pitch": [], "notes": notes,
        "stems": {"mix": f"{nid}_mix.mp3", "vocals": f"{nid}_vocals.mp3", "no_vocals": f"{nid}_no_vocals.mp3"},
    }  # fmt: skip
    (DATA / f"{nid}.json").write_text(json.dumps(song, ensure_ascii=False, indent=1), encoding="utf-8")
    print(
        f"{nid}: {score.title!r} at {a:.1f}-{b:.1f} s, cost {cost:.3f}, hits {hit_rate(notes, voc, a):.0%}, {len(notes)} notes, bpm {bpm}"
    )
    return {
        "id": nid,
        "title": score.title,
        "backing": "demucs",
        "bpm": bpm,
        "beats": round(q, 3),
        "key": score.key,
        "playbackOffsetSec": 0.0,
    }


def main(ids):
    DATA.mkdir(parents=True, exist_ok=True)
    all_ids = sorted(p.stem[3:] for p in (ROOT / "sources" / "midi").glob("tbj*.kar"))
    (vocals, backing), starts = stems()
    rec, voc = chroma_of(vocals + backing, "rec"), chroma_of(vocals, "voc")
    cfg_path = ROOT / "sources" / "config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    songs = {s["id"]: s for s in cfg["songs"]}
    for nid in ids or all_ids:
        songs[nid] = build(nid, vocals, backing, starts, rec, voc)
    cfg["songs"] = [dict(songs[k], number=i + 1) for i, k in enumerate(sorted(songs))]
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1:])
