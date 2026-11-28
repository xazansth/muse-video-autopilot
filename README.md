# Muse Video Autopilot

A skill for [Muse](https://muse.ai) that turns a Google Sheet into finished YouTube videos.

Add a row with a **title**, or a title plus your **script** or your **voice-over**. Twice a day Muse picks up new rows and does the rest:
1. Researches and writes the script (title-only rows)
2. Voices it with **AI33** (your voice ID)
3. Plans scenes and finds free-licence footage (Pexels, Pixabay, Wikimedia Commons, Internet Archive), or AI images/video if you choose
4. Edits it in your chosen style: motion, colour grade, pop-up key words, transitions, music
5. Renders a 1920×1080 video (up to 60 min) and puts it in your Google Drive with the script, voice, credits and a description
6. Writes the link and status back into the sheet

There are no questions during a run. Every step is checked, failures are written into the row with the exact reason and retried on the next run, and the other rows carry on.

## Styles
| Style | Look |
|---|---|
| `history_documentary` | Warm sepia, slow push-ins on archive photos and maps, serif labels |
| `true_crime_mystery` | Dark, cold, desaturated, slow creeping zooms, red typewriter labels |
| `explainer_facts` | Bright, quick cuts, big yellow keywords centred on screen |
| `business_biography` | Clean neutral grade, steady footage, navy lower-third labels |

Add your own: copy a file in `muse_video_autopilot/styles/`, change it, and give it a new `name`.

## Setup (about 10 minutes, once per person)
1. **Muse → Settings → Connectors:** connect **Google Drive** and **Google Sheets**.
2. Install the skill: send Muse this message:
   > Install the skill from https://github.com/xazansth/muse-video-autopilot (folder `muse_video_autopilot`), then set up video autopilot.
3. Muse asks for your keys through **secure links** (they go into Muse's Secure Vault, never into the sheet):
   - **AI33** API key (required)
   - **Pexels** and **Pixabay** API keys (optional and free; much better stock footage)
4. Give Muse your **AI33 voice ID** (or let it list voices for you to pick).
5. Muse creates the **Video Autopilot** sheet and the Drive folders, runs a self-test, and schedules runs at **06:00 and 18:00**.

Then add titles to the `Videos` tab. To start right away, say **"run video autopilot"**. To see progress, say **"video autopilot status"**. To get the latest version of the skill, say **"update video autopilot"**.

## The sheet (short version)
`Videos`: **Title** (required) · Script · Audio · Style · Minutes · Visuals · Music · Voice ID · then the columns Muse fills: Status, Step, Error, Video Link…
`Settings`: voice, defaults, folders, limits. Full reference: [sheet-schema.md](muse_video_autopilot/references/sheet-schema.md).

To redo a video, set its Status to `REDO`. To skip one, set it to `SKIP`.

## Good to know
- **Render time:** Muse's computer has no GPU, so a 10-minute video takes very roughly 1-3 hours. The self-test measures the real speed, and each run only starts videos that fit in its time.
- **Licences:** footage comes only from free-licence sources. `CREDITS.md` and `description.txt` list the credits to paste into your YouTube description.
- **Costs:** AI33 credits for voice (and for AI images/music if you choose them). Pexels, Pixabay, Wikimedia and Internet Archive are free.

## Repo layout
```
muse_video_autopilot/
  SKILL.md            what Muse follows (Setup / Run / Status)
  skill.yaml
  scripts/            ai33.py, plan.py, fetch_media.py, render.py, selftest.py, common.py, creds.py
  styles/             one JSON per style
  references/         sheet schema, script guide, pipeline rules, AI33 API, troubleshooting
  assets/fonts/       open-licence fonts (OFL / Apache 2.0, licences included)
```

## Licence
MIT. Fonts keep their own licences (in `assets/fonts/`).
