# Streamer Deck

Turns an iPad into a control deck for OBS scenes, volume, recording and streaming over home Wi-Fi.
How it compares with Elgato's largest deck: `docs/STREAM_DECK_XL_FEATURES.md`.

## First-time setup on the PC

1. **Network:** Settings > Network & internet > Ethernet > **Private network** (home network only).
2. **OBS:** Tools > WebSocket Server Settings > tick **Enable WebSocket server**, keep
   **Enable Authentication** ticked and the port at 4455, click **Apply**.
   Then **Show Connect Info** and copy the password.
3. **Password:** copy `.env.example` to `.env` and paste the password between the quotes.
4. **Firewall:** in PowerShell opened with *Run as administrator*:

   ```powershell
   New-NetFirewallRule -DisplayName "Streamer Deck" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8765 -Profile Private -RemoteAddress LocalSubnet
   ```

   To remove it: `Remove-NetFirewallRule -DisplayName "Streamer Deck"`

## Every time

Double-click **Streamer Deck** on the desktop (or run `.\start.cmd`) and leave the window open. It prints the address, a QR code and a pairing code.

## On the iPad

1. Open the address in Safari, then Share > **Add to Home Screen**.
2. Open it from the Home Screen icon and pair **there**. The icon and Safari keep separate pairings.
3. Settings > Display & Brightness > Auto-Lock > **Never**, and keep it plugged in.

## Commands

| Command | What it does |
|---|---|
| `.\start.cmd` | Start the deck |
| `.\start.cmd --fake` | Start with a pretend OBS |
| `.\start.cmd devices` | List paired devices |
| `.\start.cmd revoke <id>` | Remove a device |

## Volume strips

- **OBS mix** strips change one source inside OBS. **Windows** strips change that program in the
  Windows volume mixer. Tested on this PC: that changes the sound for you **and** for your viewers.
- Tap the name under a strip's title to choose what it controls. The choice is saved in `config.yaml`.

## Made to use without looking

The buttons around the edge are on every page and never move, so slide a thumb along the edge of the iPad:

| | Left hand | Right hand |
|---|---|---|
| Top corner | **CAM** (emergency: camera off) | **FIRE** (hold one second) |
| Middle | **MARK** a funny moment, then **REPLAY** | **I DIED** |
| Bottom corner | **MIC** | **KILL SOUNDS** |

- Bottom centre, the green row: **Show** (the widest button), Sounds, Camera, Volume, More. The open page is brass.
- **Show** has your scenes and eight favourite sounds. Choose them under More > **Show page**.
- What a side glance tells you: orange bar on top = live. Orange block with a dark slash and an orange frame around the screen = muted. Orange block in the top left corner = camera off. Brass plate = the scene on screen. White border = a sound is playing.
- **Earpiece** (More > Earpiece): a voice in your headphones says what OBS confirmed: the scene, "Muted", "Mic on", "Camera off", "Marked", "You're live", or "Didn't work". While you are live it repeats "Still muted" every 20 seconds. It is off until you choose your headphones.
  Viewers don't hear it. It stays silent while Desktop Audio is unmuted in OBS, because then they might. Don't choose loudspeakers: your mic would pick it up.

### Check once with your sunglasses on

1. Hold the iPad the way you will use it and tilt your head. Polarised glasses can make a screen dark at some angles; if so, turn the iPad or use other glasses.
2. Record yourself and look for the iPad's reflection in the glasses. Lower its brightness if you see it.
3. Settings > Accessibility > **Guided Access** stops swipes at the edge from leaving the deck.

## Emergency: camera off

Tap **CAM** in the top left corner. Viewers see black where your webcam was, in every scene, in the Fire zoom and in studio mode. **Hold it for one second** to bring the camera back, so a stray tap can't do that.

- It doesn't mute you: the mic is the corner below.
- It works from that moment on. What was already streamed, recorded or kept for a replay stays.
- The webcam's own light stays on, because OBS keeps the camera open. For real privacy, cover the lens too.
- The camera stays off after a restart. Without the deck: in OBS, right-click the webcam source > **Filters** > click the eye next to "Camera cut (Streamer Deck)".
- If you use another webcam source in OBS, change `source` under `webcam` in `config.yaml` and restart the deck.

