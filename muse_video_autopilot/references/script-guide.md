# Writing the script (title-only rows)

The output is **narration only**: the exact words the voice will say. Nothing else goes in `script.txt`.

## Research first (no invented facts)
1. Search the web for the title. Read at least 3 reliable sources (encyclopaedias, museums, universities, major news outlets, official records). Save them in `<job>/sources.md` as title + URL + 1-2 facts taken from each.
2. Every name, date, number and quote in the script must appear in `sources.md`. If sources disagree, say so in the narration ("estimates range from … to …") or leave the detail out.
3. Never invent quotes, statistics, or dialogue presented as real. For true crime: no speculation presented as fact, no naming of uncharged suspects, and respectful language about victims.
4. If the title rests on a false or unverifiable premise, write the video around what *is* known and say what isn't.

## Length
- Target words = `Minutes` × 150 (±15% is accepted by `plan.py check-script --minutes`).
- For 20+ minutes: write it in parts (outline → sections of about 1,500 words → join), keeping facts consistent with `sources.md`.

## Shape
- **Hook (first 2-3 sentences):** the most surprising true fact or question. No "In this video…", no "Welcome back".
- **Body:** in time order, or as numbered points for explainer and list topics. Each paragraph moves the story forward. Change scene every 1-3 sentences: a new place, person, object or idea, so there is something new to show.
- **Ending:** a payoff or reflection that answers the hook. No "like and subscribe", no calls to action.
- Sentences of 8-25 words, spoken style, active voice. Spell out symbols ("percent", "dollars"). Write years and numbers as they should be read ("nineteen twenty-two" is optional, since the TTS reads "1922" fine).
- Use the `language` setting. Follow `channel_notes` and the row's `Notes`.

## Forbidden in script.txt (`check-script` rejects these)
Headings, `#`, `**bold**`, bullet points, `[stage directions]`, `(music)`/`(pause)`-style directions, speaker labels like `Narrator:`, scene numbers, URLs.

## When the row already has a script
Only clean it: remove headings, labels, directions and links. **Do not change the wording or facts.** If cleaning removed more than 5% of the words, log it.
