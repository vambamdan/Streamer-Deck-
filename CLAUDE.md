# Streamer Deck

An iPad web app that controls OBS and Windows audio on the streaming PC over home Wi-Fi.
Full reference: `STREAMER_DECK_KICKOFF.md`. Read the relevant section before starting a phase.

**V1 is done when** a full 4-hour stream runs from the iPad without touching OBS or the Windows mixer.

## Current phase

**Phases 1 (scenes, pairing) and 2 (volume): done. The user tested them on the real iPad and real OBS on 2026-12-22 and reported that it worked perfectly.**
The user gave no per-feature results. OBS crashes and reconnects are confirmed only with the stand-in (`server/tests/obs_server.py`).
Kickoff pitfall 4, answered by the user's recording on 2026-12-22: lowering an app's Windows volume also lowers it in OBS (captured through Desktop Audio). Measured on 2026-12-23: Application Audio Capture also follows the app's Windows volume and mute.
**Phase 3 (show controls): done.** On 2026-12-22 the user started and stopped a real recording from the iPad; scenes and volume worked during it.
On 2026-12-23 the user started and stopped a real stream from the iPad (about 10 seconds).
The replay buffer worked on the real OBS on 2026-12-25 (started and saved through the deck's server, not yet from the iPad).
**Phase 4 (hardening): built.** The endurance test (pretend OBS, real Windows sound scanning) ran 78 of 240 minutes before the user stopped it: 5,540 taps, no errors, server memory 59.1 to 59.7 MB. A full 4 hours is not proven. Still to do: the user's own 4-hour stream.
**Extra round (2026-12-25), asked for by the user: the zoom joystick and the features of Elgato's Stream Deck + XL. Built, and tested on the real OBS the same evening** (zoom, sources, filters, studio mode, keys, screenshot, chapter mark, virtual camera; the layout came back exactly). Not yet used on the real iPad. Pausing works since the recording got its own encoder the same evening; with "Use stream encoder" it can't, and the deck says so. Comparison and what is left: `docs/STREAM_DECK_XL_FEATURES.md`.
**Redesign for use without looking (2026-12-26), asked for by the user:** on camera they wear sunglasses, look at the camera and pretend someone else runs the show. Built and tested in a browser with a pretend OBS; the Windows voice ran on this PC at loudness 0. Not yet used on the real iPad or with the sunglasses.
**Emergency camera button (2026-12-26), asked for by the user.** Tested on the real OBS the same evening: the source went fully black in Facecam, Gameplay and Fire effect (confirmed in 8 ms) and came back. Not yet from the iPad, in studio mode or during a stream. OBS backup from before: `data/obs-backup-2026-12-26-before-webcam`.
Home since 2026-12-23: `Desktop\DLIVE\stream deck`, started from the "Streamer Deck" desktop icon.
V1 = phases 0-4. Finish, demonstrate and commit each phase before starting the next.

## Architecture

iPad (Safari) <-> HTTP + WebSocket <-> Python server on the PC <-> OBS (`localhost:4455`) and Windows audio (pycaw)

- The server owns all state. Clients send actions and render the state they receive.
- The iPad never talks to OBS and never sees the OBS password.
- OBS and audio sit behind interfaces, each with a fake for tests.
- `mixer.py` turns OBS inputs and Windows apps into channels. Sliders are 0-1; for OBS, volume = slider cubed.
- `obs/outputs.py` follows the stream, recording and replay buffer from OBS events plus a status check every second. When OBS is gone they are `null`, never an old "live".
- `sounds.py` is the soundboard: files in `sounds/` play through ten OBS media sources (`Soundboard pad 1` to `10`, in the scene `Soundboard pads`). Each hit goes to a rested player, because one that is restarted quickly stays silent. Different sounds overlap; the same sound cuts its previous hit. The kill switch mutes first: stopping alone leaves a tail. `sounds.source` plays nothing: the players copy its volume and mute (channel `sounds`). Devices send a sound's id, never a path. Players are emptied when idle, or OBS would replay them at startup.
- `transitions.py` is the transitions switch: off sets OBS to its Cut transition, on brings back the last other one.
- `stock.py` is the falling share price. The count is kept in `data/share_price.json`. OBS draws `overlays/share_price.html` in the browser source `Share price` and gets the numbers through OBS's own browser events (no lists: OBS drops them).
- `fire.py` is the Fire button. It animates only the OBS scene `Fire effect` (its own copy of the camera plus the stamp), which sits hidden on top of every scene; the user's layout is never moved. OBS plays the whole animation as one frame-by-frame batch ending with the overlay hidden. That scene and `Soundboard pads` are left out of the scene list. Files are in `effects/`.
- `game.py` points the OBS source named in `game.source` at the running game (any Steam game with sound, or one in `game.programs`). Muting that source silences every game on stream only. The strip shows the game OBS confirmed.
- **The frame never moves** (`ShowBar.tsx`, `styles.css`): CAM, MARK, REPLAY, MIC left; FIRE, I DIED, KILL SOUNDS right; stream, record and status on top; tabs below. Never add something that shifts it, never change page by itself. The buttons' transparent borders reach the edge of the screen.
- As a fill, orange (`--alarm`) only means LIVE, MUTED or CAM OFF; brass is the scene on screen or a choice; green (`--baize`) is only the page row; an orange outline is trouble. Keep the rest dark: a bright iPad shows in the sunglasses. A joke may never hide what a button does.
- `show.py` keeps what is on the Show page (`data/show.json`): fixed places, an empty one stays empty. `null` means the first six scenes and eight sounds. The user wants the scene buttons to shrink so that more scenes fit (up to 15); not built past six.
- `ear.py` is the voice in the host's headphones (Windows' own, on its own thread). It follows the deck's confirmed state, never taps, and says only the newest thing per subject. It never moves to another sound output by itself, and is silent while Desktop Audio is unmuted. Choice in `data/ear.json`; off by default.
- `webcam.py` is the emergency camera switch (`webcam.set`, state `view.webcam`): a black color filter on the camera source itself, made at first use, so it covers every scene, `Fire effect` and studio mode. Off at a touch, on after a hold. It only reports what OBS confirmed, never comes back by itself, and is not listed on the Camera page. `camera.set` is something else: OBS's virtual camera.
- `view.py` is the Camera page: sources, filters and zoom. Zoom changes only a source's crop and scale, so its frame stays put (scenes by id, so renaming is safe); the original goes to `data/zoom.json` before the first change and is put back on reset, deck stop, and reconnect.
- In studio mode OBS shows viewers a copy of the scene, so `source.visible`, `zoom.aim` and `fire.play` are refused (`studio_on`).
- `keys.py` holds the user's keys (`data/keys.json`). A key runs whitelisted actions through the normal checks (`ALLOWED`); never add going live, ending the stream or stopping a recording. A stopped or failed key still runs its remaining mutes. After a scene step it waits until OBS confirms the scene.
- `marks.py` is the Mark button (`record.chapter`): the time goes into `<video> - marks.txt` in the OBS recordings folder, and into the video as a chapter if the format allows. While only streaming, it counts stream time. Tested on the real OBS with a recording; stream-only with fakes.
- `pc.py`: media keys, shortcuts and PC load. What a shortcut opens or types is only in `config.yaml`; devices see its id and name. `timer.py` is the timer.
- Fake mode keeps its data in `data/fake` and presses no real keys.
- The mic button on every page controls the channel with id `mic`.
- Starting or stopping the stream and stopping a recording need a one-second hold. A press must begin on the button it triggers.
- `logs.py` writes `data/logs/deck.log` (fake mode: `deck-fake.log`; 6 files of 1 MB at most) from its own thread. Never log the password, tokens, pairing codes or what an action contained.
- `start.ps1` restarts the server after a crash. Exit code 0 means stopped, 2 means it cannot start.
- The iPad page reloads itself when the deck was updated (`deck.build` changed) or when its screen breaks.
- Never show an old mute state: when OBS is loading or gone, a channel shows no state at all.
- Windows audio (COM) runs on one dedicated worker thread, never on the async loop.

