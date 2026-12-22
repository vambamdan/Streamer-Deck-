# Streamer Deck: project kickoff

You are building this project with me from an empty folder. Read this whole file first, then follow "Your first session" at the end.

## 1. Goal

Turn my iPad Air into a professional stream deck for my Windows 11 streaming PC: change scenes, control volumes, and run show moments with one tap.

It should feel like I have a producer behind the scenes pressing the buttons. I perform on camera, so I need to use the deck at a glance, mid-sentence, without breaking character.

**Version 1 is done when** I can run a full 4-hour stream from the iPad without touching OBS or the Windows volume mixer.

## 2. Context

**The show.** "Regdawg Reborn" is my streaming comeback: a deadpan, over-the-top business-mogul character. It mixes shooter, battle royale, survival and Roblox gameplay with green-screen comedy monologues, cutscenes between matches, and custom sub/resub voice alerts.

**Hardware**
- Main PC: Windows 11, runs the games, OBS and this project's server
- iPad Air: the main deck
- iPhone X: spare, may become the camera or a second deck
- iPhone 6s: spare, could be a small soundboard or stream-health panel

**Constraints**
- Free tools only. No paid apps, subscriptions or paid APIs.
- Everything runs locally on my home network. No cloud hosting.
- The deck must not noticeably affect game performance.

## 3. Architecture

```
iPad / iPhones (Safari web app)
        |  HTTP + WebSocket over home Wi-Fi
        v
Deck server on the Windows PC
        |-- OBS adapter      -> OBS WebSocket 5.x on localhost:4455
        |-- Audio adapter    -> Windows per-app volume (pycaw)
        |-- Macro engine     -> timed sequences of actions
        `-- Overlay pages    -> OBS browser sources (later phase)
