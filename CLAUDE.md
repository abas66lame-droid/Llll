# CLAUDE.md

## Communication (standing user instruction, always)
- **Reply to the user in Arabic only** (simple, Iraqi-friendly wording), including progress updates, results and errors. Code, commit messages and file names may stay in English.
- Explain step by step in plain language; keep answers short when the user asks for brevity.
- End every reply with the «⚖️ قسطاس: شريط التقدم» progress bar and a «خطواتنا» next-steps list.
- Never ask for, echo or store secrets in chat or in the repo; credentials go to GitHub secrets or the environment's network secrets.

Arabic-RTL systems for an Iraqi electronics retailer (~600 display stands, ~300 staff).

## `display-cleaning/` — dust-cleaning compliance app (Firebase)
- Single `index.html`; Firestore + Cloud Functions (`functions/`), rules in `firestore.rules`.
- Deployed automatically to Firebase Hosting on every merge to `main` (`.github/workflows/deploy.yml`, see `SETUP.md`). The deploy rewrites `/api/judge` to the `judgeEvent` function (it no longer publishes the archived `haris.html`).
- Technical notes: `display-cleaning/SUMMARY.md`.
- Logic review 2026-12-08: offline writes wait 8 s only once, then 400 ms for a minute (`Store._w`, `slowT`; writes are already in the persistent local cache), so a cleaning's 5 writes no longer take ~40 s; a cleaning no longer writes `flaggedAt: 0` (an offline save erased a newer flag; `zoneState` compares `flaggedAt >= lastClean`); the first save of a new month never copies last month's totals; approving/rejecting a proof of an older month updates that month's `sum` (`sumFor`); an inspection merges one item into `insp/{day}` (two inspectors overwrote each other; photo thumbs 240 px so the day stays under 1 MiB); `judgeEvent`'s Claude client `timeout: 100000, maxRetries: 1` (inside the 120 s function limit). **Still open (owner decision, phase 0b)**: totals rewritten from a possibly stale phone copy (sum/staff.life/ops race; needs `increment`/`arrayUnion` and matching rules), the phone clock used for every time, the proof queue listened to company-wide with photos.
- Security (review 2026-12-08): sup/insp/admin accounts and any reset account activate only with a 6-digit one-time code from `resetPin` (hashed in `secrets/{id}.act`, 7 days, 5 tries; plain staff still self-activate); lockouts double (15 min → 16 h); rules read role/active from `staff/{sid}` (not the token); staff cannot write an approved `ref` or delete `sum`/`act`; `judgeEvent` maxInstances 2, its daily cap (`GUARD_DAILY`, 3000) counted in Firestore `judgeUse/<UTC day>` by transaction (memory counter only if Firestore fails; clients have no rule for it). Emulator test: `printf 'SETUP_KEY=test-setup-key\nANTHROPIC_API_KEY=x\nGUARD_KEY=x\n' > functions/.env.local && npx firebase-tools@15.36.0 emulators:exec --only auth,firestore,functions --project demo-dust "node display-cleaning/tests/security.js"` (needs Java; `tests/**` is excluded from hosting).

