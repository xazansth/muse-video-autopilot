# Troubleshooting

| Error (from a script's JSON or the sheet) | Cause | Fix |
|---|---|---|
| `no key for custom.ai33` / `Muse credential helper failed` | Key not in the Secure Vault, or the connector has a different name | Setup step 2. The connector must be named exactly `custom.ai33` |
| `HTTP 401/403 from api.ai33.pro` | Wrong or revoked AI33 key | Replace the key in the Secure Vault |
| `voice id ... must start with` | Voice ID without its provider prefix | Use the ID exactly as `/v3/voices` returns it, e.g. `elevenlabs_xxx` |
| `AI33 task ... failed: ...insufficient...` | Out of AI33 credits | Top up AI33. The row retries next run |
| `HTTP 429` (retried automatically) | Rate limit | Nothing to do. If it repeats, lower `max_videos_per_run` |
| `script_check: N words, needs A-B` | Script length is off target | The skill rewrites it. For a user's own script, the length isn't checked |
| `plan_check: scene texts cover only X%` | plan.json skipped or reworded script lines | Rebuild the scenes from script.txt word for word |
| `fetch: N shots found nothing` | Queries too abstract, or no stock keys | Rewrite those queries to name visible things, or add Pexels/Pixabay keys |
| `fetch_needs_muse` | Row asks for Muse-made visuals | Make the files listed in needs_muse.json, then run fetch again |
| `render_shot: ffmpeg failed` | A broken media file | Delete that shot's media file and run fetch again |
| `render: shot frames != voice frames` | Timeline out of date after the audio changed | Run `plan.py timeline` again |
| `render_qc: black picture` | A dark or blank source | Replace that shot (pipeline.md review) |
| `render_qc: length ... vs voice` | Interrupted mux | Delete `out/` and `render/video_noaudio.mp4`, then run render again |
| `CERTIFICATE_VERIFY_FAILED` | Outdated CA certificates on the machine | `pip install -U certifi` |
| `ffmpeg lacks filters` | Minimal ffmpeg build | Install a full ffmpeg build |
| Run skipped: previous run still working | A run is still going, or one crashed less than 20 h ago | Wait. A stale lock expires after 20 h. To force it, clear `Settings.run_lock` |
| Upload size mismatch | Interrupted upload | Retried automatically, up to 3 times |

## Fields to verify on the first live run
`ai33.py` saves AI33's raw task results in `<job>/state/ai33_*_task.json`. After the first real TTS, check that `voice.mp3` came from the expected field (`metadata.audio_url` or `output_uri`), and see which field holds the transcript. If a name differs, fix `ai33.py` once (in Setup or when the user asks) and note it in references/ai33-api.md.
