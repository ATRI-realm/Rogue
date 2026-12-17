"""Deterministic game simulation, independent of the window and event loop."""

import math
import random

from pygame.math import Vector2

from camera import Camera
from config import (
    ARENA_HEIGHT, ARENA_WIDTH, BOSS_CHASE_TIME, BOSS_DASH_DISTANCE,
    BOSS_DASH_SPEED, BOSS_MAX_SPAWN_DISTANCE, BOSS_MIN_SPAWN_DISTANCE,
    BOSS_RECOVERY_TIME, BOSS_SPAWN_TIME, BOSS_TELEGRAPH_TIME, BOSS_WARNING_TIME,
    ENDLESS_DAMAGE_PER_STAGE, ENDLESS_HEALTH_PER_STAGE, ENDLESS_SPEED_BONUS,
    ENDLESS_STAGE_DURATION, ENEMY_LIMIT, ENEMY_STATS, HEART_DROP_CHANCE,
    HEART_HEALING, HIT_PROTECTION, MAX_SIMULATION_STEP, MIN_SPAWN_DISTANCE,
    OFFSCREEN_SPAWN_CHANCE, OFFSCREEN_SPAWN_DISTANCE, ROUND_DURATION,
    THIRD_WEAPON_UNLOCK_LEVEL, VISIBLE_SPAWN_DISTANCE, WEAPON_SLOTS,
    endless_wave, experience_needed, wave_at,
)
from entities import Effect, Enemy, Gem, Heart, Player, SpawnWarning
from upgrades import apply_upgrade, draw_choices
from weapons import WeaponSystem


def segment_distance_squared(point, start, end):
    segment = end - start
    if segment.length_squared() == 0:
        return point.distance_squared_to(start)
    t = max(0.0, min(1.0, (point - start).dot(segment) / segment.length_squared()))
    return point.distance_squared_to(start + segment * t)


