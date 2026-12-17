"""Short, preloaded game cues. Only the window loop owns the mixer."""

from pathlib import Path

import pygame


AUDIO_DIR = Path(__file__).resolve().parent / "assets" / "audio"

# Gain and minimum interval in real milliseconds (independent of --speed).
# Give each cue its own channel so a crowd cannot evict a warning or a card.
CUES = {
    "pulse": (.34, 100), "laser": (.32, 175),
    "orbit": (.33, 155), "shock": (.41, 240),
    "hit": (.26, 105), "kill": (.35, 115),
    "damage": (.48, 160), "shield": (.55, 150),
    "xp": (.42, 100), "heal": (.53, 260),
    "level_up": (.49, 0), "card": (.59, 0),
    "boss_warning": (.53, 0), "boss_spawn": (.57, 0), "boss_dash": (.54, 0),
    "victory": (.65, 0), "defeat": (.59, 0),
}


class SoundPlayer:
    def __init__(self):
        self.muted = False
        self.sounds = {}
        self.channels = {}
        self.last_played = {}
        self.state = None
        try:
            pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
            pygame.mixer.set_num_channels(len(CUES))
        except pygame.error:
            return  # A missing output device should not prevent play.
        for index, (name, (gain, _)) in enumerate(CUES.items()):
            try:
                sound = pygame.mixer.Sound(str(AUDIO_DIR / f"{name}.wav"))
            except (OSError, pygame.error):
                continue
            sound.set_volume(gain)
            self.sounds[name] = sound
            self.channels[name] = pygame.mixer.Channel(index)

    def stop(self):
        for channel in self.channels.values():
            channel.stop()
        self.last_played.clear()

    def toggle_mute(self):
        self.muted = not self.muted
        if self.muted:
            self.stop()

    def update(self, game):
        events = game.sound_events
        if game.state != self.state:
            if game.state in ("title", "paused", "result") or self.state == "result":
                self.stop()
            self.state = game.state
        if self.muted or not self.sounds or game.state in ("title", "paused"):
            events.clear()
            return
        if not events:
            return

        if "kill" in events:
            events.discard("hit")
        if "level_up" in events:
            events.discard("xp")
        for trigger, earlier in (("card", "level_up"), ("boss_spawn", "boss_warning")):
            if trigger in events and earlier in self.channels:
                self.channels[earlier].fadeout(65)

        now = pygame.time.get_ticks()
        for name in events:
            if name not in self.sounds:
                continue
            if name in self.last_played and now - self.last_played[name] < CUES[name][1]:
                continue
            self.channels[name].play(self.sounds[name])
            self.last_played[name] = now
        events.clear()