## Show controls (on every page)

- **Mic:** tap to mute or unmute. It controls the strip with id `mic` in `config.yaml`.
- **Stream:** hold for one second to start or end. **Record:** tap to start, hold to stop.
- **Replay:** needs OBS > Settings > Output > Replay Buffer > **Enable Replay Buffer**. Tap once to
  start it, then tap to save the last moments.
- A dashed orange outline means trouble: the stream is reconnecting, didn't start or stopped by itself.

## If something goes wrong

- If the deck crashes, it starts again by itself within a few seconds. OBS and the stream carry on.
- `data\logs\deck.log` shows what happened and when. It never contains passwords or pairing codes.
- To stop the deck, press Ctrl+C in its window. If Windows asks "Terminate batch job", type `Y`.

## Keeping the same address

If the PC's address changes, the Home Screen icon stops working. In your router's settings, find
"DHCP reservation" (also called "address reservation" or "static lease") and reserve the current
address for this PC.

## Soundboard

Put sound files (mp3, wav, ogg, flac or m4a) in the `sounds` folder. They appear on the iPad's Sounds page within a few seconds.
The file name is the button's name. A number in front, such as `03 Sad quarter.wav`, only sets the order.
Use sounds you made or may broadcast. The twenty that come with the deck were made for it.
Pads play when touched and can be spammed. Different sounds play together; KILL SOUNDS silences them all at once. Who hears them is set on the Volume page.

## Fire button

Hold FIRE for one second: the camera zooms in, the TERMINATED stamp slams down, and it all disappears by itself after about three seconds.
If the zoom misses your face, change `focus` under `fire` in `config.yaml` and restart the deck.

## Share price

I DIED makes the REGDAWG share price fall. It shows for eight seconds, or all the time with "Always on screen" (More > Shares, with undo and reset). The count survives a restart of the deck; hold "Hold to reset" for a new day.
Move or resize it in OBS like any other source.

## Camera page: zoom, sources and filters

- Choose what to zoom at the top. Drag the slider or tap 1.5×, 2× or 3×, then push the stick to look around. **Reset** puts everything back.
- The source keeps its place and size in your scene; viewers see a smaller part of its picture, larger.
- The zoom belongs to the scene it was made in. It is undone when the deck or OBS restarts.
- In studio mode, zooming, hiding sources and the Fire button are off: OBS shows viewers a copy of the scene, so they would not see it.
- The switches show or hide sources in the scene on screen, and turn filters on or off.

## Keys (under More): your own buttons

1. Tap **Edit keys**, then the plus. Give the key a name, color and icon.
2. Choose Tap, Double tap or Hold, and add steps. Each step can wait first.
3. With several steps, a press can do them all, take turns, or pick one at random.

Tapping a key that is still busy stops it. If a stopped or failed key still had to mute something, it does that first. Keys can't go live, end the stream or stop a recording. They are saved in `data\keys.json`.

## Tools (under More)

Studio mode (tap a scene to prepare it, then **TAKE**), virtual camera, screenshots (in the `screenshots` folder), pausing a recording, media keys, a timer, PC health, and shortcuts.
Pausing needs its own encoder for the recording: OBS > Settings > Output > Recording > **Video Encoder**, anything but "Use stream encoder".
**Mark** is on every page. Tap it right after a funny moment while you record or stream. The time goes into a text file in your recordings folder, named after the video and ending in `- marks.txt`.
Without a recording, the times count from the start of the stream. In the format **Hybrid MP4** (OBS > Settings > Output > Recording) the video gets a chapter at each mark too.
Shortcuts open programs or websites, press keys or type text. For safety they are written in `config.yaml` on the PC, never on the iPad; restart the deck after a change.
Some games ignore keys that come from another program.

## Adding a scene

More > All scenes shows up to 15 scenes without scrolling, and the transitions. Six fit on the Show page. In OBS, add these existing sources to each new scene, or it stays silent: `Game`, `Chrome`, `TeamSpeak`, `Soundboard pads`, `Share price`, and on top `Fire effect`, hidden (eye icon off).