class Game:
    def __init__(self, seed=None, start_time=0.0):
        self.seed = seed
        self.debug_start_time = start_time
        self.start(start_time)
        self.return_to_title()

    def start(self, start_time=None, *, endless=False):
        """A restart creates every piece of mutable run state afresh."""
        if start_time is None:
            start_time = 0.0 if endless else self.debug_start_time
        self.endless = endless
        self.rng = random.Random(self.seed)
        self.loot_rng = random.Random(f"hearts:{self.seed}" if self.seed is not None else None)
        self.player = Player()
        self.enemies = []
        self.bullets = []
        self.lasers = []
        self.gems = []
        self.hearts = []
        self.spawn_warnings = []
        self.effects = []
        # One cue per kind per rendered frame, even across many simulation steps.
        self.sound_events = set()
        self.weapon_system = WeaponSystem()
        self.elapsed = float(start_time)
        self.kills = 0
        self.level = 1
        self.xp = 0
        self.choices = []
        self.result_reason = None
        self.result_time = 0.0
        self.boss = None
        self.boss_spawned = False
        self.boss_spawn_pos = None
        self._boss_announced = False
        self._next_uid = 1
        self._spawn_timer = self._spawn_wave()[0]
        self._paused_from = "playing"
        self.state = "playing"
        # The debug chapter is a fresh Lv1 run at 6:25, useful for boss testing.
        for offscreen in (False, True, False):
            self._queue_spawn("wanderer", offscreen)
        self._update_boss_arrival()

    @property
    def xp_needed(self):
        return experience_needed(self.level)

    @property
    def weapon_slots(self):
        return WEAPON_SLOTS + int(self.level >= THIRD_WEAPON_UNLOCK_LEVEL)

    @property
    def boss_warning(self):
        return not self.endless and BOSS_WARNING_TIME <= self.elapsed < BOSS_SPAWN_TIME and not self.boss_spawned

    @property
    def remaining(self):
        return max(0.0, ROUND_DURATION - self.elapsed)

    @property
    def endless_stage(self):
        return int((self.elapsed + 1e-9) / ENDLESS_STAGE_DURATION)

    def toggle_pause(self):
        if self.state in ("playing", "upgrade"):
            self._paused_from = self.state
            self.state = "paused"
        elif self.state == "paused":
            self.state = self._paused_from

    def return_to_title(self):
        self.state = "title"
        self.sound_events.clear()

    def choose_upgrade(self, index):
        if self.state != "upgrade" or not 0 <= index < len(self.choices):
            return False
        apply_upgrade(self.player, self.choices[index], weapon_slots=self.weapon_slots)
        self.sound_events.add("card")
        self.choices = []
        self.state = "playing"
        self._offer_upgrade()
        return True

    def add_xp(self, amount):
        self.xp += amount
        if self.state == "playing":
            self._offer_upgrade()

    def _offer_upgrade(self):
        if self.xp >= self.xp_needed:
            self.xp -= self.xp_needed
            self.level += 1
            self.choices = draw_choices(self.player, self.rng, weapon_slots=self.weapon_slots)
            self.state = "upgrade"
            self.sound_events.add("level_up")

    def spawn_enemy(self, kind, pos):
        enemy = Enemy(self._next_uid, kind, Vector2(pos))
        if self.endless:
            stage = self.endless_stage
            enemy.hp = enemy.max_hp = enemy.max_hp * (1 + ENDLESS_HEALTH_PER_STAGE * stage)
            enemy.damage *= 1 + ENDLESS_DAMAGE_PER_STAGE * stage
            enemy.speed *= 1 + ENDLESS_SPEED_BONUS * stage / (stage + 5)
        self._next_uid += 1
        self.enemies.append(enemy)
        if kind == "boss":
            self.boss = enemy
            self.boss_spawned = True
        return enemy

    def _spawn_position(self, kind, offscreen=False):
        player_pos = self.player.pos
        camera = Camera(player_pos)
        radius = ENEMY_STATS[kind]["radius"]
        if kind == "boss":
            minimum, maximum = BOSS_MIN_SPAWN_DISTANCE, BOSS_MAX_SPAWN_DISTANCE
        else:
            minimum = MIN_SPAWN_DISTANCE
            maximum = OFFSCREEN_SPAWN_DISTANCE if offscreen else VISIBLE_SPAWN_DISTANCE

        fallback = None
        for _ in range(48):
            angle = self.rng.uniform(0, math.tau)
            distance = math.sqrt(self.rng.uniform(minimum ** 2, maximum ** 2))
            pos = player_pos + Vector2(math.cos(angle), math.sin(angle)) * distance
            if not (radius <= pos.x <= ARENA_WIDTH - radius and radius <= pos.y <= ARENA_HEIGHT - radius):
                continue
            if offscreen and not camera.contains(pos, margin=32):
                return pos
            if not offscreen and camera.contains(pos, margin=-32):
                return pos
            fallback = pos

        if offscreen:
            # Near world corners the area outside the camera can be a narrow
            # slice of the spawn ring. Check the furthest point on each axis.
            origin = player_pos.copy()
            self._clamp_position(origin, radius)
            reach = maximum - origin.distance_to(player_pos)
            candidates = []
            for dx, dy in ((-reach, 0), (reach, 0), (0, -reach), (0, reach)):
                pos = origin + (dx, dy)
                self._clamp_position(pos, radius)
                if (not camera.contains(pos, margin=32)
                        and pos.distance_squared_to(player_pos) >= minimum ** 2):
                    candidates.append(pos)
            if candidates:
                return self.rng.choice(candidates)
        if fallback is not None:
            return fallback

        # Moving toward the opposite side along the longer axis leaves room
        # for a safe spawn even when the player is in a corner.
        x = player_pos.x + (minimum if player_pos.x < ARENA_WIDTH / 2 else -minimum)
        return Vector2(x, max(radius, min(ARENA_HEIGHT - radius, player_pos.y)))

    def _spawn_slots(self):
        limit = ENEMY_LIMIT
        if self.endless:
            limit += math.isqrt(100 * self.endless_stage)
        count = sum(e.alive and e.kind != "boss" for e in self.enemies)
        count += sum(w.kind != "boss" for w in self.spawn_warnings)
        return max(0, limit - count)

    def _queue_spawn(self, kind, offscreen=None):
        if self._spawn_slots():
            self._add_spawn_warning(kind, offscreen)

    def _add_spawn_warning(self, kind, offscreen=None):
        if offscreen is None:
            offscreen = self.rng.random() < OFFSCREEN_SPAWN_CHANCE
        self.spawn_warnings.append(SpawnWarning(self._spawn_position(kind, offscreen), kind))

    def _spawn_wave(self):
        if self.endless:
            return endless_wave(self.endless_stage)
        return wave_at(self.elapsed)[1:]

    def _update_spawning(self, dt):
        for warning in self.spawn_warnings[:]:
            warning.remaining -= dt
            if warning.remaining <= 1e-9:
                self.spawn_enemy(warning.kind, warning.pos)
                self.spawn_warnings.remove(warning)
        self._spawn_timer -= dt
        while self._spawn_timer <= 1e-9:
            interval, count, weights = self._spawn_wave()
            slots = self._spawn_slots()
            if self.endless:
                count = min(count, slots)
            for index in range(count):
                # Keep the standard mode's seeded sequence when its cap is full.
                kind = self.rng.choices(("wanderer", "runner", "guard"), weights=weights, k=1)[0]
                if index < slots:
                    self._add_spawn_warning(kind)
            self._spawn_timer += interval

    def _update_boss_arrival(self):
        if self.endless:
            return
        if self.elapsed + 1e-9 >= BOSS_WARNING_TIME and not self._boss_announced:
            self._boss_announced = True
            self.boss_spawn_pos = self._spawn_position("boss")
            if self.elapsed + 1e-9 < BOSS_SPAWN_TIME:
                self.sound_events.add("boss_warning")
            self.effects.append(Effect("announcement", self.boss_spawn_pos.copy(), 5, 5,
                                       text="破阵者正在接近"))
        if self.elapsed + 1e-9 >= BOSS_SPAWN_TIME and not self.boss_spawned:
            self.spawn_enemy("boss", self.boss_spawn_pos)
            self.sound_events.add("boss_spawn")
            self.effects.append(Effect("spawn", self.boss_spawn_pos.copy(), 0.8, 0.8, radius=60))

    def damage_enemy(self, enemy, damage):
        if not enemy.alive:
            return
        enemy.hp -= damage
        if enemy.hp <= 0:
            enemy.hp = 0
            enemy.alive = False
            self.kills += 1
            self.sound_events.add("kill")
            if enemy.xp:
                self.gems.append(Gem(enemy.pos.copy(), enemy.xp))
            chance = HEART_DROP_CHANCE.get(enemy.kind)
            if chance is not None and self.loot_rng.random() < chance:
                pos = enemy.pos.copy()
                pos.x += 24 if pos.x < ARENA_WIDTH / 2 else -24
                self.hearts.append(Heart(pos))
            self.effects.append(Effect("kill", enemy.pos.copy(), 0.25, 0.25,
                                       radius=enemy.radius + 8))
        else:
            self.sound_events.add("hit")
            self.effects.append(Effect("hit", enemy.pos.copy(), 0.1, 0.1,
                                       radius=enemy.radius))

    def apply_player_damage(self, amount):
        if self.player.invulnerable > 1e-9 or self.player.hp <= 0:
            return False
        self.player.invulnerable = HIT_PROTECTION
        if self.player.shields > 0:
            self.player.shields -= 1
            self.sound_events.add("shield")
            self.effects.append(Effect("shield", self.player.pos.copy(), 0.35, 0.35, radius=35))
        else:
            self.player.hp = max(0, self.player.hp - amount)
            self.sound_events.add("damage")
            self.effects.append(Effect("damage", self.player.pos.copy(), 0.3, 0.3, radius=25))
        return True

    def _move_player(self, dt, movement):
        player = self.player
        movement = Vector2(movement)
        if movement:
            horizontal = "right" if movement.x > 0 else "left"
            vertical = "down" if movement.y > 0 else "up"
            x_amount, y_amount = abs(movement.x), abs(movement.y)
            if x_amount > y_amount:
                player.facing = horizontal
            elif y_amount > x_amount:
                player.facing = vertical
            elif player.facing not in (horizontal, vertical):
                # Keep an existing direction when it is part of a diagonal input.
                player.facing = horizontal
        if movement.length_squared() > 1:
            movement.normalize_ip()
        previous = player.pos.copy()
        player.pos += movement * player.speed * dt
        self._clamp_position(player.pos, player.radius)
        if player.pos == previous:
            player.move_time = None
        else:
            player.move_time = (player.move_time or 0.0) + dt

    @staticmethod
    def _clamp_position(pos, radius):
        pos.x = max(radius, min(ARENA_WIDTH - radius, pos.x))
        pos.y = max(radius, min(ARENA_HEIGHT - radius, pos.y))

    def _chase(self, enemy, dt):
        direction = self.player.pos - enemy.pos
        if direction.length_squared() > 0:
            enemy.pos += direction.normalize() * min(direction.length(), enemy.speed * dt)

    def _move_boss(self, enemy, dt):
        enemy.phase_timer -= dt
        if enemy.phase == "chase":
            self._chase(enemy, dt)
            if enemy.phase_timer <= 1e-9:
                enemy.phase = "telegraph"
                enemy.phase_timer = BOSS_TELEGRAPH_TIME
                enemy.dash_origin = enemy.pos.copy()
                direction = self.player.pos - enemy.pos
                enemy.dash_direction = direction.normalize() if direction.length_squared() else Vector2(0, 1)
        elif enemy.phase == "telegraph":
            if enemy.phase_timer <= 1e-9:
                enemy.phase = "dash"
                self.sound_events.add("boss_dash")
                enemy.phase_timer = BOSS_DASH_DISTANCE / BOSS_DASH_SPEED
        elif enemy.phase == "dash":
            # Fixed-step duration and distance stay exact, even at a boundary.
            previous_remaining = enemy.phase_timer + dt
            travel_time = min(dt, max(0.0, previous_remaining))
            enemy.pos += enemy.dash_direction * BOSS_DASH_SPEED * travel_time
            if enemy.phase_timer <= 1e-9:
                enemy.phase = "recover"
                enemy.phase_timer = BOSS_RECOVERY_TIME
        elif enemy.phase == "recover" and enemy.phase_timer <= 1e-9:
            enemy.phase = "chase"
            enemy.phase_timer = BOSS_CHASE_TIME
        self._clamp_position(enemy.pos, enemy.radius)

    def _update_enemies(self, dt):
        for enemy in self.enemies:
            if not enemy.alive:
                continue
            enemy.blade_cooldown = max(0.0, enemy.blade_cooldown - dt)
            previous = enemy.pos.copy()
            if enemy.kind == "boss":
                self._move_boss(enemy, dt)
            else:
                self._chase(enemy, dt)
                self._clamp_position(enemy.pos, enemy.radius)
            # Swept contact catches a boss crossing the player during a dash.
            if segment_distance_squared(self.player.pos, previous, enemy.pos) <= (self.player.radius + enemy.radius) ** 2:
                self.apply_player_damage(enemy.damage)

    def _advance_pickup(self, pickup, dt):
        distance = self.player.pos.distance_to(pickup.pos)
        if distance <= self.player.pickup_radius:
            pickup.attracted = True
        if not pickup.attracted:
            return False
        if distance <= self.player.radius + 5 or distance <= 380 * dt:
            return True
        pickup.pos += (self.player.pos - pickup.pos) / distance * 380 * dt
        return False

    def _update_gems(self, dt):
        collected = 0
        remaining = []
        for gem in self.gems:
            if self._advance_pickup(gem, dt):
                collected += gem.value
            else:
                remaining.append(gem)
        self.gems = remaining
        if collected:
            self.sound_events.add("xp")
            self.add_xp(collected)

    def _update_hearts(self, dt):
        hp = self.player.hp
        max_hp = self.player.max_hp
        if not self.hearts or not 0 < hp < max_hp:
            return
        remaining = []
        for heart in self.hearts:
            if hp < max_hp and self._advance_pickup(heart, dt):
                hp = min(max_hp, hp + HEART_HEALING)
            else:
                remaining.append(heart)
        self.hearts = remaining
        if hp > self.player.hp:
            healed = hp - self.player.hp
            self.player.hp = hp
            self.sound_events.add("heal")
            self.effects.append(Effect("heal", self.player.pos.copy(), 0.6, 0.6, text=f"+{healed:g}"))

    def _resolve_result(self):
        # All three conditions are evaluated together at the end of a step.
        if self.player.hp <= 0:
            self.finish("death")
        elif not self.endless:
            if self.boss_spawned and self.boss is not None and not self.boss.alive:
                self.finish("boss")
            elif self.elapsed + 1e-9 >= ROUND_DURATION:
                self.finish("survived")

    def finish(self, reason):
        if self.state == "result":
            return
        self.state = "result"
        self.sound_events = {"defeat" if reason == "death" else "victory"}
        self.result_reason = reason
        self.result_time = self.elapsed if self.endless else min(ROUND_DURATION, self.elapsed)
        self.choices = []

    def update(self, dt, movement=(0, 0)):
        """Bounded substeps make simulation independent of the render FPS.

        This method intentionally consumes no time in menus, pause or selection.
        If an upgrade opens partway through dt, the unconsumed time is discarded.
        """
        remaining = max(0.0, float(dt))
        while remaining > 1e-10 and self.state == "playing":
            step = min(MAX_SIMULATION_STEP, remaining)
            if not self.endless:
                if self.remaining <= 1e-9:
                    self.elapsed = ROUND_DURATION
                    self._resolve_result()
                    break
                step = min(step, self.remaining)
            remaining -= step
            self.elapsed += step
            self.player.invulnerable = max(0.0, self.player.invulnerable - step)
            for effect in self.effects:
                effect.duration -= step
            self.effects = [effect for effect in self.effects if effect.duration > 0]
            self._move_player(step, movement)
            self._update_boss_arrival()
            self._update_spawning(step)
            self._update_enemies(step)
            self.weapon_system.update(self, step)
            self._update_hearts(step)
            self._update_gems(step)
            self.enemies = [enemy for enemy in self.enemies if enemy.alive]
            self._resolve_result()
