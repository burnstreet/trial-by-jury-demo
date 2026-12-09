# trial-by-jury-demo

Demo production for [musical-practice](https://github.com/burnstreet/musical-practice): *Trial by Jury* (Gilbert & Sullivan, 1875). Content repo of a production.

## Sources and licenses

| What | Source | License |
|---|---|---|
| Libretto (W. S. Gilbert) and music (A. Sullivan), 1875 | [IMSLP](https://imslp.org/wiki/Trial_by_Jury_(Sullivan%2C_Arthur)) | public domain |
| Vocal score, typeset by Paul Howarth | [Gilbert & Sullivan Archive](https://gsarchive.net/trial/html/index.html) | CC BY-SA 4.0 |
| Karaoke MIDI (one track per voice, lyrics with role tags), sequenced by Paul Howarth | [Gilbert & Sullivan Archive](https://gsarchive.net/trial/webopera/operhome.html) | CC BY-SA 4.0 |
| Recording, D'Oyly Carte Opera Company, Isidore Godfrey, 1949, transfer by F. Reeder | [archive.org](https://archive.org/details/GILBERTSULLIVANTrialByJury1949-NEWTRANSFER) | CC BY-NC-SA 3.0 |

`./fetch.ps1` downloads recording, score PDFs and karaoke MIDI into `sources/` (untracked: the archive asks not to mirror its PDFs). Anything derived from them keeps their license: from the score CC BY-SA 4.0, from the recording CC BY-NC-SA 3.0, so the demo is non-commercial. The demo's pack password is public: `trial`.

## Build

Run in this repo's root, with the engine's venv (`../musical-practice/tools/.venv/Scripts/python.exe`, here `py`):

1. `./fetch.ps1`: recording, score PDFs and karaoke MIDI into `sources/`.
2. Demucs, about an hour on the CPU (after a new run delete `work/full_*.wav` and `work/*_chroma.npy`, the caches of step 3): `py -m demucs -n htdemucs --two-stems vocals -o work/demucs sources/audio/Musik/*.mp3`
3. `py scripts/build.py [NN ...]`: per MIDI number (`01`, `01a`, `02` … `14`) score, lyrics and roles from the MIDI (its text is one voice's; `sources/lyrics_fix.json` holds the other voices' words where they differ, read from the vocal score), timing from the recording (chroma DTW), writes `web/data/NN.json`, `NN_mix.mp3`, `NN_vocals.mp3`, `NN_no_vocals.mp3` and the songs of `sources/config.json`.
4. `py scripts/script.py`: `web/data/script.json`, the lyrics as spoken lines per role (choir lines: `chorus`).
5. `./mp.ps1 tool script_render`: speech per line with local XTTS-v2 (needs `./mp.ps1 setup -Tts` in the engine).

Roles: the soloists, and the choir as soprano, alto, tenor and bass (a "Women" or "Men" staff sings in both of its voices). Men's parts are written an octave above their sound.

## Publishing

A push to `main` runs `.github/workflows/deploy.yml`: it builds the engine at `engine.ref` with this production, packs `web/data/` with the public password and `salt`, and force-pushes the site to this repo's `gh-pages` branch (enable Pages on that branch once).

## Commands

`./mp.ps1 <command>` forwards to `../musical-practice/mp.ps1 -Content <this repo>`, same as the other productions.