## Stack

- Server: Python 3.14, FastAPI, uvicorn, pydantic, `simpleobsws` (async), pycaw
- Client: TypeScript, React, Vite; build target `safari15`
- Config: `config.yaml`, validated on load. Secrets: `.env`, never committed.

## Commands

- Start: `.\start.cmd` (installs and rebuilds what changed); add `--fake` for a pretend OBS, `--this-pc-only` to stay off the network
- Devices: `.\start.cmd devices`, `.\start.cmd revoke <id>`
- Server tests, from `server/`: `.venv\Scripts\python -m pytest -q`
- Client tests and build, from `client/`: `npm test`, `npm run build`

## Messages (one WebSocket at `/ws`, JSON)

- Device sends `hello` (with token), `ping`, `sync`, `action`. Each carries `t`, the device's clock, so taps delayed by a Wi-Fi dropout are refused (`too_late`).
- Server sends `state` (full), `patch` (`rev` + 1 each time; a gap triggers `sync`), `result`, `pong`.
- Actions are registered in `server/deck/app.py`: `scene.switch`, `transition.set`, `transition.duration`, `volume.set`, `volume.mute`, `channel.assign`, `stream.set`, `record.set`, `replay.start`, `replay.save`, `sound.play`, `sound.stop`, `sound.heard`, `fire.play`, `stock.died`, `stock.undo`, `stock.reset`, `stock.shown`, `transition.enabled`, `source.visible`, `webcam.set`, `filter.set`, `zoom.aim`, `studio.set`, `studio.preview`, `studio.take`, `record.pause`, `record.chapter`, `screen.shot`, `camera.set`, `media.press`, `shortcut.run`, `timer.start`, `timer.pause`, `timer.stop`, `key.press`, `key.save`, `key.delete`, `key.move`, `page.save`, `page.delete`, `show.scenes`, `show.sounds`, `ear.set`, `ear.output`, `ear.loudness`.
- Different actions run at the same time; the same action on the same channel keeps its order.
- Close codes: 4400 bad message, 4401 not paired.

