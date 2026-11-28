---
name: muse_video_autopilot
description: Turns rows of a Google Sheet (a title, or a title plus a script or a voice-over) into finished 16:9 faceless YouTube videos in Google Drive. It writes the script, voices it with AI33, finds free-licence footage, edits it in a chosen style, and renders with ffmpeg. Runs on a schedule with no questions. Use for "set up video autopilot", "run video autopilot", "process my video sheet", "video autopilot status", or a scheduled run.
---

# Muse Video Autopilot

Sheet row in, finished video in Drive out. **Ask the user nothing during a run.** Every step is checked by a script that ends with one JSON line (`{"ok": true, ...}` or `{"ok": false, "step", "error", "retry"}`). Act on that line only, never on a guess. A failed row is marked with its exact reason and the run moves on to the next row.

`SKILL_DIR` = the folder holding this file (e.g. `~/workspace/custom-skills/muse_video_autopilot`). Run scripts with `python3 $SKILL_DIR/scripts/<name>.py`.
`WORK` = `~/workspace/video-autopilot`. Job folder for a row = `$WORK/jobs/<ID>/`.

Reference files: read them when you reach their step.
- `references/sheet-schema.md`: tabs, columns, statuses, settings
- `references/script-guide.md`: research and writing rules
- `references/pipeline.md`: plan.json format, footage rules, visual review, music, timing
- `references/ai33-api.md`: AI33 endpoints
- `references/troubleshooting.md`: known errors and their fixes

## Modes
| The user says / the trigger is | Mode |
|---|---|
| "set up video autopilot", first use, or no `SHEET_ID` in `$WORK/config.json` | **Setup** |
| a scheduled task, "run video autopilot", "process my video sheet" | **Run** |
| "video autopilot status" | **Status**: read the sheet and report counts per Status, rows in `ERROR`/`FAILED` with their Error, and `last_run`. Change nothing. |
| "redo V0007" | set that row's Status to `REDO`, then do a **Run** |
| "update video autopilot" | **Update**: wait until `Settings.run_lock` is empty. Then clone https://github.com/xazansth/muse-video-autopilot fresh, replace `~/workspace/custom-skills/muse_video_autopilot/` with its `muse_video_autopilot/` folder (local edits are dropped, since fixes belong in the repo), run `python3 -m py_compile` on the scripts and `selftest.py --live`, and report the new commit and the selftest result. The sheet, Vault keys, `$WORK` and schedules are left as they are. |

---

## Setup (once per person; the only mode that may ask questions)

1. **Connectors.** Confirm Google Sheets and Google Drive are connected. If one isn't, stop and tell the user: *Settings → Connectors → Google Sheets / Google Drive → Connect*, then say "set up video autopilot" again.
2. **Keys, in the Secure Vault only, never in the sheet or chat.** Use the custom connector setup flow for each:
   - `custom.ai33`: host `api.ai33.pro`, header `xi-api-key` (**required**)
   - `custom.pexels`: host `api.pexels.com`, header `Authorization` (optional, free at pexels.com/api)
   - `custom.pixabay`: host `pixabay.com`, sent as the query parameter `key` (optional, free at pixabay.com/api/docs)
   Send the user the secure setup link for each one they want. Don't continue until `custom.ai33` exists.
3. **Credential helper check.** Open `/opt/muse/skills/custom-connector-setup/bin/dynamic_credentials.py` and confirm that `add_surrogate_to_request(request, connector, allowed_hosts=[...])` matches how `scripts/creds.py` calls it. If the signature differs, adjust **only** `authorize()` in `creds.py`, then run `python3 -m py_compile $SKILL_DIR/scripts/*.py`.
4. **Selftest.** `python3 $SKILL_DIR/scripts/selftest.py --live`. Every required check must be ok. Fix what it names (troubleshooting.md), then run it again. Keep `render_speed`.
5. **Drive.** Create the folder `Muse Video Autopilot` with the subfolders `Output` and `Music` (skip any that already exist; search first).
6. **Sheet.** Create the spreadsheet `Video Autopilot` inside that folder, with the tabs `Videos`, `Settings`, `Styles`, `Log` exactly as in sheet-schema.md:
   - the header rows, frozen, bold
   - `Settings` rows with their defaults, with `output_folder` = the Output folder link, `music_folder` = the Music folder link, `render_speed` from step 4
   - `Styles` rows: one per `styles/*.json` (`name`, `label`, `description`)
   - dropdowns for Style, Visuals, Music and Status
   - one example row in `Videos`: Title `The Discovery of Tutankhamun's Tomb`, Minutes `3`, Status `SKIP` (the user deletes it or sets it to blank to try it)
7. **Voice.** Ask the user for their AI33 voice ID. If they don't know it, list a few from `GET /v3/voices?provider=elevenlabs&language=English&page_size=20` (via `ai33.py`'s `api`, or a one-off Python call with `creds`) and let them pick. Check it with `ai33.py preflight --voice <id>`, then write it to `Settings.voice_id`.
8. **Save** `$WORK/config.json`: `{"sheet_id", "sheet_url", "output_folder_id", "music_folder_id"}`.
9. **Schedule** two tasks in the user's timezone, at 06:00 and 18:00 daily, each with the body:
   `Follow ~/workspace/custom-skills/muse_video_autopilot/SKILL.md in Run mode. Do not ask questions.`
   If tasks with that body already exist, don't add duplicates.
10. **Tell the user:** the sheet link, the Drive folder link, the schedule, and "add a title in the Videos tab, and the next run will make it. Say 'run video autopilot' to start now."

---

## Run (scheduled or on request: no questions)

