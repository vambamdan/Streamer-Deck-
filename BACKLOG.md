# Backlog

## Asked for by the user on 2026-12-26, for later

- **More scenes on the Show page:** the buttons shrink so all of them fit, up to 15 (now 6: `SCENE_PLACES` in `places.ts`, `SCENES` in `show.py`, the editor in `More.tsx`). Adding one may resize the grid, but the order must stay, and nothing may move during a show. Keep names readable in a glance; check sizes at 7, 9, 12 and 15.
- **Edit the soundboard on the iPad:** add, rename, remove, reorder, volume per sound. Clients may not send file paths, so a new sound is an upload with checks on type and size, or a file that is already in `sounds/`.
- **Pictures on buttons** (JPEG, PNG) and more looks. Same upload rules: decode and re-save each picture, limit the size, never trust its name. Darken it and keep the label and state colors on top. Never on LIVE, MIC or CAM.

## After the redesign for blind use (2026-12-26)

- To check on the real iPad: polarised sunglasses, reflections in them, resting palms on MIC, edge swipes, 20 blind taps.
- Small clear stick-on bumps on MIC, KILL SOUNDS and the middle scene, if the edge alone isn't enough.
- Move Keys out of More if they are used during shows.

## Left from the Stream Deck + XL (2026-12-25)

See `docs/STREAM_DECK_XL_FEATURES.md`, "Still open". Also: a live picture on the Camera page (check the cost for games first), and a countdown viewers can see.

## Soundboard (built 2026-12-23)

Still open: volume per sound, changing pads on the iPad.

## New scenes (2026-12-23)

The user wants up to 15 scenes. A new scene is silent and has no bits until these are added: Game, Chrome, TeamSpeak, Soundboard pads, Share price, Fire effect (hidden, on top). Idea: the deck offers to add what is missing.

- A page of buttons that play sound files on stream, with its own volume and stop-all.
- Plan: files go in a `sounds` folder on the PC; the iPad sends a sound's id, never a path. Played through OBS, with a choice to hear it too. Per-sound volume, evened-out loudness, and no accidental double plays.
- Only sounds the user made or may broadcast.

## Signature bits (researched 2026-12-23; the user chose 1 and 3)

Every bit switches itself off and never leaves the mic changed. Original corporate comedy; no Dr Disrespect names or look.

1. "Terminated": hold Fire; zoom on the face, red stamp, slam. Zoom needs the free Move plugin.
2. "Urgent memo": a prepared headline slides in with a chime.
3. "Losses this quarter": a stock chart that falls on each death (the kickoff's REGDAWG share price).
4. "HR incident review": a replay with a case number. Slow motion needs the free Replay Source plugin.
5. Elevator doors with a floor number between scenes: a stinger transition, mostly artwork.
6. Intercom or whistleblower voice: a voice effect on the mic; check delay first.
7. Green-screen rooms (boardroom, executive washroom): needs a physical green screen.

Ideas outside the current phase. Nothing here is promised.

## Mute only for me, or only for the stream (requested 2026-12-22)

- **Only for the stream** already works when the app has its own Application Audio Capture source in OBS (and Desktop Audio doesn't capture it too): point the strip at that OBS source and mute it.
- **Only for me** can't use Windows app volume: the user's test showed it also changes what OBS captures. The app must play to an unused output device, and OBS monitoring then decides whether the user hears it.
- Build: one strip with three clear states (everyone, only me, only stream), with text and shape as well as color.
- obs-websocket 5.8 replaces `SetInputAudioMonitorType` with `SetInputAudioMonitorEnabled`. This PC has 5.7.6, so check which one it supports.
- Setup seen on 2026-12-23 (read only): Desktop Audio records the default output (the headphones), so everything heard is also streamed. TeamSpeak is `ts3client_win64.exe`, music is Chrome. OBS monitoring is off and uses the default device.
- Step 1, only for the stream: give TeamSpeak, Chrome and the game their own Application Audio Capture source in every scene, then mute Desktop Audio (or they are heard twice). The deck needs no change: choose that OBS source on a strip.
- Done on 2026-12-23 (OBS backed up in `data/obs-backup-2026-12-23`): sources "TeamSpeak" and "Chrome" exist in all three scenes, **muted**, and Desktop Audio is still on, so the stream sounds as before. Chrome's source picks up sound; TeamSpeak was silent during the check.
- Switched over on 2026-12-23, with a Game source that follows the running game. Still to do: the user's test recording. Idea: warn when a new scene lacks these sources, or an app with sound has none.
- Step 2, only for me: measured, an app muted in Windows is silent in Application Audio Capture too. So it needs the unused-output route above; check that monitoring doesn't echo.
