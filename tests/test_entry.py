"""UI event batching regressions through the actual main loop and renderer."""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import main
from game import Game


class EntryInputTests(unittest.TestCase):
    def tearDown(self):
        pygame.quit()

    @staticmethod
    def window_position(canvas_pos):
        rect = main.canvas_rect(pygame.display.get_surface().get_size())
        x, y = canvas_pos
        return (round(rect.x + x * rect.w / main.WIDTH),
                round(rect.y + y * rect.h / main.HEIGHT))

    def run_batch(self, setup, make_batch, check, *, args=()):
        holder = {}
        original_renderer = main.Renderer
        frames = 0

        def game_factory(**kwargs):
            game = Game(**kwargs)
            game.start(start_time=0)
            setup(game)
            holder["game"] = game
            return game

        def renderer_factory(screen):
            renderer = original_renderer(screen)
            holder["renderer"] = renderer
            return renderer

        def events():
            nonlocal frames
            frames += 1
            if frames == 1:
                return make_batch(holder["renderer"])
            check(holder["game"])
            return [pygame.event.Event(pygame.QUIT)]

        class FastClock:
            def tick(self, fps):
                return 1000 / 60

        with patch.object(main, "Game", game_factory), patch.object(main, "Renderer", renderer_factory), \
             patch.object(pygame.event, "get", events), patch.object(pygame.time, "Clock", FastClock):
            self.assertEqual(main.run(["--seed", "123", *args]), 0)
        self.assertEqual(frames, 2)

    def test_simulation_speed_scales_playing_time_and_preserves_pause(self):
        for paused, expected in ((False, 4 / 60), (True, 0)):
            with self.subTest(paused=paused):
                def setup(game):
                    if paused:
                        game.toggle_pause()

                self.run_batch(setup, lambda renderer: [],
                               lambda game: self.assertAlmostEqual(game.elapsed, expected),
                               args=("--speed", "4"))

    def test_initial_window_fits_the_desktop(self):
        with patch.object(pygame.display, "get_desktop_sizes", return_value=[(1920, 1080)]):
            self.assertEqual(main.initial_window_size(), (1600, 900))
        with patch.object(pygame.display, "get_desktop_sizes", return_value=[(1366, 768)]):
            width, height = main.initial_window_size()
            self.assertLess(width, 1366)
            self.assertLess(height, 768)
            self.assertAlmostEqual(width / height, 16 / 9, places=2)

    def test_mute_button_in_all_states_preserves_gameplay(self):
        for state in ("title", "playing", "upgrade", "paused", "result"):
            with self.subTest(state=state):
                def setup(game):
                    if state == "title":
                        game.return_to_title()
                    elif state == "upgrade":
                        game.add_xp(15)
                    elif state == "paused":
                        game.toggle_pause()
                    elif state == "result":
                        game.finish("death")

                def clicks(renderer):
                    pos = self.window_position(renderer.buttons["mute"].center)
                    return [pygame.event.Event(kind, button=1, pos=pos)
                            for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP)]

                def check(game):
                    self.assertEqual(game.state, state)
                    self.assertAlmostEqual(game.elapsed, 1 / 60 if state == "playing" else 0)
                    self.assertFalse(pygame.mixer.get_busy())

                with patch.object(main.SoundPlayer, "toggle_mute", autospec=True,
                                  side_effect=main.SoundPlayer.toggle_mute) as toggle:
                    self.run_batch(setup, clicks, check)
                    toggle.assert_called_once()
                    self.assertTrue(toggle.call_args.args[0].muted)

    def test_card_sound_for_keyboard_and_mouse(self):
        for mouse in (False, True):
            with self.subTest(mouse=mouse):
                def select(renderer):
                    if mouse:
                        pos = self.window_position(renderer.buttons["card_1"].center)
                        return [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos)]
                    return [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_2)]

                def check(game):
                    self.assertEqual(game.state, "playing")
                    self.assertFalse(game.sound_events)
                    self.assertTrue(pygame.mixer.get_busy())

                with patch.object(main.SoundPlayer, "update", autospec=True,
                                  side_effect=main.SoundPlayer.update) as update:
                    self.run_batch(lambda game: game.add_xp(6), select, check)
                    update.assert_called_once()
                    self.assertIn("card", update.call_args.args[0].last_played)

    def test_enter_does_not_start_or_restart(self):
        def enter(renderer):
            return [pygame.event.Event(pygame.KEYDOWN, key=key)
                    for key in (pygame.K_RETURN, pygame.K_KP_ENTER)]

        for state, setup in (("title", Game.return_to_title), ("result", lambda game: game.finish("death"))):
            with self.subTest(state=state):
                self.run_batch(setup, enter, lambda game: self.assertEqual(game.state, state))

    def test_endless_button_below_start_launches_endless_mode(self):
        def clicks(renderer):
            button = renderer.buttons["endless"]
            self.assertEqual(button.left, renderer.buttons["start"].left)
            self.assertGreater(button.top, renderer.buttons["start"].bottom)
            pos = self.window_position(button.center)
            return [pygame.event.Event(event_type, button=1, pos=pos)
                    for event_type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP)]

        def check(game):
            self.assertEqual(game.state, "playing")
            self.assertTrue(game.endless)
            self.assertEqual(game.elapsed, 0)

        with patch.object(main, "initial_window_size", return_value=(1601, 853)):
            self.run_batch(Game.return_to_title, clicks, check)

    def test_endless_result_restart_keeps_the_mode(self):
        def setup(game):
            game.start(start_time=600, endless=True)
            game.kills = 50
            game.finish("death")

        def clicks(renderer):
            pos = self.window_position(renderer.buttons["restart"].center)
            return [pygame.event.Event(event_type, button=1, pos=pos)
                    for event_type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP)]

        def check(game):
            self.assertEqual(game.state, "playing")
            self.assertTrue(game.endless)
            self.assertEqual(game.elapsed, 0)
            self.assertEqual(game.kills, 0)

        self.run_batch(setup, clicks, check)

    def test_double_resume_click_does_not_toggle_pause_back(self):
        def setup(game):
            game.add_xp(15)
            game.toggle_pause()

        def clicks(renderer):
            pos = self.window_position(renderer.buttons["resume"].center)
            return [pygame.event.Event(event_type, button=1, pos=pos)
                    for event_type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP) * 2]

        def check(game):
            self.assertEqual(game.state, "upgrade")
            self.assertEqual(game.elapsed, 0)
            self.assertEqual(game.level, 2)

        self.run_batch(setup, clicks, check)

    def test_release_outside_menu_button_cancels_click(self):
        def setup(game):
            game.toggle_pause()

        def clicks(renderer):
            pos = self.window_position(renderer.buttons["resume"].center)
            return [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos),
                    pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=(0, 0))]

        self.run_batch(setup, clicks, lambda game: self.assertEqual(game.state, "paused"))

    def test_two_upgrade_keys_in_one_frame_select_only_visible_card(self):
        def setup(game):
            game.add_xp(15)

        def keys(renderer):
            return [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_1) for _ in range(2)]

        def check(game):
            self.assertEqual(game.state, "upgrade")
            self.assertEqual(game.level, 3)
            self.assertEqual(game.xp, 2)
            self.assertEqual(len(game.choices), 3)
            self.assertEqual(game.elapsed, 0)

        self.run_batch(setup, keys, check)

    def test_two_upgrade_clicks_in_one_frame_select_only_visible_card(self):
        def setup(game):
            game.add_xp(15)

        def clicks(renderer):
            pos = self.window_position(renderer.buttons["card_0"].center)
            return [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos) for _ in range(2)]

        def check(game):
            self.assertEqual(game.state, "upgrade")
            self.assertEqual(game.level, 3)
            self.assertEqual(game.xp, 2)
            self.assertEqual(len(game.choices), 3)

        self.run_batch(setup, clicks, check)


if __name__ == "__main__":
    unittest.main()
