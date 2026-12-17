"""Rendering regressions for the 2.5D camera, depth order and frozen frames."""

from __future__ import annotations

import os
import pickle
import unittest
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame

from art import load_art, stamp
from game import Game
from camera import Camera, SCALE_X, SCALE_Y, VIEWPORT, VIEW_HEIGHT, VIEW_WIDTH, world_sprite_size
from config import ARENA_HEIGHT, ARENA_WIDTH
from scene import PLAYER_SPRITE_SIZE
from tools.render_scene import combat_scene
from ui import HEIGHT, WIDTH, Renderer


class SceneRenderingTests(unittest.TestCase):
    def setUp(self):
        pygame.display.init()
        pygame.font.init()
        pygame.display.set_mode((WIDTH, HEIGHT))
        self.screen = pygame.Surface((WIDTH, HEIGHT)).convert()
        self.renderer = Renderer(self.screen)

    def tearDown(self):
        pygame.quit()

    def frame(self, game):
        self.renderer.render(game, (-1, -1))
        return pygame.image.tobytes(self.screen, "RGB")

    def test_projection_compresses_ground_and_keeps_height_separate(self):
        project = Camera().project
        point = pygame.Vector2(240, 160)
        base = project(point)
        raised = project(point, height=24)
        farther = project(point + pygame.Vector2(100, 100))
        self.assertEqual(raised, (base[0], base[1] - 24))
        self.assertEqual(farther, (base[0] + round(100 * SCALE_X),
                                  base[1] + round(100 * SCALE_Y)))
        self.assertLess(SCALE_Y, SCALE_X)
        self.assertEqual(point, pygame.Vector2(240, 160))
        for corner in ((0, 0), (VIEW_WIDTH, 0), (0, VIEW_HEIGHT), (VIEW_WIDTH, VIEW_HEIGHT)):
            self.assertTrue(VIEWPORT.collidepoint(project(corner)))
        # A tall body on the upper world edge fits inside the scene viewport.
        self.assertTrue(VIEWPORT.collidepoint(project((32, 0), height=52)))

    def test_camera_follows_into_new_ground_and_clamps_at_the_map_edges(self):
        game = Game(seed=5)
        game.start()
        self.frame(game)
        camera = self.renderer.camera
        initial_anchor = camera.project(game.player.pos)
        game.player.pos += (120, 160)
        self.frame(game)
        self.assertEqual(camera.project(game.player.pos), initial_anchor)
        self.assertFalse(camera.contains((0, 0)))
        corner = pygame.Vector2(ARENA_WIDTH, ARENA_HEIGHT)
        game.player.pos = corner - (48, 48)
        self.frame(game)
        edge_screen = camera.project(corner)
        self.assertTrue(VIEWPORT.collidepoint(edge_screen))
        game.player.pos = corner - (12, 12)
        self.frame(game)
        self.assertEqual(camera.project(corner), edge_screen)

    def test_render_does_not_modify_the_combat_simulation(self):
        game = combat_scene()
        before = pickle.dumps(game, protocol=5)
        self.frame(game)
        self.frame(game)
        self.assertEqual(pickle.dumps(game, protocol=5), before)

    def test_player_switches_directional_sprites_at_a_shared_foot_anchor(self):
        game = Game(seed=5)
        game.start()
        directions = [
            ((0, 0), "down"), ((0, -1), "up"), ((1, -1), "up"),
            ((1, 0), "right"), ((-1, 0), "left"), ((0, 0), "left"),
            ((1, 1), "right"), ((0, 1), "down"),
        ]
        with patch("scene.stamp", wraps=stamp) as draw:
            for movement, facing in directions:
                with self.subTest(movement=movement, facing=facing):
                    game.update(1 / 60, movement)
                    draw.reset_mock()
                    self.frame(game)
                    sprite, = [call for call in draw.call_args_list
                               if call.args[1].startswith("characters/player/")]
                    _, path, position, size = sprite.args
                    action, frame = ("move", "01") if any(movement) else ("idle", "00")
                    self.assertEqual(path, f"characters/player/{action}_{facing}_{frame}.png")
                    self.assertEqual(load_art(path).get_size(), (128, 128))
                    self.assertEqual(position, self.renderer.project(game.player.pos))
                    self.assertEqual(size, PLAYER_SPRITE_SIZE)
                    self.assertEqual(sprite.kwargs["anchor"], (0.5, 0.875))

        game.update(1 / 60, (-1, 0))
        game.start()
        self.assertEqual(game.player.facing, "down")

    def test_player_walk_cycles_and_returns_to_idle_at_the_wall(self):
        game = Game(seed=5)
        game.start()
        with patch("scene.stamp", wraps=stamp) as draw:
            def player_sprite():
                draw.reset_mock()
                self.frame(game)
                sprite, = [call.args[1] for call in draw.call_args_list
                           if call.args[1].startswith("characters/player/")]
                return sprite

            game.update(1 / 120, (1, 0))
            for frame in (1, 2, 3, 4, 1):
                self.assertEqual(player_sprite(), f"characters/player/move_right_{frame:02d}.png")
                game.update(1 / 9, (1, 0))

            game.player.pos.x = ARENA_WIDTH - game.player.radius
            game.update(1 / 60, (1, 0))
            self.assertEqual(player_sprite(), "characters/player/idle_right_00.png")

    def test_player_and_enemies_occlude_by_ground_position(self):
        game = Game(seed=5)
        game.start(start_time=150)
        game.enemies.clear()
        game.spawn_warnings.clear()
        game.player.weapons.clear()
        game.player.pos = pygame.Vector2(480, 290)
        # The foreground entity is intentionally first in the simulation list.
        front = game.spawn_enemy("guard", (480, 300))
        back = game.spawn_enemy("guard", (480, 280))
        front_color, back_color, player_color = (220, 50, 30), (40, 70, 220), (40, 230, 80)

        def draw_marker(entity, color):
            x, y = self.renderer.project(entity.pos, height=12)
            rect = pygame.Rect((0, 0), world_sprite_size((24, 24)))
            rect.center = (x, y)
            pygame.draw.rect(self.screen, color, rect)

        def draw_enemy(enemy, elapsed):
            draw_marker(enemy, front_color if enemy is front else back_color)

        def draw_player(player, elapsed):
            draw_marker(player, player_color)

        with patch.object(self.renderer.scene, "enemy", side_effect=draw_enemy), \
             patch.object(self.renderer.scene, "player", side_effect=draw_player):
            self.frame(game)
            overlap = self.renderer.project(game.player.pos, height=13)
            self.assertEqual(tuple(self.screen.get_at(overlap)[:3]), front_color)
            game.enemies.remove(front)
            self.frame(game)
            self.assertEqual(tuple(self.screen.get_at(overlap)[:3]), player_color)
            game.player.pos.y = back.pos.y - 10
            self.frame(game)
            overlap = self.renderer.project(game.player.pos, height=13)
            self.assertEqual(tuple(self.screen.get_at(overlap)[:3]), back_color)

    def test_boss_warning_follows_the_dash_along_an_arena_wall(self):
        game = Game(seed=5)
        game.start(start_time=400)
        game.player.pos.update(ARENA_WIDTH - 130, 270)
        boss = game.boss
        boss.pos.update(ARENA_WIDTH - 70, 235)
        boss.dash_origin = boss.pos.copy()
        boss.phase = "telegraph"
        boss.dash_direction = pygame.Vector2(1, .66).normalize()
        self.frame(game)

        def warning_alpha(world_pos):
            x, y = self.renderer.project(world_pos)
            return self.renderer.telegraph_surface.get_at((x - VIEWPORT.x, y - VIEWPORT.y)).a

        self.assertGreater(warning_alpha((ARENA_WIDTH - boss.radius, 350)), 0)
        self.assertEqual(warning_alpha((ARENA_WIDTH - 110, 350)), 0)

    def test_offscreen_boss_uses_a_direction_indicator_until_visible(self):
        game = Game(seed=5)
        game.start(start_time=387)
        game.player.pos.update(100, 100)
        game.boss_spawn_pos = pygame.Vector2(1500, 800)
        with patch.object(self.renderer, "_boss_indicator", wraps=self.renderer._boss_indicator) as indicator:
            self.frame(game)
            indicator.assert_called_once()
            self.assertEqual(indicator.call_args.args[0], game.boss_spawn_pos)
            indicator.reset_mock()
            game.player.pos.update(game.boss_spawn_pos)
            self.frame(game)
            indicator.assert_not_called()

    def test_pause_keeps_hovering_and_weapon_animation_frozen(self):
        game = combat_scene()
        game.toggle_pause()
        original = pickle.dumps(game, protocol=5)
        first = self.frame(game)
        game.update(.5, (1, 0))
        self.assertEqual(self.frame(game), first)
        self.assertEqual(pickle.dumps(game, protocol=5), original)

    def test_orbit_blades_cross_from_behind_to_in_front_of_the_player(self):
        game = Game(seed=5)
        game.start(start_time=.5)
        game.enemies.clear()
        game.spawn_warnings.clear()
        game.player.weapons = {"orbit": 2}
        for elapsed in (.5, 1.5):
            game.elapsed = elapsed
            game.weapon_system.update(game, 0)
            with patch.object(self.renderer, "_draw_world_item",
                              wraps=self.renderer._draw_world_item) as draw:
                self.frame(game)
            calls = [(call.args[1], call.args[2]) for call in draw.call_args_list]
            player_index = next(index for index, (kind, _) in enumerate(calls) if kind == "player")
            for index, (kind, payload) in enumerate(calls):
                if kind == "blade":
                    _, pos = payload
                    if pos.y < game.player.pos.y:
                        self.assertLess(index, player_index)
                    else:
                        self.assertGreater(index, player_index)

    def test_upgrade_selection_keeps_the_world_frame_frozen(self):
        game = combat_scene()
        game.add_xp(game.xp_needed)
        self.assertEqual(game.state, "upgrade")
        original = pickle.dumps(game, protocol=5)
        first = self.frame(game)
        game.update(.5, (1, 0))
        self.assertEqual(self.frame(game), first)
        self.assertEqual(pickle.dumps(game, protocol=5), original)


if __name__ == "__main__":
    unittest.main()
