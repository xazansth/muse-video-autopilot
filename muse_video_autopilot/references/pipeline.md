# Scene plan, footage ranking, review, sound: the details

## plan.json (Muse writes it, `plan.py timeline` checks it)
```json
{"scenes": [
  {"id": 1,
   "text": "In the summer of 1922, a young archaeologist stood before a sealed doorway in the Valley of the Kings.",
   "queries": ["Valley of the Kings Egypt", "Egyptian tomb entrance desert"],
   "pop_text": "1922", "text_type": "year", "pop_sub": "",
   "chapter": "",
   "visual": ""}
]}
```
- `id`: 1, 2, 3 … in order.
- `text`: the script's own words, split into scenes **in order, nothing skipped, nothing reworded** (97% coverage in order is required). Usually 1-2 sentences, at least 1.2 s of speech. Long scenes are split into shots by the style's `max_shot_s`.
- `queries`: 1-4 search phrases, the most specific first, each 2-5 words naming **something visible** (a place, object, person, action, era). Bad: "the secret", "importance". Good: "Tutankhamun gold mask", "Luxor west bank aerial". Follow the style's `planner_hint`. Reuse a query across scenes on the same subject: searches are rate-limited.
- `pop_text` + `text_type`: the on-screen text for this scene. `text_type` decides the animation (the style maps it, e.g. history: year → typed date stamp, name → lower third):
  - `year` / `date`: "1922", "November 4, 1922"
  - `place`: "Luxor, Egypt"
  - `name`: a person; put who they are in `pop_sub` ("British archaeologist")
  - `number`: any figure; it counts up on screen ("5,398 objects", "$4.2 billion")
  - `keyword`: one strong word or phrase
  - `fact`: a short striking claim, shown highlighted
  - `quote`: a real, sourced quote (up to 24 words); `pop_sub` = who said it
  Rules: at most 6 words / 42 characters (quotes: 24 words / 160), on about 1 scene in 3, never two scenes in a row, never the same type three times in a row. Prefer numbers, names, dates and places, because they make the strongest graphics. Leave it empty when `Captions` = `none`.
- `chapter`: optional chapter title (40 characters max) on the first scene of a new part. Use it in videos over 6 minutes, about every 3-5 minutes, at real turns in the story. Not on scene 1 (the intro title covers it).
- `visual`: optional per-scene override (`stock`, `archive`, `ai33_image`, `muse_image`, `muse_video`).

If `plan.py timeline` fails, it says exactly why. Fix plan.json and run it again (max 3 times).

## Footage: candidates → Muse ranks → fetch
When `footage_ranking` = `on`:
1. `fetch_media.py … --mode candidates --per-shot <candidates_per_shot>` gathers up to N candidates per shot (video first when the style wants video), downloads thumbnails only, and writes `candidates.json` and `candidates/sheet_NN.jpg`. Each row of a sheet is one shot: its id and narration on the left, candidates `c1…cN` with VIDEO/PHOTO and source labels.
2. **Look at every sheet** and write `picks.json`:
   ```json
   {"s0001_0": {"pick": "c3", "score": 8, "backup": ["c1"], "why": "Carter at the coffin matches the line"},
    "s0001_1": {"pick": null, "score": 0, "why": "none show Egypt"}}
   ```
   Every shot in `candidates.json` must have an entry. Score each pick 1-10:
   - **9-10:** shows exactly what the line says (the named person, place, object, event)
   - **7-8:** clearly the right subject or era
   - **6:** related and acceptable
   - **≤5:** wrong country, era or person, a watermark or logo burned in, big foreign text, a low-quality or blurry image, gore or nudity. Don't pick it.
   Prefer VIDEO over PHOTO when both fit equally. Avoid picking near-identical images for neighbouring shots.