### R1. Start
- Read `$WORK/config.json`. If it's missing, find the spreadsheet `Video Autopilot` in Drive. If there are 0 or 2+, write nothing and stop with the message "run Setup".
- Read all four tabs. Map columns by header name. If a required header is missing, stop and report it.
- **Lock:** if `Settings.run_lock` is set and less than 20 hours old, log `run skipped: previous run still working (<lock>)` and stop. Otherwise write `run_lock` = `<run id> <ISO time>`. The run id is the start time.
- Validate Settings: `voice_id` has a valid prefix (else every row needing TTS gets `ERROR` "voice_id missing or invalid in Settings"), `default_style` exists in `styles/`, numbers are numbers. Bad values fall back to the defaults in sheet-schema.md, and each fallback is logged.
- `python3 $SKILL_DIR/scripts/selftest.py`: if it fails, log the reason, clear the lock, and stop. Nothing can be rendered.

### R2. Pick rows
Use the status rules in sheet-schema.md. Give every picked row an `ID` if it has none. Order by sheet row. For each row: compute the estimated time (pipeline.md "Time"). Start it only if it fits in the time left in this run and fewer than `max_videos_per_run` rows have been done. Rows that don't fit stay as they are for the next run.

### R3. Per row: work in this order, and update the row at every step
Before each step: set `Status`=`RUNNING`, `Step`=<step>, `Updated At`=now. After each step: one `Log` line. Steps finished earlier for this row are skipped when their outputs exist and are valid (a stopped row resumes).
On `REDO`: delete `$WORK/jobs/<ID>/`, set `Attempts`=0, then start.

1. **inputs**: make the job folder. Resolve: style (row → default), minutes, visuals, music, voice (row → Settings).
   - Script cell: text → `script.txt`. A Docs/Drive link → read the document text → `script.txt`. An unreadable link → `ERROR` "can't open the Script link (share it with this Google account)".
   - Audio cell: download it via Drive → convert with `ffmpeg -i <file> -ac 1 -ar 44100 -b:a 160k voice.mp3` → it must have audio and last over 10 s.
2. **script** (only when there's no Script and no Audio): follow script-guide.md, research included, write `sources.md`, then `script.txt`. Check: `plan.py check-script --job <dir> --minutes <m>`. On failure, fix exactly what it names, up to 3 tries.
   - Script given: clean it per script-guide.md, then `plan.py check-script --job <dir>` (no --minutes).
3. **voice**:
   - Audio given and no script: `ai33.py stt --job <dir>`.
   - No audio: `ai33.py preflight --voice <id>`, then `ai33.py tts --job <dir> --voice <id> --speed <s>`. Long scripts can take a while, so let it poll. It never pays twice for the same task.
4. **plan**: write `plan.json` per pipeline.md (scenes = the script's own words, in order; concrete queries; pop_text rules; `captions`=`none` means no pop_text). Then `plan.py timeline --job <dir> --style <style>`, fixing until ok (max 3).
5. **visuals**: `fetch_media.py --job <dir> --style <style> --visuals <visuals> --ai-images-max <n>`. Handle `fetch_needs_muse` and `fetch` failures as in pipeline.md.
6. **music**: as in pipeline.md. Then pass `--music music.mp3` or `--music none` to render.
7. **render**: `render.py --job <dir> --style <style> --music <...>` (add `--no-text` when `captions`=`none`). It checks its own output (streams, 1920x1080, length = voice ±1 s, no black >2 s). It resumes if stopped.
8. **review**: the visual review in pipeline.md, one round.
9. **upload**: in `output_folder`, create (or reuse) the folder `<ID> - <Title>` (strip `/\:*?"<>|`). Upload `out/video.mp4` (resumable), `script.txt`, `voice.mp3`, `CREDITS.md`, and `description.txt` (2-3 sentence summary of the video + a blank line + the content of CREDITS.md). Then read each uploaded file's metadata: the size must equal the local size. Retry an upload up to 3 times.
10. **done**: `Status`=`DONE`, `Step`=``, `Error`=``, `Video Link`, `Folder Link`, `Script File`, `Duration` (mm:ss), `Updated At`. Then delete `media/` and `render/` in the job folder (keep the rest for 7 days).

### R4. On a failed step
- Write `Status`=`ERROR`, `Step`=<step>, `Error`=<the script's `error`, or your own exact reason>, `Attempts`+=1, `Updated At`, plus a Log line.
- If `Attempts` ≥ 3: `Status`=`FAILED`.
- If the error says `retry: false` and it's an input problem (bad link, unknown style, script too short for its own content), go straight to `FAILED`. A person must fix the input and set `REDO`.
- If the error is account-wide (AI33 auth or credits gone, Drive quota full, connector disconnected), mark this row and stop starting new rows. Note it in `last_run`.
- Then continue with the next row.

### R5. End
- `Settings.last_run` = `<ISO time>: <n> done, <n> errors, <n> left for next run`.
- Clear `run_lock`. **Always**, even after an error. Do it last, in the same way whatever happened.
- If anything is `ERROR`/`FAILED`, or credits are low (AI33 under 20% of what this run used), send the user one short message with the row IDs and reasons. Otherwise send no message.

## Hard rules
- No questions during Run. Decide by these rules, and when unsure, choose the safer option and log why.
- Never put a key in the sheet, a file, a log or a message. Keys live only in the Secure Vault.
- Facts in written scripts come only from sources saved in `sources.md`.
- Footage comes only from the sources in `fetch_media.py`, or is AI-generated as the row asks. Never download from YouTube or other sites whose terms forbid it. Keep `CREDITS.md` with every video.
- Never delete anything in Drive. Never touch rows that are `DONE`, `FAILED` or `SKIP`.
- Never edit the styles or scripts during a Run. Changes to the skill happen only in Setup or when the user asks.
