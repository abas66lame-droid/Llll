# CLAUDE.md

## Communication (standing user instruction, always)
- **Reply to the user in Arabic only** (simple, Iraqi-friendly wording), including progress updates, results and errors. Code, commit messages and file names may stay in English.
- Explain step by step in plain language; keep answers short when the user asks for brevity.
- End every reply with the «🛡️ مِرصاد: شريط التقدم» progress bar and a «خطواتنا» next-steps list.
- Never ask for, echo or store secrets in chat or in the repo; credentials go to GitHub secrets or the environment's network secrets.

Two independent Arabic-RTL systems for an Iraqi electronics retailer (~600 display stands, ~300 staff).

## `display-cleaning/` — dust-cleaning compliance app (Firebase)
- Single `index.html`; Firestore + Cloud Functions (`functions/`), rules in `firestore.rules`.
- Deployed automatically to Firebase Hosting on every merge to `main` (`.github/workflows/deploy.yml`, see `SETUP.md`). The deploy also copies `display-guard/haris.html` to `/haris.html` and rewrites `/api/judge` to the `judgeEvent` function.
- Technical notes: `display-cleaning/SUMMARY.md`.

## `display-guard/` — حارس العارضات (camera-based stand monitor)
Read `display-guard/PROJECT_SUMMARY.md` first (history, algorithms, thresholds, field-test lessons, roadmap).
- Edit `src/page.html` and `src/detector.js`, then `python3 build.py` → `haris.html` (single file, no bundler). Commit the rebuilt `haris.html`.
- Tests (from `display-guard/`), all must pass after any detector/engine change:
  - `node tests/unit_detector.js`
  - `python3 tests/make_videos.py` (once; needs numpy, pillow; output in `tests/out/`, git-ignored)
  - `CHROME=/usr/bin/google-chrome python3 tests/run_scenarios.py` (Python playwright; ~20 min, real time)
  - `CHROME=/usr/bin/google-chrome python3 tests/run_bridge.py` (Hikvision bridge end-to-end; needs ffmpeg) and `python3 tests/test_bridge_setup.py` (setup wizard vs `tests/fake_nvr.py`: SADP discovery, ISAPI digest, channels, thumbnails)
  - `CHROME=/usr/bin/google-chrome python3 tests/test_multi_nvr.py` (several recorders with different addresses on one PC; old camera ids kept, per-camera RTSP)
  - `CHROME=/usr/bin/google-chrome python3 tests/test_local_ai.py` (open-source local judge via a fake Ollama; confident AI labels; daily refit with accuracy gate)
  - `python3 tests/test_auto_ai.py` (the local AI sets itself up with no click: Ollama up and no vision model → the bridge pulls the one that fits the PC; already there → nothing; no Ollama → keeps running; the Ollama download resumes after cuts, a corrupted file is never unpacked or run, a full disk downloads nothing; fake Ollama, no browser)
  - `CHROME=/usr/bin/google-chrome python3 tests/test_fleet.py` (fleet learning via storage feature files, fake Supabase; Telegram alert carries the clip)
  - `CHROME=/usr/bin/google-chrome python3 tests/test_conceal_real.py` (real MediaPipe on 10 real clips in `tests/real/`, needs internet, ~9 min: concealment detector sees ≥4/5 thefts, no concealment alarm on 5 normal clips)
  - `CHROME=/usr/bin/google-chrome python3 tests/test_conceal_judge.py` (motion suspicion → 4-frame strip to the judge → alarm only if the judge sees concealment; mocked judge)
  - `python3 tests/test_watchdog.py` (bridge watchdog: reopens the camera wall when it stops beating, survives restart, manual ⏻ stop respected; no camera tabs any more)
  - `python3 tests/test_bridge_stall.py` (bridge never freezes on ffmpeg: stderr flood keeps streaming, a stalled stream is restarted; one quality only: always the main stream, share per camera by camera count, a slow PC gives a warning and never a fallback, old light/sub-stream keys are ignored, the full-size stream runs only while a camera is zoomed; uses `tests/fake_ffmpeg.py`)
  - `CHROME=/usr/bin/google-chrome python3 tests/test_wall_colors.py` (the picker comes first: 9 thumbnails, nothing runs until «ابدأ»; then the camera wall is the only UI: 9 cameras at once, each in a fixed tile running Mirsad itself on its own `k….localhost` address; old browser data migrates through the bridge store and changes reach every tile; red tile, video-only tiles, one alert list for all cameras; «✓ صحيح» from the list → green; zoom pulls the full-size stream; nothing reorders or rebuilds; then two cameras at 1920: the engine analyses at 1280, and a browser that blocks iframe storage still gets settings and zones from the bridge; an old `mirsad.html` is not served; unticking a camera in the picker stops its stream; `?auto=1` continues alone)
  - `CHROME=/usr/bin/google-chrome python3 tests/test_offline.py` (no internet: every request outside 127.0.0.1 is cut; the on-device AI must load from the bridge's `/mp/`; first run downloads `bridge/mp` via `bridge/get_ai.py`)
  - `CHROME=/usr/bin/google-chrome python3 tests/test_video_file.py` («🎞 تجربة بفيديو»: an mp4 plays as a live camera and a take is detected)
  - `CHROME=/usr/bin/google-chrome python3 tests/tg_buttons.py` (two-way Telegram buttons vs a fake Telegram)
  - `CHROME=/usr/bin/google-chrome python3 tests/xcam_alerts.py` (alerts from other camera tabs show in every tab)
  - `CHROME=/usr/bin/google-chrome python3 tests/web_gate.py` (login gate on the company-app link, fake Supabase)
  - `node tests/judge_server.js` (server judge with a fake Claude client) and `node tests/judge_client.js` (page reaction to verdicts, mocked endpoint) — no API cost
  - `CHROME=/usr/bin/google-chrome python3 tests/test_vid.py` (trained video model path: bridge maths with the shipped head, one call per visit with 8 frames, alarm only on high probability; no model file needed)
  - `node tests/learn_sim.js` (self-learning with the real page code in isolated tabs sharing one storage: tabs do not overwrite each other, per-camera caution, cross-validated refit gate rejects noise and never drops confirmed thefts)
- Camera needs HTTPS (or file:// / localhost).
- Hikvision: `bridge/mirsad_bridge.py` (stdlib + ffmpeg) pulls NVR streams and serves MJPEG on 127.0.0.1. One quality only (user decision 2026-12): always the camera's **main stream**, no light option and no automatic fallback; each camera's share follows the number of configured cameras (`tile_profile`: 1-2 cameras = 1920 wide with every camera frame and the engine analyses at 1280; 3-4 = 1920 at 20 fps, engine 1280; more = 1280 at 15 fps, engine 960 — the user runs one or two cameras when the PC is weak), and a zoomed camera gets the full camera size on demand (`/cam/<id>.mjpg?full=1`). **The camera wall `/cameras` is the only user interface** (plus `/setup` for the recorder and the picker `/pick`, which opens first: the user ticks cameras by thumbnail, the choice is saved as `wall` in `cameras.json`, only picked cameras run ffmpeg, and their count sets the share; a program start continues alone with the last choice after 15 s; a legacy config with more than 4 cameras and no `wall` runs none until the user picks). The wall button «⚡ اختبار: مهلة 10 ث» switches the quick test mode (`cfg.test`, grace 10 s) for all cameras through the store; it turns on by itself the first time (user request: more cases to correct), so the lock no longer forces `test: false`. A wall tile shows video only: the frame colour is the signal, and «🔔 التنبيهات» lists all cameras' alerts with ✓/✗ (applied inside the camera's tile via `postMessage` `teach`). The page shown in tiles must carry `<meta name="mirsad-ui">` ≥ `UI_VER`; an older `mirsad.html` next to the exe is ignored in favour of the bundled page (field bug: tiles showed the whole old UI): every camera is a fixed tile holding an iframe of the page in wall mode (`/app?wall=1#cam-<id>`) on its own host `k<hash>.localhost`, because the browser allows only 6 connections per host and runs one process per site (9 streams on one host = 3 dead tiles; reproduced). Browser storage is per host, so settings/zones/learning live in the bridge store (`store.json` next to the program, never commit it; `/store.json`, `/store/wait`, `POST /store`, same-host only) and are mirrored into each tile's `localStorage` with `storage` events; `BroadcastChannel` messages are relayed through the wall. A top-level `/app#cam-<id>` on the bridge redirects to the wall unless `?solo=1` (tests). Only one wall tab runs at a time (newest wins). `bridge/cameras.json` holds NVR credentials: git-ignored, never commit or paste it. `.github/workflows/mirsad-exe.yml` builds a one-file `Mirsad.exe` (bridge + Python + ffmpeg + public haris.html + the video model) that opens the /setup wizard. The optional local judge (Ollama + an open vision model) installs itself: `auto_ai()` runs in the exe at every start (or with `MIRSAD_AUTO_AI=1`), starts Ollama or downloads it (the official standalone `ollama-windows-amd64.zip`, resumable, CRC-checked while unpacking into `ollama/` next to the program; never the installer, whose truncated download showed a «setup files are corrupted» dialog in the field), pulls `pick_model(vram)`, retries every 10 minutes without internet, and the wall shows «🧠» progress; `auto_ai: false` in `cameras.json` turns it off. The on-device AI (MediaPipe library + 5 models, 57 MB, `bridge/mp/`, git-ignored) is fetched by `bridge/get_ai.py`, checked against the pinned hashes in `bridge/ai_ref.json`, bundled into the exe and served at `/mp/`, so Mirsad runs with no internet (Telegram, cloud sync and the cloud judge still need it). The video model (`mirsad_video.onnx`, 128 MB, git-ignored) is rebuilt by `bridge/make_vid_model.py` from the pinned public source and must match `bridge/vid_ref.json`; the user never copies a second file.

### Hard rules
- No manual product entry; detection is change-based, the baseline rebases per zone after every decision.
- No per-frame cloud AI calls (cost). The on-device engine (JS math + optional MediaPipe) is the 24/7 trigger. Per-event cloud judging is allowed (user-approved): `functions/judge.js` (`judgeEvent`, Claude Opus 5.5 default) behind `GUARD_KEY`; the page degrades gracefully without it.
- Removal ≠ alarm: pending → returned / sold / cleaning-extended → incident after grace (night = immediate).
- Never rebase the whole frame for exposure/white-balance changes alone.
- Every new field bug: reproduce as a y4m scenario in `make_videos.py` + `run_scenarios.py` first, then fix.

## `archive/`
- `nvr-python/`: Hikvision ISAPI version, older detector, shelved (also supplies `demo.py` for the `live` test video).
- `shelf-prototype/`: first prototype, reference only.