3. **Round 2 for shots with no good pick** (pick `null` or score below 6). Don't leave them to the fetcher: its automatic search picks blind (live, 5 of 66 blind picks in a 20-minute video showed the wrong thing: a zombie hand, an oden pot, a soap bubble). Write `requery.json` = `{"<shot>": ["<new query>", …]}` with 2-4 **new, more visual** queries per shot: describe what can be filmed (e.g. "hands holding heat pack snow", not "kairo history"), and widen to a related subject when the exact one has no footage. Run `fetch_media.py … --mode candidates --requery requery.json --per-shot <n>`, look at every `candidates/retry_NN.jpg` (new candidates are numbered after the old ones), and update those shots in picks.json. One round 2 only.
4. `fetch_media.py … --mode fetch` downloads the picks (backups if a pick fails) and checks every file. Shots still without a pick are searched automatically and listed in `auto_filled`; the review checks each of them.
When `footage_ranking` = `off`, run only `--mode auto`.

**Other outcomes:**
- `fetch_needs_muse`: make each shot in `needs_muse.json` with Muse's own image/video tools (16:9, at least 1280 px wide, no text or logos, video at least `dur` long), save it at `save_as`, and run fetch again.
- `fetch` with failed shots: up to 15% of shots are filled by repeating a neighbour's picture. Beyond that, rewrite those scenes' queries, rebuild the timeline and fetch again (max 2 times).

## Render flags (from the row and Settings)
`render.py --job <dir> --style <style> --title "<Title>" --music <music.mp3|none> [--music-db <music_volume_db>] --sfx <on|off> --sfx-source <ai33|builtin> --captions <style|none|keywords|kinetic|full> --intro <intro_card> --chapters <chapter_cards>`

The renderer adds, by itself:
- **Transitions**, picked per cut from the style's mix: cut, fade, flash, whip, zoom punch, glitch, light leak, film burn.
- **Camera moves** on stills: push in, pull out, pans, with a blurred fill behind portrait images and clips.
- **Text and cards:** the animated text from plan.json, the intro title card, chapter cards, and captions timed to the voice.
- **Sound effects** timed to the cuts and text.
- **Audio:** the music, ducked under the voice, and the whole mix normalised to -14 LUFS.

## Visual review (after render, before upload)
1. `review_sheet.py --job <dir>`: contact sheets in `review/sheet_NN.jpg` with one frame from the middle of **every** shot (each tile = time + shot id, 16 per sheet; a 20-minute video with 218 shots gives 14 sheets). Shots nobody ranked are labelled **AUTO** in red: check those first. Look at every sheet.
2. Flag only **clear** problems: the wrong subject, a burned-in watermark or logo, dominant foreign text, gore or nudity, a black or blank frame, or on-screen text that is cut off or overlaps other text.
3. For a bad shot: delete `media/<shot>.*` (not the `.prep.jpg` of other shots), and in picks.json choose another candidate (or change the scene's queries and set its pick to null). Run fetch `--mode fetch`, then render again. Only changed shots re-render. One review round, then move on. Log what changed.

## Music
- `ai33`: `ai33.py music --job <dir> --prompt "<style.music.mood_prompt>"`
- `drive_folder`: list the audio files in `music_folder`, pick one at random (not the previous video's if possible), and download it as `<job>/music.mp3`.
- `muse`: Muse's own music tool if it has one → `<job>/music.mp3`. If it has none, use `none` and log it.
- `none`: voice + sound effects only.

## Sound effects
- `sfx_source` = `ai33`: the library `ai33.py sfx-library --work ~/workspace/video-autopilot` is made once (Setup). If it's missing, make it once at the start of a run. Sounds that failed fall back to the built-in ones.
- `builtin`: synthesised sounds, always available, no cost.

## Time on Muse's computer
`selftest.py` measures `render_speed` (seconds of work per second of video, with v2 effects). Estimate per video = minutes × 60 × render_speed + 45 min (footage + ranking). Start a video only if that fits in the time left in this run (24 h − used − 1 h margin).
