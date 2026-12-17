"""Deterministic acceptance coverage for the first playable release.

Run: python -m unittest discover -s tests -v
These tests exercise game rules without opening a window or waiting in real time.
"""
from __future__ import annotations

import os
import random
import unittest
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame

from entities import Bullet, Heart
from camera import Camera
from config import (ARENA_HEIGHT, ARENA_WIDTH, BOSS_MAX_SPAWN_DISTANCE,
                    ENEMY_LIMIT, HEART_DROP_CHANCE, HEART_HEALING, MIN_SPAWN_DISTANCE,
                    WAVES, endless_wave, wave_at)
from game import Game
from upgrades import apply_upgrade, draw_choices


class GameAcceptanceTests(unittest.TestCase):
    def fresh(self, start_time: float = 0.0) -> Game:
        game = Game(seed=123)
        game.start(start_time=start_time)
        return game

    @staticmethod
    def advance(game: Game, duration: float, movement=(0, 0), fps=60):
        """Advance simulation at a realistic fixed input rate."""
        full_frames = int(round(duration * fps))
        for _ in range(full_frames):
            game.update(1 / fps, pygame.Vector2(movement))

    @staticmethod
    def quiet(game: Game):
        game.enemies.clear()
        game.spawn_warnings.clear()
        game.player.weapons.clear()

    def test_initial_state_and_boundary_normalization(self):
        game = self.fresh()
        self.assertEqual(game.state, "playing")
        self.assertEqual(game.player.hp, 100)
        self.assertEqual(game.player.max_hp, 100)
        self.assertEqual(game.player.weapons, {"pulse": 1})
        self.assertEqual(game.player.speed, 190)
        self.assertEqual(game.player.pickup_radius, 48)
        origin = game.player.pos.copy()
        self.advance(game, .5, (1, 1))
        self.assertAlmostEqual(game.player.pos.distance_to(origin), 95, places=5)
        self.quiet(game)
        game._spawn_timer = float("inf")
        self.advance(game, 8, (1, 1))
        self.assertEqual(game.player.pos.x, ARENA_WIDTH - game.player.radius)
        self.assertEqual(game.player.pos.y, ARENA_HEIGHT - game.player.radius)

    def test_movement_matches_at_30_and_60_fps(self):
        displacements = []
        for fps in (30, 60):
            game = self.fresh()
            self.quiet(game)
            origin = game.player.pos.copy()
            self.advance(game, 2, (1, 0), fps=fps)
            displacements.append(game.player.pos.distance_to(origin))
        self.assertAlmostEqual(displacements[0], 380, places=5)
        self.assertLess(abs(displacements[0] - displacements[1]) / 380, .02)

    def test_contact_protection_is_global_for_point_seven_seconds(self):
        game = self.fresh()
        self.quiet(game)
        game.apply_player_damage(10)
        game.apply_player_damage(16)
        self.assertEqual(game.player.hp, 90)
        self.advance(game, .6833333333)
        game.apply_player_damage(8)
        self.assertEqual(game.player.hp, 90)
        self.advance(game, 2 / 60)
        game.apply_player_damage(8)
        self.assertEqual(game.player.hp, 82)

    def test_shield_blocks_one_contact_and_grants_global_protection(self):
        game = self.fresh()
        self.quiet(game)
        game.player.shields = 1
        game.apply_player_damage(18)
        game.apply_player_damage(10)
        self.assertEqual(game.player.shields, 0)
        self.assertEqual(game.player.hp, 100)
        self.assertGreater(game.player.invulnerable, 0)
        self.advance(game, .75)
        game.apply_player_damage(10)
        self.assertEqual(game.player.hp, 90)

    def test_duplicate_lethal_hits_drop_one_crystal(self):
        game = self.fresh()
        self.quiet(game)
        enemy = game.spawn_enemy("wanderer", pygame.Vector2(800, 200))
        game.damage_enemy(enemy, 12)
        game.damage_enemy(enemy, 12)
        self.assertFalse(enemy.alive)
        self.assertEqual(game.kills, 1)
        self.assertEqual(len(game.gems), 1)
        self.assertEqual(game.gems[0].value, 1)
        self.assertEqual(game.gems[0].pos, pygame.Vector2(800, 200))

    def test_runner_and_guard_drop_hearts_at_different_rates(self):
        game = self.fresh()
        self.quiet(game)
        middle_roll = (HEART_DROP_CHANCE["runner"] + HEART_DROP_CHANCE["guard"]) / 2
        for kind, roll, drops in (("runner", middle_roll, 0), ("guard", middle_roll, 1),
                                  ("runner", 0, 1), ("wanderer", 0, 0), ("boss", 0, 0)):
            with self.subTest(kind=kind, roll=roll):
                game.hearts.clear()
                enemy = game.spawn_enemy(kind, (800, 200))
                with patch.object(game.loot_rng, "random", return_value=roll):
                    game.damage_enemy(enemy, enemy.hp)
                    game.damage_enemy(enemy, 100)
                self.assertEqual(len(game.hearts), drops)
                if drops:
                    self.assertEqual(game.gems[-1].pos, enemy.pos)
                    self.assertLess(game.hearts[0].pos.distance_to(enemy.pos), game.player.pickup_radius)

    def test_heart_pickup_respects_health_limits(self):
        game = self.fresh()
        self.quiet(game)
        first = Heart(game.player.pos + pygame.Vector2(24, 0))
        second = Heart(game.player.pos + pygame.Vector2(40, 0))
        game.hearts.extend((first, second))
        self.advance(game, .2)
        self.assertEqual(game.hearts, [first, second])
        self.assertFalse(first.attracted)

        game.player.hp -= 5
        self.advance(game, .2)
        self.assertEqual(game.player.hp, game.player.max_hp)
        self.assertEqual(game.hearts, [second])
        self.assertTrue(any(effect.kind == "heal" and effect.text == "+5" for effect in game.effects))

        game.player.hp = 50
        self.advance(game, .2)
        self.assertEqual(game.player.hp, 50 + HEART_HEALING)
        self.assertEqual(game.hearts, [])

        game.hearts.append(Heart(game.player.pos.copy()))
        game.player.hp = 0
        self.advance(game, 1 / 60)
        self.assertEqual(game.result_reason, "death")
        self.assertEqual(game.player.hp, 0)

    def test_experience_must_be_collected_and_preserves_remainder(self):
        game = self.fresh()
        self.quiet(game)
        enemy = game.spawn_enemy("runner", pygame.Vector2(800, 200))
        game.damage_enemy(enemy, 100)
        self.advance(game, 1 / 60)
        self.assertEqual(game.xp, 0)
        game.player.pos = pygame.Vector2(800, 200)
        self.advance(game, .5)
        self.assertEqual(game.xp, 2)
        self.assertEqual(len(game.gems), 0)

    def test_fifteen_xp_requires_two_consecutive_choices(self):
        game = self.fresh()
        game.add_xp(15)
        self.assertEqual(game.state, "upgrade")
        self.assertEqual(len(game.choices), 3)
        game.choose_upgrade(0)
        self.assertEqual(game.state, "upgrade")
        game.choose_upgrade(0)
        self.assertEqual(game.state, "playing")
        self.assertEqual(game.level, 3)
        self.assertEqual(game.xp, 2)
        self.assertEqual(game.xp_needed, 11)

    def test_choices_always_include_an_available_weapon_and_never_repeat(self):
        game = self.fresh()
        for seed in range(100):
            cards = draw_choices(game.player, random.Random(seed))
            self.assertEqual(len(cards), 3)
            self.assertEqual(len({card.key for card in cards}), 3)
            self.assertTrue(any(card.category == "weapon" for card in cards))

    def test_full_weapon_slots_exclude_unowned_weapons(self):
        game = self.fresh()
        game.player.weapons = {"pulse": 4, "orbit": 2}
        for seed in range(60):
            cards = draw_choices(game.player, random.Random(seed))
            weapon_cards = [card for card in cards if card.category == "weapon"]
            self.assertEqual(len(weapon_cards), 1)
            self.assertIn("环绕刃", weapon_cards[0].title)

    def test_third_weapon_is_selectable_at_level_fifteen_in_both_modes(self):
        for endless, second, third in ((False, "orbit", "shock"), (True, "shock", "orbit")):
            with self.subTest(endless=endless):
                game = Game(seed=123)
                game.start(endless=endless)
                game.level = 13
                game.player.weapons[second] = 1
                game.add_xp(game.xp_needed)
                self.assertEqual(game.level, 14)
                self.assertEqual(game.weapon_slots, 2)
                self.assertNotIn(third, [card.key for card in game.choices])
                self.assertTrue(game.choose_upgrade(0))

                game.add_xp(game.xp_needed)
                self.assertEqual(game.level, 15)
                self.assertEqual(game.weapon_slots, 3)
                third_choice = [card.key for card in game.choices].index(third)
                self.assertTrue(game.choose_upgrade(third_choice))
                self.assertEqual(game.player.weapons[third], 1)
                self.assertEqual(len(game.player.weapons), 3)

                game.start(endless=endless)
                self.assertEqual(game.weapon_slots, 2)
                self.assertEqual(game.player.weapons, {"pulse": 1})

    def test_full_build_still_offers_three_distinct_effective_supplies(self):
        game = self.fresh()
        game.player.weapons = {"pulse": 4, "shock": 4}
        game.player.passives = {"stride": 2, "magnet": 2}
        cards = draw_choices(game.player, random.Random(12))
        self.assertEqual(len(cards), 3)
        self.assertEqual(len({card.key for card in cards}), 3)
        self.assertTrue(all(card.category == "supply" for card in cards))
        before = (game.player.power, game.player.hp, game.player.max_hp, game.player.shields)
        for card in cards:
            apply_upgrade(game.player, card)
        self.assertEqual(game.player.power, before[0] + 1)
        self.assertEqual(game.player.hp, before[1] + 6)
        self.assertEqual(game.player.max_hp, before[2] + 6)
        self.assertEqual(game.player.shields, before[3] + 1)

    def test_pause_and_upgrade_freeze_all_simulation_clocks(self):
        game = self.fresh(start_time=389)
        game.toggle_pause()
        original = game.player.pos.copy()
        self.advance(game, 10, (1, 0))
        self.assertEqual(game.elapsed, 389)
        self.assertEqual(game.player.pos, original)
        self.assertIsNone(game.boss)
        game.toggle_pause()
        game.add_xp(5)
        self.assertEqual(game.state, "upgrade")
        self.advance(game, 10, (1, 0))
        self.assertEqual(game.elapsed, 389)
        self.assertEqual(game.player.pos, original)
        self.assertIsNone(game.boss)
        game.choose_upgrade(0)
        self.advance(game, 1.1)
        self.assertIsNotNone(game.boss)
        boss = game.boss
        self.advance(game, 2)
        self.assertIs(game.boss, boss)
        self.assertEqual(sum(enemy.kind == "boss" for enemy in game.enemies), 1)

    def test_opening_spawns_warn_in_and_out_of_view(self):
        game = self.fresh()
        self.assertEqual(len(game.spawn_warnings), 3)
        self.assertEqual(len(game.enemies), 0)
        camera = Camera(game.player.pos)
        self.assertEqual([camera.contains(w.pos) for w in game.spawn_warnings], [True, False, True])
        for warning in game.spawn_warnings:
            self.assertGreaterEqual(warning.pos.distance_to(game.player.pos), MIN_SPAWN_DISTANCE)
        self.advance(game, .5833333333)
        self.assertEqual(len(game.enemies), 0)
        self.advance(game, 2 / 60)
        self.assertEqual(len(game.enemies), 3)

    def test_offscreen_spawns_can_pursue_into_the_view_from_a_world_corner(self):
        game = self.fresh()
        self.quiet(game)
        game._spawn_timer = float("inf")
        game.player.pos.update(ARENA_WIDTH - game.player.radius, ARENA_HEIGHT - game.player.radius)
        camera = Camera(game.player.pos)
        game._queue_spawn("guard", offscreen=True)
        warning = game.spawn_warnings[0]
        self.assertFalse(camera.contains(warning.pos))
        self.assertGreaterEqual(warning.pos.distance_to(game.player.pos), MIN_SPAWN_DISTANCE)
        self.advance(game, .6)
        enemy = game.enemies[0]
        self.assertTrue(enemy.radius <= enemy.pos.x <= ARENA_WIDTH - enemy.radius)
        self.assertTrue(enemy.radius <= enemy.pos.y <= ARENA_HEIGHT - enemy.radius)
        self.advance(game, 10)
        self.assertTrue(camera.contains(enemy.pos))

    def test_boss_arrives_at_the_warned_position_in_the_expanded_map(self):
        game = self.fresh(start_time=384.99)
        self.quiet(game)
        game.player.pos.update(ARENA_WIDTH - 100, ARENA_HEIGHT - 100)
        self.advance(game, 1 / 60)
        announced = game.boss_spawn_pos.copy()
        self.assertLessEqual(announced.distance_to(game.player.pos), BOSS_MAX_SPAWN_DISTANCE)
        self.advance(game, 4.9, (-1, 0))
        self.assertEqual(game.boss_spawn_pos, announced)
        self.advance(game, .1)
        self.assertEqual(game.boss.dash_origin, announced)

    def test_normal_enemy_cap_counts_pending_spawns(self):
        game = self.fresh()
        self.quiet(game)
        game.player.invulnerable = 1000
        for i in range(ENEMY_LIMIT - 1):
            game.spawn_enemy("guard", pygame.Vector2(20 + i % 10 * 20, 20 + i // 10 * 20))
        game._queue_spawn("guard")
        game._queue_spawn("runner")
        self.assertEqual(len(game.spawn_warnings), 1)
        self.advance(game, 2)
        normal = sum(enemy.kind != "boss" and enemy.alive for enemy in game.enemies)
        self.assertEqual(normal + len(game.spawn_warnings), ENEMY_LIMIT)

    def test_endless_batches_ramp_up_and_new_enemies_get_stronger(self):
        game = Game(seed=123)

        def spawn_at(elapsed):
            game.start(start_time=elapsed, endless=True)
            self.quiet(game)
            slots = game._spawn_slots()
            game._spawn_timer = 0
            self.advance(game, 1 / 60)
            enemy = game.spawn_enemy("guard", (200, 200))
            return slots, len(game.spawn_warnings), enemy

        early_slots, early_count, early_enemy = spawn_at(120)
        late_slots, late_count, late_enemy = spawn_at(600)
        self.assertGreater(late_slots, early_slots)
        self.assertGreater(late_count, early_count)
        for stat in ("hp", "max_hp", "damage", "speed"):
            self.assertGreater(getattr(late_enemy, stat), getattr(early_enemy, stat), stat)
        early_interval, _, early_weights = endless_wave(2)
        late_interval, _, late_weights = endless_wave(10)
        self.assertLess(late_interval, early_interval)
        for enemy_index in (1, 2):
            self.assertGreater(late_weights[enemy_index] / sum(late_weights),
                               early_weights[enemy_index] / sum(early_weights))

    def test_endless_passes_standard_boss_and_time_limit_then_records_death(self):
        game = Game(seed=123)
        game.start(start_time=384.99, endless=True)
        self.advance(game, 1 / 60)
        self.assertFalse(game.boss_warning)
        game.start(start_time=479.99, endless=True)
        self.advance(game, 1 / 30)
        self.assertEqual(game.state, "playing")
        self.assertGreater(game.elapsed, 480)
        self.assertIsNone(game.boss)
        game.player.hp = 0
        self.advance(game, 1 / 60)
        self.assertEqual(game.state, "result")
        self.assertEqual(game.result_reason, "death")
        self.assertEqual(game.result_time, game.elapsed)
        self.assertGreater(game.result_time, 480)

    def test_boss_victory_and_timeout_are_distinct(self):
        game = self.fresh(start_time=390)
        self.advance(game, 1 / 60)
        self.assertIsNotNone(game.boss)
        game.damage_enemy(game.boss, 10000)
        self.advance(game, 1 / 60)
        self.assertEqual(game.state, "result")
        self.assertEqual(game.result_reason, "boss")

        game.start(start_time=479.99)
        game.player.invulnerable = 100
        self.advance(game, 1 / 60)
        self.assertEqual(game.state, "result")
        self.assertEqual(game.result_reason, "survived")
        self.assertAlmostEqual(game.result_time, 480, places=4)

    def test_same_step_outcome_priority_death_then_boss_then_timeout(self):
        game = self.fresh(start_time=479.99)
        self.advance(game, 1 / 60)
        # Prepare one active simulation step with all three terminal conditions.
        game.state = "playing"
        game.elapsed = 479.99
        game.player.hp = 0
        if game.boss is not None:
            game.damage_enemy(game.boss, 10000)
        self.advance(game, 1 / 60)
        self.assertEqual(game.result_reason, "death")

        game = self.fresh(start_time=479.98)
        self.advance(game, 1 / 60)
        self.assertIsNotNone(game.boss)
        game.damage_enemy(game.boss, 10000)
        self.advance(game, 1 / 60)
        self.assertEqual(game.result_reason, "boss")

    def test_restart_clears_build_progress_and_transient_entities(self):
        game = self.fresh(start_time=389)
        game.player.shields = 7
        game.player.power = 12
        game.player.weapons = {"pulse": 4, "orbit": 4}
        game.player.passives = {"stride": 2, "magnet": 2}
        game.player.hp = 1
        game.kills = 72
        game.hearts.append(Heart(game.player.pos.copy()))
        game.add_xp(15)
        game.start(start_time=0)
        self.assertEqual(game.elapsed, 0)
        self.assertEqual(game.player.hp, 100)
        self.assertEqual(game.player.max_hp, 100)
        self.assertEqual(game.player.shields, 0)
        self.assertEqual(game.player.power, 0)
        self.assertEqual(game.player.weapons, {"pulse": 1})
        self.assertEqual(game.player.passives, {"stride": 0, "magnet": 0})
        self.assertEqual(game.kills, 0)
        self.assertEqual(game.level, 1)
        self.assertEqual(game.xp, 0)
        self.assertEqual(game.choices, [])
        self.assertEqual(game.gems, [])
        self.assertEqual(game.hearts, [])
        self.assertEqual(game.bullets, [])
        self.assertIsNone(game.boss)
        self.assertEqual(len(game.spawn_warnings), 3)

    def test_ready_pulse_waits_for_nearest_target(self):
        game = self.fresh()
        game.enemies.clear()
        game.spawn_warnings.clear()
        game.weapon_system.update(game, 10)
        self.assertEqual(len(game.bullets), 0)
        self.assertEqual(game.weapon_system.cooldown_fraction("pulse", game.player), 0)
        game.spawn_enemy("guard", game.player.pos + pygame.Vector2(200, 0))
        game.spawn_enemy("guard", game.player.pos + pygame.Vector2(0, 100))
        game.weapon_system.update(game, 0)
        self.assertEqual(len(game.bullets), 1)
        self.assertAlmostEqual(game.bullets[0].velocity.x, 0)
        self.assertGreater(game.bullets[0].velocity.y, 0)

    def test_swept_piercing_hits_front_to_back_only_twice(self):
        game = self.fresh()
        self.quiet(game)
        # Deliberately append the distant target first to test collision ordering.
        far = game.spawn_enemy("guard", pygame.Vector2(600, 270))
        near = game.spawn_enemy("guard", pygame.Vector2(200, 270))
        middle = game.spawn_enemy("guard", pygame.Vector2(400, 270))
        game.bullets.append(Bullet(pygame.Vector2(0, 270), pygame.Vector2(1000, 0), near.max_hp, 2))
        game.weapon_system.update(game, .8)
        self.assertFalse(near.alive)
        self.assertFalse(middle.alive)
        self.assertTrue(far.alive)
        self.assertEqual(game.kills, 2)
        self.assertEqual(len(game.bullets), 0)

    def test_same_projectile_never_hits_an_enemy_twice(self):
        game = self.fresh()
        self.quiet(game)
        enemy = game.spawn_enemy("guard", pygame.Vector2(800, 270))
        game.bullets.append(Bullet(enemy.pos.copy(), pygame.Vector2(0, 0), 12, 2))
        game.weapon_system.update(game, .1)
        game.weapon_system.update(game, .1)
        self.assertEqual(enemy.hp, enemy.max_hp - 12)
        self.assertEqual(game.bullets[0].remaining_hits, 1)
        self.assertEqual(game.bullets[0].hit_ids, {enemy.uid})

    def test_orbit_blades_share_one_per_enemy_hit_cooldown(self):
        game = self.fresh()
        self.quiet(game)
        game.player.weapons = {"orbit": 2}
        positions = game.weapon_system.blade_positions(game.player, game.elapsed)
        self.assertEqual(len(positions), 2)
        enemy = game.spawn_enemy("guard", positions[0])
        game.weapon_system.update(game, 0)
        self.assertEqual(enemy.hp, enemy.max_hp - 10)
        enemy.pos = positions[1].copy()
        game.weapon_system.update(game, 0)
        self.assertEqual(enemy.hp, enemy.max_hp - 10)
        enemy.blade_cooldown = 0
        game.weapon_system.update(game, 0)
        self.assertEqual(enemy.hp, enemy.max_hp - 20)

    def test_shock_hits_each_enemy_once_and_respects_cooldown(self):
        game = self.fresh()
        self.quiet(game)
        game.player.weapons = {"shock": 1}
        game.player.power = 3
        inside = game.spawn_enemy("guard", game.player.pos + pygame.Vector2(50, 0))
        outside = game.spawn_enemy("guard", game.player.pos + pygame.Vector2(130, 0))
        game.weapon_system.update(game, 0)
        game.weapon_system.cooldowns["shock"] = 0
        game.weapon_system.update(game, 0)
        game.weapon_system.update(game, 0)
        self.assertEqual(inside.hp, inside.max_hp - 15)
        self.assertEqual(outside.hp, outside.max_hp)

    def test_boss_telegraph_locks_direction_and_dash_has_fixed_length(self):
        game = self.fresh()
        self.quiet(game)
        game.player.pos = pygame.Vector2(750, 270)
        game.player.invulnerable = 100
        boss = game.spawn_enemy("boss", pygame.Vector2(300, 270))
        boss.phase_timer = 1 / 60
        self.advance(game, 1 / 60)
        self.assertEqual(boss.phase, "telegraph")
        locked = boss.dash_direction.copy()
        origin = boss.pos.copy()
        game.player.pos = pygame.Vector2(200, 100)
        self.advance(game, .9)
        self.assertEqual(boss.phase, "dash")
        self.assertEqual(boss.pos, origin)
        self.assertEqual(boss.dash_direction, locked)
        self.advance(game, 22 / 60)
        self.assertEqual(boss.phase, "recover")
        self.assertAlmostEqual(boss.pos.distance_to(origin), 220, places=5)
        stopped = boss.pos.copy()
        self.advance(game, .9)
        self.assertEqual(boss.pos, stopped)

    def test_final_frame_moves_only_until_eight_minutes(self):
        game = self.fresh(start_time=479.995)
        self.quiet(game)
        origin = game.player.pos.copy()
        game.update(1 / 30, pygame.Vector2(1, 0))
        self.assertEqual(game.state, "result")
        self.assertEqual(game.result_reason, "survived")
        self.assertEqual(game.elapsed, 480)
        self.assertAlmostEqual(game.player.pos.x - origin.x, .005 * 190, places=6)

    def test_wave_boundaries_use_the_new_stage_despite_float_roundoff(self):
        for index, end in enumerate((60, 180, 300, 390)):
            self.assertEqual(wave_at(end - 1e-11), WAVES[index + 1])
            self.assertEqual(wave_at(end - .01), WAVES[index])


if __name__ == "__main__":
    unittest.main()
