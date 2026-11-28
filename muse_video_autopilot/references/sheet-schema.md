# The control sheet

One Google Sheet controls everything. Setup creates it, with these four tabs. Row 1 of every tab is the header row. Muse finds columns **by header name**, not by position, so a person can reorder columns safely. Renaming a header breaks it.

## Tab `Videos`: one row per video

| Column | Who fills it | Meaning |
|---|---|---|
| `ID` | Muse | `V0001`, `V0002`, … Assigned on first sight and never changed. It names the job folder and the Drive folder. |
| `Title` | **you, required** | The video title. A row with no title is ignored. |
| `Script` | you, optional | The narration: pasted text, or a link to a Google Doc / Drive text file. |
| `Audio` | you, optional | A Drive link to a finished voice-over (mp3, wav or m4a). If set, AI33 is not used. |
| `Style` | you, optional | One of the names in the `Styles` tab. Blank means `default_style`. |
| `Minutes` | you, optional | Target length (1-60) for a script Muse writes. Blank means `default_minutes`. Ignored when Script or Audio is given (the audio decides the length). |
| `Visuals` | you, optional | `mixed` · `stock` · `archive` · `ai33_image` · `muse_image` · `muse_video`. Blank means `default_visuals`. |
| `Music` | you, optional | `none` · `ai33` · `drive_folder` · `muse`. Blank means `default_music`. |
| `Voice ID` | you, optional | AI33 voice for this row only. Blank means `voice_id`. |
| `Status` | Muse (you may set `REDO`/`SKIP`) | blank/`NEW` → `RUNNING` → `DONE`. Also `ERROR`, `FAILED`, `SKIP`, `REDO`. |
| `Step` | Muse | The step running now, or the step that failed. |
| `Attempts` | Muse | How many runs tried this row. |
| `Error` | Muse | The exact reason for `ERROR`/`FAILED`, in plain words. |
| `Script File` | Muse | Link to the final script in Drive. |
| `Video Link` | Muse | Link to the finished `video.mp4`. |
| `Folder Link` | Muse | Link to the row's Drive folder. |
| `Duration` | Muse | Final length, `mm:ss`. |
| `Updated At` | Muse | Last change, ISO time. |
| `Notes` | you | Free notes. Muse reads them as extra instructions for this video (angle, facts to include, things to avoid). |

### The four input cases
| Script | Audio | What happens |
|---|---|---|
| – | – | Muse researches the title and writes the script, then AI33 voices it. |
| ✓ | – | Muse cleans the script (no rewriting of content), then AI33 voices it. |
| – | ✓ | AI33 speech-to-text turns the audio into script.txt, then the audio is used as is. |
| ✓ | ✓ | Both are used as given. |

### Status rules
- **Picked up by a run:** blank, `NEW`, `REDO`, `ERROR` with Attempts < 3, and `RUNNING` with `Updated At` older than 26 hours (a run that died).
- **Never touched:** `DONE`, `FAILED`, `SKIP`, and `RUNNING` updated within 26 hours (another run owns it).
- `REDO`: you set it to make the video again. The job folder is cleared and Attempts reset to 0.
- `ERROR` → `FAILED` after the 3rd failed attempt. Fix the cause, then set `REDO`.

## Tab `Settings`: `Key | Value | Help`
| Key | Default | Meaning |
|---|---|---|
| `voice_id` | **required** | AI33 voice ID with its provider prefix, e.g. `elevenlabs_…`, `minimax_…`, `edge_…` |
| `voice_speed` | `1.0` | 0.5-1.5 |
| `default_style` | `history_documentary` | |
| `default_minutes` | `10` | |
| `default_visuals` | `mixed` | |
| `default_music` | `none` | |
| `music_folder` | | Drive folder link holding your own tracks (for `drive_folder`) |
| `output_folder` | set by setup | Drive folder where every video's folder is created |
| `language` | `English` | Script language |
| `channel_notes` | | Audience, tone and rules for every script (e.g. "calm, no hype, for adults 30+") |
| `max_videos_per_run` | `2` | Upper limit. Muse also stops starting new videos when the time left in the run is too short. |
| `ai_images_max_per_video` | `10` | Spending cap for `ai33_image` |
| `captions` | `keywords` | `keywords` (pop-up key words) or `none` |
| `run_lock` | managed | Set while a run works. Don't edit it. |
| `last_run` | managed | Time and summary of the last run |
| `render_speed` | managed | Seconds of render per second of video, measured by the selftest |

## Tab `Styles`: `Name | Label | Description`
Filled by setup from the skill's `styles/` folder. Its `Name` column is the dropdown source for `Videos.Style`.

## Tab `Log`: `Time | ID | Title | Step | Result | Message`
One line per finished step, error and run summary. Newest rows go at the bottom.

## Dropdowns (data validation, set by setup)
- `Videos.Style` ← `Styles!A2:A`
- `Videos.Visuals`, `Videos.Music`, `Videos.Status` ← the value lists above