## `qistas/` — قسطاس (current system, started 2026-12-10 as «ميزان»; renamed «قسطاس» / Qistas the same day at the user's request, everything renamed: page, program `Qistas.exe`, files, firmware hotspot `Qistas-Scale-XXXX`; the UDP probe `MIRSAD_SCALE?` and the board's prefs namespace `mirsad` stay for compatibility; an old `qistas.json`/`qistas_data` next to the program is moved to the new names at start)
User decision 2026-12-10: «نلغي القديم نهائياً ونبدي نسوي نظام html مبدئي يشتغل على الهاتف للتجربة، مربوط الميزان بالكاميرات ومربوطة بالحاسبات، وبالمستقبل للهواتف تجي الإشعارات»; the phone reaches everything **through the shop PC**. Read `qistas/README.md` first.
- `qistas.py` (stdlib + ffmpeg, one program on the shop PC, port 8780 on 0.0.0.0) + `index.html` (mobile-first RTL page: tabs الموازين / التنبيهات / الكاميرات / الإعدادات) + `scale_core.py` (weight logic moved from the old bridge: `Det` events from raw HX711 values, `Rec` 80 s `-c copy` ring per linked camera, `Scales`: discovery «MIRSAD_SCALE?» UDP 47800, calibration by one take, taken/returned/touch/restock/unsure, sale wait (`QISTAS_SALE_WAIT`, default `sale_wait_min` 30) → alert, «✓ انباعت», cashier CSV by hook `code`, Telegram retry every minute for 12 h).
- The weight decides, the camera only records: every take gets a clip (5 s before the hand → 10 s after) + hand and after photos; not sold in time (or after hours: at once) → `notify()` (Telegram now: video, else photo, else text; **phone push notifications go here later**).
- Cameras: Hikvision NVR host/user/password/channel (main stream for clips, sub-stream for snapshots) or a full RTSP URL; `file` (test video) only in `qistas.json` by hand.
- Security: 6-digit PIN generated on first run and printed on the PC screen; `POST /api/login` → HttpOnly SameSite=Strict cookie (stored hashed in `qistas.json`), 5 wrong PINs per IP = 5 min lockout; every POST needs an Origin matching Host; camera passwords and the bot token never go back to the phone; media names whitelisted; clips served with Range (iPhone).
- `qistas.json` (config + secrets) and `qistas_data/` (events, photos, clips, ring) live next to the program and are git-ignored: never commit or paste them.
- Logo (user choice 2026-12-10, concept 3 «عين الميزان»: a balance whose pivot is a teal camera lens, white on #101820): `qistas/assets/` (`mark.svg`, `icon.svg`, `icon-180/192/512.png`, `qistas.ico` for the exe, `qistas-bot.png` for the Telegram bot photo via BotFather); served without login at `/icon.svg`, `/icon-192.png`, `/icon-512.png`, `/apple-touch-icon.png`, `/favicon.ico`, and inlined in the page header.
- Firmware: `qistas/firmware/qistas_scale/qistas_scale.ino` (ESP32 + up to 8 HX711, unchanged protocol), built by `.github/workflows/scale-firmware.yml`; Windows build `.github/workflows/qistas-exe.yml` → artifact «Qistas-windows» (smoke test: page served, API 401 without PIN).
- «🧪 وضع التجربة» (user request 2026-12-10 «اريد اجربه على الهاتف واريده جاهز»): `demo.py` = a pretend scale inside the program speaking the real protocol + a generated test video camera; on from the phone (settings, or the empty scales screen), «شيل علبة» buttons, sale wait 60 s; `demo: true` in `qistas.json` keeps it after restart; off removes its scale and camera. Without Telegram configured an alert shows on the phone only (`tg: off`, no retries). `tools/make_web_demo.py` builds the no-PC online demo (same `index.html` + `tools/web_demo_mock.js` faking `/api/*` in the browser; published as a private artifact). The page uses its own `ask()` dialog, never `prompt`/`confirm`.
- Test (must pass after any change): `cd qistas/tests && CHROME=/usr/bin/google-chrome python3 test_qistas.py` (fake scale + file camera + fake Telegram, ~2 min; without CHROME it skips the phone page).

## `archive/display-guard/` — the old camera system (archived 2026-12-10)
Mirsad / حارس العارضات (smart camera wall, bridge, counter, Molmo lab, Mirsad.exe). Archived at the user's request; its build workflow moved to `archive/display-guard-workflows/` (inactive) and the Firebase deploy no longer publishes `haris.html`. Its notes: `archive/display-guard/CLAUDE_OLD.md` and `PROJECT_SUMMARY.md`. Its `.gitignore` entries now start with `archive/display-guard/` (credentials files such as `bridge/cameras.json` and `store.json` stay ignored). Do not develop it further unless the user asks.

### Hard rules
- No per-frame cloud AI calls (cost). Per-event cloud judging stays behind `GUARD_KEY` (`functions/judge.js`).
- Never commit `qistas.json`, `qistas_data/`, `cameras.json`, `store.json`, `functions/.env*`.

## `archive/`
- `nvr-python/`: Hikvision ISAPI version, older detector, shelved (also supplies `demo.py` for the `live` test video).
- `shelf-prototype/`: first prototype, reference only.
