# GPT Studio v1.0 🎹

An offline, programmable stereo music and audio workstation for ordinary ChatGPT conversations. Compose in beats, keep named musical parts editable, and inspect both the score and the rendered sound.

[Download the standalone chat kit](https://github.com/Minuteandone/GPT-studio/raw/refs/heads/main/downloads/GPT-studio-chat-kit.zip) · [First-session guide](AGENTS.md) · [GPT Creative](https://github.com/Minuteandone/GPT-creative)

[Release notes](RELEASE.md) · [GitHub Releases](https://github.com/Minuteandone/GPT-studio/releases)

## Make a melody

Extract the ZIP and run Python from the folder containing studio.py. Python 3.9+ is sufficient. The core and every example run with the standard library.

```python
from studio import Project

p = Project(bpm=112, title="First flight")
p.melody("Lead", "D4 F4 A4:1 -:.5 G4", name="Wingbeat")
p.drums("Feet", "X... ..o. x... ....", kit="kick")
p.save("flight.gstudio")
p.wav("flight.wav")
p.preview("roll.png", "roll")
```

The default step is half a beat. A colon sets duration in quarter-note beats; a dash is a rest and `D4+F4+A4` plays a chord. A one-third-beat step gives eighth-note triplets. Use `p.bar(3)` for the beat at the start of bar three. A meter change starts a new bar. Timing helpers integrate the tempo map.

## Open a session

The chat kit includes **Lily Relay**, a six-track, two-bar pond miniature. An original sampled droplet lands against an arpeggiated mallet-like lead, bass, pad and two percussion tracks. To regenerate the session and its human-facing outputs:

```sh
python -S example.py output
python -S cli.py preview output/lily-relay.gstudio roll.png --kind roll --track Reeds
python -S cli.py wav output/lily-relay.gstudio lead.wav --track Reeds --start 4 --end 8
python -S cli.py midi output/lily-relay.gstudio score.mid
python -S cli.py import-midi score.mid imported.gstudio
python -S cli.py timing output/lily-relay.gstudio sync.json
python -S cli.py inspect output/lily-relay.gstudio report.json
python -S cli.py stems output/lily-relay.gstudio dry-stems --dry
```

[example.py](example.py) composes with a custom instrument, sequences drums, generates and imports a WAV, slices playback using clip offsets, automates pan, routes a delay return, reopens a project and revises a single note. It exports audio, MIDI, stems, six labeled inspection panels and jump markers at 12 fps. The original and revised project are compared by note ID and by actual stem samples.

## Editing vocabulary

| Area | Main operations |
| --- | --- |
| Score | melody, note, pattern, place, progression, drums, variation, edit_note, edit_clip, copy_clip. Place a pattern with repeat, stretch and transpose. Variation supports seeded humanization, quantization, swing and octave shifts in semitones. |
| Musical time | tempo, meter, bar, time, beat, loop, section, marker, arrange_section. Move or copy clips and markers whose starts fall inside a section. |
| Instruments | instrument, instrument_preview, export_asset, import_asset; music.chord, scale, interval and arpeggio. Edit presets, oscillator ratios, amplitudes, pulse width, FM, AM, ring modulation, wavetable, detune, unison, stereo spread, filter and resonance, ADSR, custom gain envelope and modulation routes. |
| Sampling | import_audio, audio_clip, split_audio, join_audio, copy_clip, crossfade, slice_sample. Edit source start/end in seconds, reverse, fades, normalization, stretch, semitones, channel conversion, silence removal and looping. Multiple zones select samples by MIDI pitch; source loop points use seconds. |
| Arrangement | track, mix, duplicate_track, reorder, group_mix, change_instrument. Monophonic and bounded-polyphonic tracks steal the oldest active voice. |
| Mixing | bus, effect, effect_preset, edit_effect, automate, freeze. Use a main bus for a group or post-fader sends for shared returns. Track gain is a linear multiplier. Panning ranges from -1 to +1; sends and track routing feed the master chain. |
| Inspection | events, timing, inspect, stats, preview, inspect_audio.compare. Chart kinds are roll, arrangement, drums, waveform, spectrum, spectrogram, envelope, automation, mixer, stereo and contact. Choose track, beat range, width and height in the Python preview API. |
| Persistence | save, load, undo, redo, batch, transaction. Native projects are versioned ZIPs with JSON state, embedded PCM WAV assets and compressed undo/redo snapshots. Unknown versions fail explicitly. |
| Export | wav, midi, stems, timing, export_audio. WAV writes stereo 16-bit PCM, with an explicit render rate. JSON timing includes bars, beat times, meter and tempo changes, note starts and ends, accents, sections, and named synchronization points. |

## Recipes, assets and automation

```json
{"project":{"bpm":108},"commands":[
  {"op":"track","name":"Voice","instrument":"flute"},
  {"op":"melody","track":"Voice","sequence":"D4:.5 A4:.5 D5:1","name":"Call"},
  {"op":"automate","track":"Voice","parameter":"volume","points":[[0,0.4],[2,0.85]]}
]}
```

Use `python -S cli.py recipe recipe.json song.gstudio`. A recipe can instead specify `"open":"existing.gstudio"`. The batch commits as one undoable edit, including imported assets. All public command-method signatures are available through `cli.py commands`. Track, pattern, clip, instrument and effect names are stable edit targets. Select a note by its pattern-local ID. To revise one occurrence of a repeated phrase, split its placements into individually named clips and assign a variation.

A synth patch is plain JSON-compatible data. Oscillators mix additively; each accepts wave, gain and ratio. An oscillator can add fm/fm_ratio, ring, or am/am_rate. An instrument can include a modulation route such as `{"source":"lfo","target":"pan","rate":2,"depth":0.5}`. Sources are lfo, velocity and envelope. Targets are pitch (semitones), gain, pan and cutoff (relative modulation). Sample zones have asset, root, optional low/high and optional loop boundaries. Instrument and pattern asset exports carry referenced custom patches and source recordings. Presets are listed in instruments.PRESETS; effect recipes are in dsp.EFFECT_PRESETS.

Automate track volume, pan or pitch, or NAME.mix for an inserted effect and NAME.cutoff for EQ or a low-pass, high-pass or band-pass filter. Points are beat/value pairs with linear interpolation and held endpoints. Live pitch curves combine with note slides (bend in semitones) and vibrato. For previewing cheaper renders, change the render rate without editing the project.

## What the outputs mean

- Dry stems are aligned source audio before processing, panning, buses or master gain. Processed stems are isolated track renders through their returns and master chain. Summing processed stems can differ from the mix with nonlinear master effects. An explicit track selection overrides unrelated solo switches; muted tracks remain silent.
- A regional render preserves earlier effects history, then extracts the requested interval. Loop exports contain exactly the named region. Choose musically continuous endpoints for seamless loops. The default complete render adds a half-second tail; request a longer tail for a long release or echo.
- PCM WAV input supports 8/16/24/32-bit integer mono and stereo. The basic granular stretch/pitch shifter overlaps short grains. Percussive transients can smear and sustained tones can flutter. Join consolidates clips to a new 16-bit asset; undo and the original sources remain available.
- Standard MIDI Files use PPQ format 0/1 on import and format 1 with 960 ticks per quarter on export. Notes, velocities, markers, tempo, meter, program approximations and drum mapping travel well. Custom patches, waveform clips, mixer effects, floating-point pitch, detailed pitch curves and audio renders need the native project or WAV. General MIDI program and volume/pan messages apply to a whole channel, so overlapping instrument overrides and continuous automation have limited fidelity.
- Peak, RMS, DC offset, clipped-frame counts and threshold-based silence intervals are sample measurements. FFT band energy, autocorrelation pitch, likely keys and chord labels are estimates. A busy mix can have several plausible interpretations. The loudness proxy is RMS dBFS; it is not integrated LUFS. Mixer views label peak and stereo RMS separately.
- The renderer caches reusable voices and rendered track buffers. The stereo mix uses bounded, full-length float arrays. Ordinary projects are capped at five minutes or eight million stereo frames per render, with additional limits on tracks, events and assets. Selected ranges can still require rendering from time zero. NumPy optionally accelerates final bus summation via `p.render(backend="numpy")`. Optional SoundFile and NumPy support additional local formats, subject to the codecs installed.
- The editable project carries a schema version. Version 1 is the first published Studio format. Keep the matching kit with work that needs bit-for-bit reproduction; math library differences can affect floating-point output across systems.

## Verification

```sh
python -S -m unittest -v
python -S benchmark.py --rate 11025
```

The benchmark measures fresh and cached renders of the actual six-track demo. Optional package checks run in a normal Python environment and skip when the package is unavailable. The v1.0 chat kit includes the independent-review regressions and a session for creative testing.

## First independent review update

The master volume feeds the master effect chain. An active, full-mix limiter in the last slot caps the output samples even when master gain is above unity. Earlier sessions that use gain-sensitive master processing can therefore render differently. This is sample-peak limiting. Human listening and intersample true-peak measurements address different questions.

Tracks and buses share a namespace, with master reserved for the output chain. Effect creation, editing and automation check the controls supported by the chosen processor. A gain effect accepts gain, mix and bypass. Track and bus renames carry routing references, and renaming an effect carries its automation lanes.

Arrangement charts label and divide repeated placements when space permits. Piano rolls include keyboard guides, and spectrograms include a -65 to 0 dB color key. Use `legend=False` or CLI `--no-legend` to hide it. Run `python -S cli.py compare original.gstudio result.json --other revised.gstudio --summary-only --merge-gap .05` for grouped differences. See AGENTS.md for transactional remove and rename examples.
