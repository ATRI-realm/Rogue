"""Event and mixer regressions without a physical audio device."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame

from audio import CUES, SoundPlayer
from entities import Gem, Heart
from game import Game


class AudioTests(unittest.TestCase):
    def setUp(self):
        self.game = Game(seed=17)
        self.game.start()
        self.addCleanup(pygame.mixer.quit)

    def test_every_sample_loads_and_has_a_channel(self):
        audio = SoundPlayer()
        self.assertEqual(audio.sounds.keys(), CUES.keys())
        for name, sound in audio.sounds.items():
            self.assertGreater(sound.get_length(), .05)
            self.game.sound_events.add(name)
            audio.update(self.game)
            self.assertIs(audio.channels[name].get_sound(), sound)
            audio.stop()

    def test_unavailable_output_does_not_block_play(self):
        with patch.object(pygame.mixer, "init", side_effect=pygame.error("no audio")):
            audio = SoundPlayer()
        self.assertFalse(audio.sounds)
        self.game.start(385)
        audio.update(self.game)
        self.assertFalse(self.game.sound_events)
        self.game.update(.1)
        self.assertGreater(self.game.elapsed, 385)

    def test_mute_stops_current_sound_and_drops_pending_events(self):
        audio = SoundPlayer()
        game = self.game
        game.start(385)
        audio.update(game)
        self.assertTrue(pygame.mixer.get_busy())
        audio.toggle_mute()
        self.assertFalse(pygame.mixer.get_busy())
        game.start(390)
        audio.update(game)
        self.assertTrue(audio.muted)
        audio.toggle_mute()
        audio.update(game)
        self.assertFalse(pygame.mixer.get_busy())
        game.apply_player_damage(8)
        audio.update(game)
        self.assertTrue(audio.channels["damage"].get_busy())
        game.toggle_pause()
        audio.update(game)
        self.assertFalse(pygame.mixer.get_busy())

    def test_boss_events_only_occur_on_transitions(self):
        game = Game(start_time=385)
        self.assertFalse(game.sound_events)
        game.start()
        self.assertEqual(game.sound_events, {"boss_warning"})
        game.start(390)
        self.assertEqual(game.sound_events, {"boss_spawn"})
        game.sound_events.clear()
        game.boss.phase = "telegraph"
        game.boss.phase_timer = .01
        game._move_boss(game.boss, .02)
        self.assertEqual(game.sound_events, {"boss_dash"})
        game.sound_events.clear()
        game._move_boss(game.boss, .02)
        self.assertFalse(game.sound_events)
        game.start(400, endless=True)
        self.assertFalse(game.sound_events)

    def test_weapon_cues_follow_attacks_not_idle_animation(self):
        game = self.game
        game.player.weapons = {"pulse": 4, "orbit": 2, "shock": 1}
        game.weapon_system.update(game, .01)
        self.assertFalse(game.sound_events)
        game.spawn_enemy("guard", game.player.pos + (120, 0))
        game.weapon_system.cooldowns["shock"] = 0
        game.weapon_system.update(game, .01)
        self.assertTrue({"laser", "orbit", "shock", "hit"} <= game.sound_events)
        self.assertNotIn("pulse", game.sound_events)
        game.start()
        game.spawn_enemy("wanderer", game.player.pos + (120, 0))
        game.weapon_system.update(game, .01)
        self.assertEqual(game.sound_events, {"pulse"})

    def test_pickups_guard_and_invulnerability(self):
        game = self.game
        game.hearts.append(Heart(game.player.pos.copy()))
        game.player.shields = 1
        game.apply_player_damage(10)
        game.apply_player_damage(10)
        game.update(.01)
        self.assertEqual(game.sound_events, {"shield"})
        game.sound_events.clear()
        game.player.invulnerable = 0
        game.apply_player_damage(10)
        game.gems = [Gem(game.player.pos.copy(), 1) for _ in range(2)]
        game.update(.01)
        self.assertEqual(game.sound_events, {"damage", "heal", "xp"})

    def test_same_frame_and_rapid_hits(self):
        audio = SoundPlayer()
        game = self.game
        with patch.object(pygame.time, "get_ticks", return_value=1000):
            game.sound_events.update(("hit", "kill"))
            audio.update(game)
        self.assertEqual(audio.last_played, {"kill": 1000})
        with patch.object(pygame.time, "get_ticks", return_value=1010):
            game.sound_events.add("kill")
            audio.update(game)
        self.assertEqual(audio.last_played["kill"], 1000)
        self.assertFalse(game.sound_events)

    def test_result_takes_priority_and_restart_clears_it(self):
        for reason in ("survived", "boss", "death"):
            self.game.start()
            self.game.sound_events.add("kill")
            self.game.finish(reason)
            self.assertEqual(self.game.sound_events, {"defeat" if reason == "death" else "victory"})
            self.game.start()
            self.assertFalse(self.game.sound_events)