## This PC (checked 2026-12-22)

- Native Windows 11, Python 3.14.7, Git 2.55. Node.js 26.15.1.
- OBS sound since 2026-12-23: Desktop Audio is muted. The stream hears Mic/Aux (Focusrite USB) and the app capture sources Game, Chrome and TeamSpeak, plus the soundboard. Every scene needs: Game, Chrome, TeamSpeak, `Soundboard pads`, `Share price`, and `Fire effect` hidden on top. Anything else, such as Discord, is silent on stream. To go back: unmute Desktop Audio and mute those three. Backups: `data/obs-backup-2026-12-23` `-before-fire` and `-before-pads`, and `data/obs-backup-2026-12-25-before-zoom`.
- OBS output since 2026-12-25: stream NVENC H.264, CBR 6000, P5, high, keyframes every 2 s (not yet tried in a real stream); recording NVENC H.264, CQP 20; replay buffer 180 s, 3072 MB (a real saved clip was 178.8 s); Rec. 709 limited; files in `D:\Stream Recordings`. Backups: `data/obs-backup-2026-12-25-before-output` and `-before-stream-fix` and `-before-3min`.
- While OBS's Settings window is open, OBS says yes to starting a recording or replay but does nothing.
- OBS 33.0.3 (Steam), obs-websocket 5.7.6. The WebSocket server is on, with a password (in `.env`).
- The Ethernet network is set to Private. Firewall rule "Streamer Deck" allows inbound TCP 8765 from the local subnet, Private only.

## Rules

- Never start a real stream in tests. Use recording or fakes. Tests that touch the real OBS must stop by themselves if the user goes live; one overlapped a real stream on 2026-12-23.
- Back up the OBS profile and scene collection before changing anything in OBS.
- Ask before installing system software or adding a firewall rule (show the rule first).
- Local network only: no port forwarding, cloud hosting or paid services.
- Never log the OBS password or send it to a client.
- Clients send only known, validated actions; never shell commands or file paths.
- After a reconnect, send full state. Never replay old taps.
- Stay inside the current phase. New ideas go in `BACKLOG.md`.
- Say what was tested on real hardware and what only with fakes.
- Explain in plain language, with exact steps for OBS, Windows and iPad tasks.

## Ideas document

`docs/IDEAS.md` is shared: the user writes ideas and to-dos there, and so may Claude. Get the newest version from GitHub before reading or editing it. Keep the user's own words; add to them, and tick or move items to Done when they are built. An idea there is not an order to build it. `BACKLOG.md` keeps the technical notes.

## Team

The lead session is called **Spartacus**. It plans, writes the riskiest code, checks all agent work, commits, and is the only one who talks to the user.

- Agents in `.claude/agents/`: `scout` (Haiku, lookups), `builder` (Sonnet, specified pieces), `reviewer` (Opus, once per phase), `market-researcher` (Sonnet, competitors and what streamers want), `ui-designer` (Opus, rates and designs screens).
- The user has approved using these agents without asking each time. Say which were used and why.
- Use an agent only when it saves time or raises quality; do small jobs directly. Two writers never share files.
- Next, chosen by the user on 2026-12-23: the Fire button and the falling share price, both built. Asked for on 2026-12-26 for later: more scenes on the Show page, editing the soundboard on the iPad, pictures on buttons. Details and other ideas: `BACKLOG.md`.
- Priorities: quality first for mic, stream and security; cost first elsewhere.
- Include a progress percentage in each progress report.
