# Scene plan, footage, review: the details

## plan.json (Muse writes it, `plan.py timeline` checks it)
```json
{"scenes": [
  {"id": 1,
   "text": "In the summer of 1922, a young archaeologist stood before a sealed doorway in the Valley of the Kings.",
   "queries": ["Valley of the Kings Egypt", "Egyptian tomb entrance desert"],
   "pop_text": "1922",
   "visual": ""}
]}
```
- `id`: 1, 2, 3 … in order.
- `text`: the script's own words, split into scenes **in order, nothing skipped, nothing reworded** (the check requires 97% coverage in order). Usually 1-2 sentences, at least 1.2 s of speech. Longer scenes are split into shots automatically by the style's `max_shot_s`.
- `queries`: 1-4 search phrases, the most specific first, each 2-5 words naming **something visible**: a place, object, person, action or era. Bad: "the secret", "importance", "1920s newspaper". Good: "Tutankhamun gold mask", "Howard Carter excavation 1922", "Luxor west bank aerial". Follow the style's `planner_hint`. Keep the set of distinct queries to about half the number of scenes or fewer (searches are rate-limited), and reuse a query across scenes on the same subject.
- `pop_text`: optional. At most 6 words / 42 characters: a year, name, place, number or key word. Use it on about 1 scene in 4, never two scenes in a row. Leave it empty when `captions` = `none`.
- `visual`: optional per-scene override (`stock`, `archive`, `ai33_image`, `muse_image`, `muse_video`). Leave it empty to use the row's Visuals.

If `plan.py timeline` fails, it says exactly why (missing words, duplicate ids, a long pop_text, a scene too short). Fix plan.json and run it again, up to 3 times.

## Footage
`fetch_media.py` tries each query on each source in the style's order and checks every download with ffprobe.
- `fetch_needs_muse`: shots with `muse_image`/`muse_video` are listed in `needs_muse.json` (`shot`, `kind`, `dur`, `text`, `queries`, `save_as`). Make each one with Muse's own image/video tools: 16:9, at least 1280 px wide, no text or logos, photorealistic unless the style says otherwise, video at least as long as `dur`. Save it at `save_as` and run fetch again.
- `fetch` with failed shots: up to 15% of shots are filled by repeating a neighbour's picture. Beyond that the step fails with `fetch_failed.json`. Rewrite those scenes' queries (broader, or a different visible subject), run `plan.py timeline` again, then fetch again (it keeps what it already has). Do this at most 2 times.

## Visual review (after render, before upload)
1. Make a contact sheet: `ffmpeg -i out/video.mp4 -vf "fps=1/<N>,scale=480:-2,tile=4x4" -frames:v 1 review.jpg`, where N = duration/16. For videos over 20 min, make one sheet per 20 minutes.
2. Look at every frame. Flag a shot only for a **clear** problem: obviously the wrong subject for the narration (wrong country, era or person), a visible watermark or logo burned in, text in a foreign language that dominates the frame, gore or nudity, or a black/blank frame.
3. For each flagged shot: delete `media/<shot>.*` and its `render/seg_NNNNN.mp4` + `.ok`, change that scene's queries in plan.json, then rerun timeline (it must give the same shots), fetch, and render (render only redoes the missing segments). One review round only, then move on. Note what changed in the Log.

## Music
- `ai33`: `ai33.py music --prompt "<style.music.mood_prompt>"`
- `drive_folder`: list the audio files in `music_folder`, pick one at random (not the same one as the previous video if possible), and download it as `<job>/music.mp3`.
- `muse`: generate an instrumental with Muse's own music tool if it has one, save it as `<job>/music.mp3`. If Muse can't, use `none` and log it.
- `none`: voice only.
Music plays under the voice at the style's `volume_db`, ducks while the voice speaks, and the whole mix is normalised to -14 LUFS.

## Time on Muse's computer
Renders run on about 1.5 CPUs. `selftest.py` measures `render_speed` (seconds of work per second of video) and setup writes it to Settings. Expect very roughly 1-3 hours for a 10-minute video and longer for long ones. Before starting a video, estimate render time = minutes × 60 × render_speed + 30 min for footage. If that won't fit in the time left in this run (24 h minus the time used, minus a 1-hour margin), leave the row for the next run.
