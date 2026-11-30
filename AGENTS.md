# Making music in a chat

1. Extract the ZIP. Run Python from the directory containing studio.py. No installation is needed. Use `python -S cli.py commands` to see the editable operations and their signatures as JSON.
2. Start with `p = Project(bpm=112, seed=7)`, then `p.melody("Lead","D4 F4 A4:1 -:.5 G4")`. Pitch names follow C4 = MIDI 60. Numbers are MIDI pitches and strings like "220Hz" specify frequencies. Beat zero is the start. A beat is a quarter note, including in compound meters.
3. Render a quick WAV at 8000 or 11025 Hz, save the editable .gstudio and export a piano roll or arrangement PNG. Ask for the user's listening feedback. Treat the audio measurements as observations and estimated keys or pitches as hypotheses.
4. For a revision, inspect `p.events("Lead")`. Pass its pattern and note id to `edit_note`. Every placement of that pattern inherits the edit. For one placement only, create a variation and place the copy separately. Use `with p.transaction():` to group edits into one undo step.
5. Keep user-provided assets in the project using import_audio. A .gstudio file includes the original source audio and edit instructions. Reopen it before delivering a final result. Include the WAV for listening and .gstudio for future edits.
6. For animation timing use `p.timing()["markers"][name]["seconds"]`. Multiply by the target frame rate and round to the nearest frame. GPT Paint is a separate tool.

## A reproducible first session

> Open examples/lily-relay.gstudio, export a WAV, and show its arrangement. Raise the velocity of the second note in the Answer pattern to 0.98. Compare the two renders, report which stems changed, and give me the revised project.

The reference project has six tracks. The Reeds stem should change. Use `inspect_audio.compare(original, revised)` and check the result before claiming that an edit was isolated. Report clipping from the float mix before WAV encoding. Exported PCM is clamped to the signed 16-bit range.

## Revising a session

- Omit note vibrato to inherit the patch. Use `vibrato=0` for a straight note or `edit_note(pattern,id,vibrato=None)` to restore inheritance. Older projects retain their stored numeric note overrides.
- To set a final sample-peak ceiling, append `p.effect("master","limiter",ceiling=.9)` as the last master effect, at full mix. The master fader feeds the master chain.
- Delete a note with `p.remove("note",note_id,owner="Moon call")`; delete a clip with its track as owner. Other removable kinds are track, pattern, effect, automation, section and marker. For effects, the owner is a track, bus or master. Removing an effect also removes its parameter automation. Removing a track leaves reusable patterns intact. Removing a placed pattern requires `cascade=True` and removes its placements. Undo restores the edit as one operation.
- Use `p.rename("pattern","Moon call","Moon answer")` to update all placements. Supported kinds are track, bus, pattern, clip, section, marker, effect, instrument and asset. Supply owner for a clip or effect.
- For a concise audio comparison use `compare(original,revised,merge_gap=.05,exact=False)`. The grouped intervals can include unchanged gaps up to 50 ms. The report includes the original interval count. Use the default exact=True to also see individual runs.
