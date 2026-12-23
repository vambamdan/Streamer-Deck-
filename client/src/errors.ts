// Plain-language text for the error codes the server and the connection use.

const MESSAGES: Record<string, string> = {
  deck_offline: "The PC can't be reached.",
  timeout: "The PC didn't answer in time.",
  too_late: "That tap arrived late, so it was ignored. Tap again.",
  obs_offline: "OBS isn't connected.",
  obs_timeout: "OBS didn't answer in time.",
  obs_refused: "OBS refused the change.",
  audio_timeout: "Windows didn't change the volume in time.",
  busy: "Too many taps at once. Try again.",
  app_not_running: "That app isn't running.",
  channel_unavailable: "That channel has nothing to control right now.",
  sound_missing: "That sound file is no longer on the PC.",
  sounds_unavailable: "OBS is missing the Soundboard sources in this scene collection.",
  fire_not_here: "This scene has no Fire effect in OBS.",
  camera_off: "The camera gives no picture, so there is nothing to zoom in on.",
  stock_not_here: "OBS has no Share price source in this scene collection.",
  no_transition: "OBS has no transition besides Cut. Add one in OBS under Scene Transitions.",
  no_cut: "OBS has no Cut transition. Add it in OBS under Scene Transitions.",
  not_saved: "The choice couldn't be saved in config.yaml.",
  wrong_code: "That code is wrong. Check the newest code on the PC.",
  locked: "Too many wrong codes. Wait 30 seconds, then use the new code on the PC.",
  bad_arguments: "Use a 6-digit code and a simple device name.",
};

export function explain(code: string): string {
  return MESSAGES[code] ?? "Something went wrong on the PC.";
}
