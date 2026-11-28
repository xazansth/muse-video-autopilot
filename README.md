# Muse Video Autopilot

A skill for [Muse](https://muse.ai) that turns a Google Sheet into finished, professionally edited YouTube videos.

Add a row with a **title**, or a title plus your **script** or your **voice-over**. Twice a day Muse picks up new rows and does the rest:
1. Researches and writes the script (title-only rows)
2. Voices it with **AI33** (your voice ID), with a transcript for timing
3. Plans the edit **scene by scene like a documentary editor**: each scene gets a layout that fits what the narration does, and its own search for each shot. It finds footage from the sources you allow (Pexels, Pixabay, Wikimedia Commons, Internet Archive, NASA, **your own clips**, or AI33 images for gaps), **looks at the candidates and picks the best**, and never uses a clip twice
4. Edits it in your chosen style:
   - scene layouts: full-screen **stats** that count up, **numbered list** cards, **bullet** lists that tick in as they're said, a **framed** picture with a text panel, **split screens** for comparisons, **quote** cards
   - animated text that lands on the exact word being spoken: typed date stamps, lower thirds, counters, highlights
   - an intro title card and chapter cards
   - word-by-word captions
   - transitions: whip, zoom punch, flash, glitch, light leak, film burn, fade
   - camera moves, colour grade, music and sound effects
5. Renders 1920×1080 (up to 60 min) and puts it in Google Drive with the script, voice, credits and a description
6. Writes the link and status back into the sheet

There are no questions during a run. Every step is checked, failures go into the row with the exact reason and are retried on the next run, and the other rows carry on. The skill **updates itself** from this repo: each run installs the newest version, tests it, and rolls back if the test fails.

## Styles
| Style | Look |
|---|---|
| `history_documentary` | Warm sepia, slow push-ins on archive photos and maps, light leaks and film burns, serif titles, typed date stamps, gold lower thirds |
| `true_crime_mystery` | Letterboxed, dark and cold, glitch and flash cuts, typewriter case labels, red evidence stamps, word-by-word captions |
| `explainer_facts` | Bright and fast, video-first, whip pans and zoom punches, big counters and keywords, punchy uppercase captions |
| `business_biography` | Clean and confident, whip and fade cuts, navy lower thirds, counting money figures, timeline date stamps |
| `world_documentary` | Modern cinematic documentary about places and cultures: real video first, cool cinematic grade, flares and whips, bold condensed titles, place stamps, counting stats |

Each style is one JSON file in `muse_video_autopilot/styles/` (grade, motion, transition mix, text system, captions, sound map). Copy one and change it to make a new style. Push it here and every install picks it up on its next run.

## Setup (about 10 minutes, once per person)
1. **Muse → Settings → Connectors:** connect **Google Drive** and **Google Sheets**.
2. Send Muse:
   > Install the skill from https://github.com/xazansth/muse-video-autopilot (folder `muse_video_autopilot`), then set up video autopilot.
3. Muse asks for your keys through **secure links** (they go into Muse's Secure Vault, never into the sheet):
   - **AI33** API key (required)
   - **Pexels** and **Pixabay** API keys (optional and free; much more real video footage)
4. Give Muse your **AI33 voice ID** (or let it list voices for you to pick).
5. Muse creates the **Video Autopilot** sheet and Drive folders, makes the sound-effect library, runs a self-test, and schedules runs at **06:00 and 18:00**.

Then add titles to the `Videos` tab. To start right away, say **"run video autopilot"**. To see progress, say **"video autopilot status"**. To update now, say **"update video autopilot"**.

## The sheet (short version)
`Videos`: **Title** (required) · Script · Audio · Style · Minutes · Visuals · Music · SFX · Captions · Voice ID · Notes · **Sources** (exactly where footage may come from, e.g. `pexels,pixabay,wikimedia,archive,nasa,own` for real footage only, or `own` for only your clips) · **Footage Links** (your own or licensed clips: Drive links or direct file links), then the columns Muse fills: Status, Step, Error, Video Link…
`Dashboard`: what's being made now, its step and time left, the queue, counts, what needs you, recent problems.
`Settings`: voice, defaults for every column, music folder, sound source, intro and chapter cards, footage ranking, limits, auto-update.
The exact definition is [sheet_schema.json](muse_video_autopilot/references/sheet_schema.json), explained in [sheet-schema.md](muse_video_autopilot/references/sheet-schema.md). Older sheets are upgraded automatically: missing columns and settings are added, and nothing of yours is changed.

To redo a video, set its Status to `REDO`. To skip one, set it to `SKIP`.

## Good to know
- **Render time:** Muse's computer has no GPU. The self-test measures the real speed, and each run only starts videos that fit in its time.
- **Licences:** footage comes only from free-licence sources and the clips you give it. It never downloads from YouTube (YouTube's terms forbid it, and reposting other channels' clips is what YouTube's reused-content rules demonetise): to use a clip you own, upload it to Drive and put the link in Footage Links. `CREDITS.md` and `description.txt` list the credits for your YouTube description.
- **Costs:** AI33 credits for voice (and for AI images, music or AI33 sound effects if you choose them). Pexels, Pixabay, Wikimedia, Internet Archive and NASA are free.

## Repo layout
```
muse_video_autopilot/
  SKILL.md            what Muse follows (Setup / Run / Status / Update)
  skill.yaml
  scripts/            ai33.py  plan.py  fetch_media.py  links.py  render.py  gfx.py  fx.py  review_sheet.py  update.py  selftest.py  common.py  creds.py
  styles/             one JSON per style
  references/         sheet schema (json + md), script guide, pipeline rules, AI33 API, troubleshooting
  assets/fonts/       open-licence fonts (OFL / Apache 2.0, licences included)
```

## Licence
MIT. Fonts keep their own licences (in `assets/fonts/`).
