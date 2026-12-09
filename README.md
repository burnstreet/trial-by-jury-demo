# trial-by-jury-demo

Demo production for [musical-practice](https://github.com/burnstreet/musical-practice): *Trial by Jury* (Gilbert & Sullivan, 1875). Content repo of a production.

## Sources and licenses

| What | Source | License |
|---|---|---|
| Libretto (W. S. Gilbert) and music (A. Sullivan), 1875 | [IMSLP](https://imslp.org/wiki/Trial_by_Jury_(Sullivan%2C_Arthur)) | public domain |
| Vocal score, typeset by Paul Howarth | [Gilbert & Sullivan Archive](https://gsarchive.net/trial/html/index.html) | CC BY-SA 4.0 |
| Recording, D'Oyly Carte Opera Company, Isidore Godfrey, 1949, transfer by F. Reeder | [archive.org](https://archive.org/details/GILBERTSULLIVANTrialByJury1949-NEWTRANSFER) | CC BY-NC-SA 3.0 |

`./fetch.ps1` downloads recording and score PDFs into `sources/` (untracked: the archive asks not to mirror its PDFs). Anything derived from them keeps their license: from the score CC BY-SA 4.0, from the recording CC BY-NC-SA 3.0, so the demo is non-commercial. The demo's pack password is public: `trial`.

## Status

Songs are added following the engine's `docs/pipeline.md`

## Commands

`./mp.ps1 <command>` forwards to `../musical-practice/mp.ps1 -Content <this repo>`, same as the other productions.