```

The iPad never talks to OBS directly. The server owns the state, holds the OBS password, and pushes updates to every connected device.

**Recommended stack**
- **Server:** Python with FastAPI and uvicorn. Python is preferred because pycaw gives direct access to Windows per-app volume. Use a Python version pycaw supports (its PyPI page listed 3.10 to 3.14 when this was written).
- **OBS client:** a maintained Python library for the 5.x protocol. Compare `simpleobsws` (async) and `obsws-python`, then choose one.
- **Client:** TypeScript, React and Vite, built to static files that the server hosts. Set the build target to Safari 15 so the iPhone 6s stays usable.
- **Config:** one human-readable file for pages, buttons, volume channels and macros, validated on load.
- **Secrets:** `.env`, never committed.

If you see a clearly better choice, tell me why before switching. Check current docs and versions before installing anything.

## 4. Version 1 features

### Scenes
- Read the scene list from OBS automatically; don't hardcode names
- Tap to switch, with the live scene clearly highlighted
- Choose the transition and its duration
- Stay in sync when I change scenes in OBS itself

### Volume
- Large vertical sliders with mute buttons
- Two channel types, clearly labeled:
  - **OBS input:** changes that source's level in the OBS mix
  - **Windows app:** changes one app's volume in the Windows mixer
- Channels I expect to want: mic, game, music, Discord, alerts, and Windows master
- Let me choose which running app or OBS input each channel controls
- A Windows app channel shows "not running" when its app is closed, and reconnects when it opens

### Mic safety
- Mic mute always visible on every page
- Muted and live must be impossible to confuse, using text and shape as well as color

### Stream and recording
- Start/stop stream and recording, with live timers
- Hold for one second to start or stop the stream, so I can't do it by accident
- Save the replay buffer, if it's enabled in OBS

### Status bar
- Deck connection, OBS connection, current scene, live/recording state, dropped frames

## 5. Later features

Don't build these until version 1 works, but don't design them out either.

**Producer mode (macros)**
- One tap runs a sequence, for example "Go to BRB": fade music up, mute mic, play the stinger, switch scene
- Steps: scene, volume fade, mute, wait, show/hide source, play sound
- A macro can be cancelled, and starting a new one never leaves the mic in an unknown state
- Music ducking: one button lowers the music while I talk, then restores the previous level

**Show tools**
- Soundboard with stop-all and its own volume
- **REGDAWG share price:** an animated ticker overlay for OBS. Deck buttons push it up on wins and crash it on deaths, with a manual adjustment
- **Fake subtitles:** send a prepared or typed line to a subtitle overlay, for comedy scenes
- Buttons for signature bits, such as "You're fired" and "Market crash"

**Convenience**
- Edit the layout on the iPad: move, recolor and rename buttons
- Now playing, with play/pause/skip through Windows media controls
- A different layout per device
- Stream platform features such as chat, clips and alerts. I haven't confirmed the platform yet, so ask me first.
- Start with Windows

## 6. Design

- Landscape iPad first, readable at arm's length in a dark room
- Main buttons at least 88 x 88 pt; smaller controls at least 44 x 44 pt
- Dark theme with an executive-boardroom feel: near-black, restrained gold, red reserved for live or danger
- Original design. Don't copy Elgato, or DrDisrespect's branding
- Instant press feedback, plus a clear failure state if the action didn't work
- No accidental zoom, text selection, scrolling or double-tap behavior
- Respect the iPad's safe areas

## 7. Known pitfalls

1. **Windows only.** pycaw needs native Windows. Run this project in native Windows, not WSL. Keep the audio code behind an interface with a fake version for tests.
2. **COM threading.** Windows audio calls use COM. Initialize it properly and keep the calls on one dedicated worker thread, so they never block the async server.
3. **Multiple sessions per app.** One app can own several audio sessions (browsers, Discord). Match by process name and control all of its sessions together.
4. **Two kinds of volume.** OBS faders and Windows app volume are different controls. Test on my PC whether changing a Windows app's volume also changes what OBS captures, then document the result.
5. **Slider feedback loops.** Update the slider instantly on touch, throttle sends to about 30 per second, always send the final value, and ignore incoming updates for a slider while I'm dragging it.
6. **Volume curve.** OBS uses dB. Map sliders so the useful range is easy to control, and show the dB value.
7. **iPad screen sleep.** The Screen Wake Lock API requires HTTPS, and it did not work in Home Screen web apps on iOS/iPadOS 16.4 until 18.4. For version 1, tell me to set Auto-Lock to Never and keep the iPad plugged in. Don't block the project on certificates.
8. **Reconnects.** iPadOS suspends background pages. On return, reconnect and request the full state. Never replay old taps.
9. **OBS restarts.** Start fine without OBS, show its status, and reconnect with backoff.
10. **Changing IP address.** Print the deck URL and a QR code on startup, and tell me how to reserve the PC's address in my router.

## 8. Security

- The deck can control a live broadcast, so require a pairing code for each new device, then store a revocable token
- Check that token on WebSocket connections as well as HTTP
- Listen on the local network only, with a Windows Firewall rule limited to Private networks. Show me the rule and ask before adding it.
- Never expose the server to the internet or set up port forwarding
- Keep OBS WebSocket authentication on, and never send its password to a client or write it to logs
- Clients may only send known, validated actions. Never accept shell commands or file paths from a client.

## 9. Quality targets

- A tap reaches OBS in under 100 ms on normal home Wi-Fi
- Reconnects within 3 seconds of the network returning
- Runs 4 hours with no crash or steadily growing memory
- If the deck server dies, OBS and the stream carry on unaffected
- Automated tests for the config, state sync, macro engine and both adapters, using fakes for OBS and Windows audio

## 10. Action plan

Finish and demonstrate each phase before starting the next. Commit at the end of each one.

| Phase | Build | Done when |
|---|---|---|
| 0. Setup | Repo, tooling, fakes, `CLAUDE.md`, README | One command starts the server and a test page opens on the iPad |
| 1. Scenes | OBS adapter, live state, scene buttons | Switching works both ways and survives an OBS restart |
| 2. Volume | OBS and Windows channels, sliders, mutes | I can balance mic, game, music and Discord from the iPad |
| 3. Show controls | Stream/record, timers, status bar, mic safety | I can start, run and end a test recording from the iPad only |
| 4. Hardening | Pairing, reconnects, logs, 4-hour test | It meets every target in section 9 |
| 5. Producer mode | Macros, fades, ducking, soundboard | One tap runs a full BRB sequence |
| 6. Regdawg tools | Share price, subtitles, signature bits | The overlays work live in OBS |
| 7. Comfort | Layout editor, now playing, extra devices, autostart | I can change the deck without editing files |

**Version 1 is phases 0 to 4.**

## 11. How to work with me

- I study business and informatics. Explain technical decisions in plain language, and give me exact steps for anything I must do in OBS, Windows or on the iPad.
- Make sensible decisions yourself. Ask only when my answer really changes the result.
- Work in small steps I can test on the real iPad.
- Never start a real stream during testing. Use recording or fakes.
- Before changing anything in OBS, back up my profile and scene collection.
- Tell me honestly what you tested on real hardware and what you only tested with fakes.
- Don't add features outside the current phase. Put new ideas in `BACKLOG.md`.

## 12. Your first session

1. Check the environment: native Windows, Python, Node, Git, and the installed OBS version. OBS 28 or newer includes the WebSocket server.
2. Tell me about anything missing, and ask before installing system software.
3. Create a concise `CLAUDE.md` with the goal, architecture, commands, rules and current phase. Keep this file as the full reference.
4. Propose the folder structure, and the message format between the iPad and the server. Keep it short.
5. Ask me at most three questions, only if they block phase 0 or 1.
6. After I approve, build phase 0, then phase 1.
7. Finish with exact steps for opening it on my iPad and testing it.

## References

- OBS WebSocket protocol: https://github.com/obsproject/obs-websocket/blob/master/docs/generated/protocol.md
- pycaw: https://github.com/AndreMiras/pycaw
- Wake lock bug in Home Screen apps: https://bugs.webkit.org/show_bug.cgi?id=254545
