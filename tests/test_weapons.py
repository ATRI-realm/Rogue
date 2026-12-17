"""Behavior coverage for seeking blades and the fully upgraded pulse laser."""

from __future__ import annotations

import math
import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame

from config import (
    BLADE_ATTACK_RANGE, ORBIT_RADIUS, PULSE_LASER_DURATION,
    PULSE_LASER_LENGTH, PULSE_LASER_RADIUS, orbit_stats, pulse_stats,
)
from game import Game


class SeekingWeaponTests(unittest.TestCase):
    def fresh(self, weapons):
        game = Game(seed=123)
        game.start()
        game.enemies.clear()
        game.spawn_warnings.clear()
        game.player.weapons = weapons.copy()
        game.player.invulnerable = 100
        return game

    @staticmethod
    def advance_weapons(game, duration, fps=60):
        """Move weapon clocks while leaving enemies and player stationary."""
        remaining = duration
        while remaining > 1e-10:
            dt = min(1 / fps, remaining)
            remaining -= dt
            game.elapsed += dt
            for enemy in game.enemies:
                enemy.blade_cooldown = max(0, enemy.blade_cooldown - dt)
            game.weapon_system.update(game, dt)

    def test_idle_blades_orbit_in_even_slots_and_follow_player(self):
        game = self.fresh({"orbit": 2})
        period = orbit_stats(2)[1]
        game.weapon_system.update(game, 0)
        initial = game.weapon_system.blade_positions(game.player, game.elapsed)
        self.assertEqual(len(initial), 2)
        self.assertAlmostEqual(initial[0].distance_to(initial[1]), 2 * ORBIT_RADIUS)

        game.player.pos += pygame.Vector2(40, -25)
        self.advance_weapons(game, period / 4)
        positions = game.weapon_system.blade_positions(game.player, game.elapsed)
        for index, pos in enumerate(positions):
            angle = math.tau * game.elapsed / period + math.tau * index / 2
            expected = game.player.pos + pygame.Vector2(math.cos(angle), math.sin(angle)) * ORBIT_RADIUS
            self.assertLess(pos.distance_to(expected), 1e-5)

    def test_blade_leaves_orbit_to_hit_a_nearby_enemy(self):
        game = self.fresh({"orbit": 1})
        enemy = game.spawn_enemy("guard", game.player.pos + pygame.Vector2(0, 160))
        initial_hp = enemy.hp
        furthest = 0
        for _ in range(24):
            self.advance_weapons(game, 1 / 60)
            furthest = max(furthest, *(pos.distance_to(game.player.pos)
                                      for pos in game.weapon_system.blade_positions(game.player, game.elapsed)))
        self.assertGreater(furthest, ORBIT_RADIUS + 30)
        self.assertLess(enemy.hp, initial_hp)

    def test_blade_tracks_a_moving_target(self):
        game = self.fresh({"orbit": 1})
        enemy = game.spawn_enemy("guard", game.player.pos + pygame.Vector2(0, 170))
        self.advance_weapons(game, .08)
        enemy.pos = game.player.pos + pygame.Vector2(80, 130)
        self.advance_weapons(game, .30)
        self.assertLess(enemy.hp, enemy.max_hp)

    def test_blades_ignore_enemies_outside_attack_range(self):
        game = self.fresh({"orbit": 2})
        enemy = game.spawn_enemy("guard", game.player.pos + pygame.Vector2(BLADE_ATTACK_RANGE + 60, 0))
        self.advance_weapons(game, 1)
        self.assertEqual(enemy.hp, enemy.max_hp)
        for pos in game.weapon_system.blade_positions(game.player, game.elapsed):
            self.assertAlmostEqual(pos.distance_to(game.player.pos), ORBIT_RADIUS, places=5)

    def test_blades_return_to_moving_player_when_target_dies_or_escapes(self):
        for outcome in ("death", "escape"):
            with self.subTest(outcome=outcome):
                game = self.fresh({"orbit": 1})
                enemy = game.spawn_enemy("guard", game.player.pos + pygame.Vector2(0, 175))
                self.advance_weapons(game, .10)
                self.assertTrue(any(blade.phase == "attack" for blade in game.weapon_system.blades))
                if outcome == "death":
                    game.damage_enemy(enemy, enemy.hp)
                else:
                    enemy.pos = game.player.pos + pygame.Vector2(BLADE_ATTACK_RANGE + 150, 0)
                game.player.pos += pygame.Vector2(-50, 20)
                self.advance_weapons(game, .75)
                blade = game.weapon_system.blades[0]
                self.assertEqual(blade.phase, "orbit")
                self.assertIsNone(blade.target_id)
                self.assertAlmostEqual(blade.pos.distance_to(game.player.pos), ORBIT_RADIUS, places=5)

    def test_multiple_attacking_blades_share_enemy_hit_cooldown(self):
        game = self.fresh({"orbit": 2})
        enemy = game.spawn_enemy("guard", game.player.pos.copy())
        self.advance_weapons(game, .25)
        self.assertEqual(enemy.hp, enemy.max_hp - orbit_stats(2)[0])

    def test_only_fully_upgraded_pulse_fires_a_laser(self):
        for level in (1, 2, 3, 4):
            with self.subTest(level=level):
                game = self.fresh({"pulse": level})
                game.spawn_enemy("guard", game.player.pos + pygame.Vector2(120, 0))
                game.weapon_system.update(game, 0)
                self.assertEqual(len(game.lasers), 1 if level == 4 else 0)
                self.assertEqual(len(game.bullets), 0 if level == 4 else 1)

    def test_laser_pierces_all_aligned_enemies_and_respects_its_geometry(self):
        game = self.fresh({"pulse": 4})
        game.player.pos = pygame.Vector2(100, 270)
        game.player.power = 3
        aligned = [game.spawn_enemy("guard", game.player.pos + pygame.Vector2(distance, 0))
                   for distance in (80, 170, 270, 430, 570)]
        off_axis = game.spawn_enemy("guard", game.player.pos + pygame.Vector2(180, 80))
        behind = game.spawn_enemy("guard", game.player.pos + pygame.Vector2(-80, 0))
        beyond = game.spawn_enemy("guard", game.player.pos + pygame.Vector2(
            PULSE_LASER_LENGTH + PULSE_LASER_RADIUS + 50, 0))
        game.weapon_system.update(game, 0)
        damage = pulse_stats(4)[0] + game.player.power
        for enemy in aligned:
            self.assertEqual(enemy.hp, enemy.max_hp - damage)
        for enemy in (off_axis, behind, beyond):
            self.assertEqual(enemy.hp, enemy.max_hp)
        self.assertEqual(len(game.lasers), 1)
        self.assertEqual(len(game.bullets), 0)

    def test_laser_persists_and_hits_new_arrivals_only_once_per_beam(self):
        game = self.fresh({"pulse": 4})
        first = game.spawn_enemy("guard", game.player.pos + pygame.Vector2(100, 0))
        arrival = game.spawn_enemy("guard", game.player.pos + pygame.Vector2(180, 80))
        self.advance_weapons(game, .05)
        self.assertEqual(len(game.lasers), 1)
        first_hp = first.hp
        self.assertEqual(arrival.hp, arrival.max_hp)
        arrival.pos = game.player.pos + pygame.Vector2(180, 0)
        self.advance_weapons(game, .10)
        self.assertEqual(first.hp, first_hp)
        self.assertEqual(arrival.hp, arrival.max_hp - pulse_stats(4)[0])
        self.assertEqual(game.lasers[0].hit_ids, {first.uid, arrival.uid})
        self.advance_weapons(game, PULSE_LASER_DURATION - .15 + .01)
        self.assertEqual(game.lasers, [])
        self.assertEqual(first.hp, first_hp)

    def test_ready_max_level_pulse_waits_for_a_target(self):
        game = self.fresh({"pulse": 4})
        self.advance_weapons(game, 1)
        self.assertEqual(game.lasers, [])
        self.assertEqual(game.weapon_system.cooldown_fraction("pulse", game.player), 0)
        game.spawn_enemy("guard", game.player.pos + pygame.Vector2(120, 0))
        game.weapon_system.update(game, 0)
        self.assertEqual(len(game.lasers), 1)

    def test_laser_damage_is_consistent_at_thirty_and_sixty_fps(self):
        damage_taken = []
        for fps in (30, 60):
            game = self.fresh({"pulse": 4})
            enemy = game.spawn_enemy("guard", game.player.pos + pygame.Vector2(150, 0))
            enemy.hp = enemy.max_hp = 1000
            self.advance_weapons(game, 1.8, fps=fps)
            damage_taken.append(enemy.max_hp - enemy.hp)
        self.assertEqual(damage_taken[0], damage_taken[1])
        self.assertGreater(damage_taken[0], pulse_stats(4)[0])

    def test_active_laser_and_seeking_blade_freeze_in_pause_and_upgrade(self):
        game = self.fresh({"pulse": 4, "orbit": 1})
        target = game.spawn_enemy("guard", game.player.pos + pygame.Vector2(0, 170))
        target.hp = target.max_hp = 1000
        self.advance_weapons(game, .08)
        self.assertTrue(game.lasers)
        self.assertEqual(game.weapon_system.blades[0].phase, "attack")
        original = (game.elapsed, game.lasers[0].duration,
                    game.weapon_system.blades[0].pos.copy(), target.hp)
        game.toggle_pause()
        game.update(2, (1, 0))
        self.assertEqual((game.elapsed, game.lasers[0].duration,
                          game.weapon_system.blades[0].pos, target.hp), original)
        game.toggle_pause()
        game.add_xp(game.xp_needed)
        self.assertEqual(game.state, "upgrade")
        game.update(2, (1, 0))
        self.assertEqual((game.elapsed, game.lasers[0].duration,
                          game.weapon_system.blades[0].pos, target.hp), original)

    def test_restart_clears_active_laser_and_blade_attack(self):
        game = self.fresh({"pulse": 4, "orbit": 1})
        game.spawn_enemy("guard", game.player.pos + pygame.Vector2(0, 170))
        self.advance_weapons(game, .05)
        self.assertTrue(game.lasers)
        self.assertTrue(game.weapon_system.blades)
        game.start()
        self.assertEqual(game.lasers, [])
        self.assertEqual(game.weapon_system.blades, [])
        self.assertEqual(game.player.weapons, {"pulse": 1})


if __name__ == "__main__":
    unittest.main()
