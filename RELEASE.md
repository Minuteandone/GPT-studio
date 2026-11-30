# GPT Studio v1.0 🎹

GPT Studio is a programmable offline recording studio for ordinary ChatGPT conversations. Download the chat-kit ZIP, attach it to a Python-enabled chat, and ask it to extract the kit. Python 3.9 or later runs the core using only the standard library.

> Open examples/lily-relay.gstudio. Show me the arrangement, change the second note of the Answer phrase, and return the revised WAV and editable project. Tell me which stems changed.

The kit includes the source, command reference through the CLI, tests, and the original six-track Lily Relay session with its WAV, MIDI, inspection sheet, and animation markers.

- Compose with named pitches, chords, reusable patterns, drum grids, tempo changes, sections and automation.
- Edit synth patches and sampled instruments, route tracks through buses and effects, and export individual stems.
- Reopen a project to revise one note, rename a part, or undo an edit. Compare rendered stems and summarize changed time ranges.
- Inspect piano rolls, arrangements, spectrograms and measured mix levels. Export beat and marker times to synchronize a GPT Paint animation.

Run `python -S cli.py --version` after extraction. Run `python -S -m unittest -v` for the offline checks. The SHA-256 file provided with the release identifies the exact ZIP.

**Compatibility.** This is software version 1.0. The editable project format remains version 1. Numeric vibrato overrides in earlier projects retain their values. Master gain now precedes the master effect chain, so older projects with gain-sensitive master effects can sound different.

**Audio limits.** MIDI approximates instrument choices and omits sample clips and mix effects. WAV captures the rendered mix. The limiter measures sample peaks, the loudness proxy uses RMS, and the basic granular stretch algorithm can smear transients. See README.md for supported formats, render limits and optional packages.
