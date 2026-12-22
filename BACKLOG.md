# Backlog

Ideas outside the current phase. Nothing here is promised.

## Mute only for me, or only for the stream (requested 2026-12-22)

- **Only for the stream** already works when the app has its own Application Audio Capture source in OBS (and Desktop Audio doesn't capture it too): point the strip at that OBS source and mute it.
- **Only for me** depends on the open test of kickoff pitfall 4. If Windows app volume changes what OBS captures, the app must play to an unused output device, and OBS monitoring then decides whether the user hears it.
- Build: one strip with three clear states (everyone, only me, only stream), with text and shape as well as color.
- obs-websocket 5.8 replaces `SetInputAudioMonitorType` with `SetInputAudioMonitorEnabled`. This PC has 5.7.6, so check which one it supports.
