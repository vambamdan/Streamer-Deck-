# Backlog

## Soundboard (requested 2026-12-23)

- A page of buttons that play sound files on stream, with its own volume and stop-all. Research on signature bits is running.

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
