"""Automatic weapons and swept weapon collision for 最后八分钟.

Cooldowns advance only when ``WeaponSystem.update`` is called by the combat
simulation, so pausing and selecting an upgrade freeze every weapon together.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from pygame.math import Vector2

from config import (
    BLADE_ATTACK_RANGE, BLADE_HIT_COOLDOWN, BLADE_RADIUS, BLADE_RETURN_SPEED,
    BLADE_SPEED, BULLET_LIFETIME, BULLET_SPEED, ORBIT_RADIUS,
    PULSE_LASER_DURATION, PULSE_LASER_LENGTH, PULSE_LASER_RADIUS, PULSE_RANGE,
    WEAPON_MAX_LEVEL, orbit_stats, pulse_stats, shock_stats,
)
from entities import Blade, Bullet, Effect, LaserBeam

if TYPE_CHECKING:
    from entities import Enemy, Player
    from game import Game


WEAPON_NAMES = {"pulse": "脉冲枪", "orbit": "环绕刃", "shock": "震荡环"}


def weapon_description(weapon_id: str, level: int) -> str:
    """Short, current-level stat summary for the HUD and final build."""
    if weapon_id == "pulse":
        damage, interval, hits = pulse_stats(level)
        if level == WEAPON_MAX_LEVEL:
            return f"{damage:g} 伤害 · {PULSE_LASER_DURATION:g} 秒激光 · 无限贯穿"
        return f"{damage:g} 伤害 · {interval:g} 秒 · {hits} 个目标"
    if weapon_id == "orbit":
        damage, _, count = orbit_stats(level)
        return f"{count} 枚刀刃 · {damage:g} 伤害 · {BLADE_ATTACK_RANGE:g} 范围追击"
    if weapon_id == "shock":
        damage, interval, radius = shock_stats(level)
        return f"{damage:g} 伤害 · {radius:g} 范围 · {interval:g} 秒"
    raise KeyError(weapon_id)


def _segment_hit_fraction(start: Vector2, end: Vector2, center: Vector2, radius: float) -> float | None:
    """Earliest segment/circle intersection, including a start inside a circle.

    Sorting by the contact fraction makes piercing projectiles consume their
    allowed hits from front to back, independent of enemy list order.
    """
    offset = start - center
    radius_squared = radius * radius
    if offset.length_squared() <= radius_squared:
        return 0.0
    delta = end - start
    a = delta.length_squared()
    if a < 1e-12:
        return None
    b = 2.0 * offset.dot(delta)
    c = offset.length_squared() - radius_squared
    discriminant = b * b - 4.0 * a * c
    if discriminant < 0.0:
        return None
    hit = (-b - math.sqrt(discriminant)) / (2.0 * a)
    return hit if 0.0 <= hit <= 1.0 else None


class WeaponSystem:
    """Stateful clocks; player weapon levels remain the source of truth."""

    def __init__(self) -> None:
        self.cooldowns: dict[str, float] = {"pulse": 0.0}
        self._known_weapons: set[str] = {"pulse"}
        self._levels: dict[str, int] = {"pulse": 1}
        self._elapsed = 0.0
        self.blades: list[Blade] = []

    def cooldown_fraction(self, weapon_id: str, player: Player) -> float:
        """Remaining cooldown in [0, 1]; orbit blades attack continuously."""
        level = player.weapons.get(weapon_id, 0)
        if not level:
            return 0.0
        if weapon_id == "orbit":
            return 0.0
        interval = pulse_stats(level)[1] if weapon_id == "pulse" else shock_stats(level)[1]
        default = interval if weapon_id == "shock" else 0.0
        return max(0.0, min(1.0, self.cooldowns.get(weapon_id, default) / interval))

    def blade_positions(self, player: Player, elapsed: float) -> list[Vector2]:
        """Actual simulation positions, including blades attacking or returning."""
        level = player.weapons.get("orbit", 0)
        if not level:
            return []
        if len(self.blades) == orbit_stats(level)[2]:
            return [blade.pos.copy() for blade in self.blades]
        return self._orbit_positions(player, elapsed)

    @staticmethod
    def _orbit_positions(player: Player, elapsed: float) -> list[Vector2]:
        level = player.weapons["orbit"]
        _, period, count = orbit_stats(level)
        angle = elapsed * math.tau / period
        return [player.pos + Vector2(math.cos(angle + math.tau * index / count),
                                     math.sin(angle + math.tau * index / count)) * ORBIT_RADIUS
                for index in range(count)]

    def update(self, game: Game, dt: float) -> None:
        player = game.player
        self._elapsed = game.elapsed
        for weapon_id in player.weapons:
            level = player.weapons[weapon_id]
            if weapon_id not in self._known_weapons:
                self._known_weapons.add(weapon_id)
                self.cooldowns[weapon_id] = shock_stats(level)[1] if weapon_id == "shock" else 0.0
            elif level != self._levels.get(weapon_id, level) and weapon_id in self.cooldowns:
                previous_level = self._levels[weapon_id]
                if weapon_id == "pulse":
                    self.cooldowns[weapon_id] *= pulse_stats(level)[1] / pulse_stats(previous_level)[1]
                elif weapon_id == "shock":
                    self.cooldowns[weapon_id] *= shock_stats(level)[1] / shock_stats(previous_level)[1]
            self._levels[weapon_id] = level
            if weapon_id in self.cooldowns:
                self.cooldowns[weapon_id] -= dt

        self._fire_pulse(game)
        self._update_projectiles(game, dt)
        self._update_lasers(game, dt)
        self._update_blades(game, dt)
        self._fire_shock(game)

    def _fire_pulse(self, game: Game) -> None:
        player = game.player
        level = player.weapons.get("pulse", 0)
        if not level or self.cooldowns.get("pulse", 0.0) > 1e-9:
            return
        targets = [enemy for enemy in game.enemies
                   if enemy.alive and enemy.pos.distance_squared_to(player.pos) <= PULSE_RANGE * PULSE_RANGE]
        if not targets:
            # Idle time never creates a backlog, and never spends a ready shot.
            self.cooldowns["pulse"] = 0.0
            return
        target = min(targets, key=lambda enemy: (enemy.pos.distance_squared_to(player.pos), enemy.uid))
        direction = target.pos - player.pos
        if direction.length_squared() < 1e-12:
            direction = Vector2(1.0, 0.0)
        else:
            direction = direction.normalize()
        damage, interval, hits = pulse_stats(level)
        if level == WEAPON_MAX_LEVEL:
            game.sound_events.add("laser")
            game.lasers.append(LaserBeam(
                pos=player.pos.copy(), direction=direction, damage=damage + player.power,
                length=PULSE_LASER_LENGTH, radius=PULSE_LASER_RADIUS,
                duration=PULSE_LASER_DURATION, max_duration=PULSE_LASER_DURATION))
        else:
            game.sound_events.add("pulse")
            game.bullets.append(Bullet(pos=player.pos.copy(), velocity=direction * BULLET_SPEED,
                                       damage=damage + player.power, remaining_hits=hits,
                                       radius=4.0, ttl=BULLET_LIFETIME))
        game.effects.append(Effect(kind="muzzle", pos=player.pos + direction * (player.radius + 5),
                                   duration=0.09, max_duration=0.09, radius=8.0))
        # Preserve fractional overshoot to keep the cadence independent of FPS.
        self.cooldowns["pulse"] = self.cooldowns.get("pulse", 0.0) + interval

    def _update_projectiles(self, game: Game, dt: float) -> None:
        survivors: list[Bullet] = []
        for bullet in game.bullets:
            if bullet.remaining_hits <= 0 or bullet.ttl <= 0:
                continue
            start = bullet.pos.copy()
            travel_dt = min(dt, bullet.ttl)
            end = start + bullet.velocity * travel_dt
            contacts = []
            for enemy in game.enemies:
                if not enemy.alive or enemy.uid in bullet.hit_ids:
                    continue
                fraction = _segment_hit_fraction(start, end, enemy.pos, enemy.radius + bullet.radius)
                if fraction is not None:
                    contacts.append((fraction, enemy.uid, enemy))
            contacts.sort(key=lambda contact: (contact[0], contact[1]))
            for fraction, _, enemy in contacts:
                if not enemy.alive:
                    continue
                bullet.hit_ids.add(enemy.uid)
                game.damage_enemy(enemy, bullet.damage)
                bullet.remaining_hits -= 1
                if bullet.remaining_hits <= 0:
                    bullet.pos = start.lerp(end, fraction)
                    break
            if bullet.remaining_hits > 0:
                bullet.pos = end
            bullet.ttl -= dt
            if bullet.ttl > 0 and bullet.remaining_hits > 0:
                survivors.append(bullet)
        game.bullets = survivors

    def _update_lasers(self, game: Game, dt: float) -> None:
        survivors: list[LaserBeam] = []
        for beam in game.lasers:
            if beam.duration <= 1e-9:
                continue
            beam.pos = game.player.pos.copy()
            end = beam.pos + beam.direction * beam.length
            # One hit per enemy per burst, even if it stays inside the beam.
            # Continue checking each step so enemies can enter an active laser.
            for enemy in game.enemies:
                if not enemy.alive or enemy.uid in beam.hit_ids:
                    continue
                if _segment_hit_fraction(beam.pos, end, enemy.pos, enemy.radius + beam.radius) is not None:
                    beam.hit_ids.add(enemy.uid)
                    game.damage_enemy(enemy, beam.damage)
            beam.duration -= dt
            if beam.duration > 1e-9:
                survivors.append(beam)
        game.lasers = survivors

    def _blade_target(self, game: Game, claimed: set[int]) -> Enemy | None:
        candidates = [enemy for enemy in game.enemies
                      if enemy.alive and enemy.blade_cooldown <= 1e-9
                      and enemy.pos.distance_squared_to(game.player.pos)
                      <= (BLADE_ATTACK_RANGE + enemy.radius) ** 2]
        if not candidates:
            return None
        return min(candidates, key=lambda enemy: (
            enemy.uid in claimed, enemy.pos.distance_squared_to(game.player.pos), enemy.uid))

    @staticmethod
    def _move_blade(blade: Blade, destination: Vector2, speed: float, dt: float) -> bool:
        delta = destination - blade.pos
        distance = delta.length()
        if distance <= speed * dt + 1e-9:
            blade.velocity = delta / dt if dt > 0 else Vector2()
            blade.pos = destination.copy()
            return True
        blade.velocity = delta * (speed / distance)
        blade.pos += blade.velocity * dt
        return False

    def _update_blades(self, game: Game, dt: float) -> None:
        player = game.player
        level = player.weapons.get("orbit", 0)
        if not level:
            self.blades.clear()
            return
        damage = orbit_stats(level)[0] + player.power
        slots = self._orbit_positions(player, game.elapsed)
        self.blades = self.blades[:len(slots)]
        for index in range(len(self.blades), len(slots)):
            self.blades.append(Blade(pos=slots[index].copy()))
        enemies_by_id = {enemy.uid: enemy for enemy in game.enemies if enemy.alive}
        claimed = {blade.target_id for blade in self.blades
                   if blade.phase == "attack" and blade.target_id is not None}
        for index, blade in enumerate(self.blades):
            start = blade.pos.copy()
            blade.velocity = Vector2()
            if blade.phase == "orbit":
                blade.pos = slots[index].copy()
                target = self._blade_target(game, claimed)
                if target is not None:
                    blade.phase = "attack"
                    game.sound_events.add("orbit")
                    blade.target_id = target.uid
                    claimed.add(target.uid)
            if blade.phase == "attack":
                target = enemies_by_id.get(blade.target_id)
                if (target is None or not target.alive
                        or target.pos.distance_squared_to(player.pos)
                        > (BLADE_ATTACK_RANGE + target.radius) ** 2):
                    blade.phase = "return"
                    blade.target_id = None
                else:
                    arrived = self._move_blade(blade, target.pos, BLADE_SPEED, dt)
                    if arrived:
                        blade.phase = "return"
                        blade.target_id = None
            elif blade.phase == "return":
                if self._move_blade(blade, slots[index], BLADE_RETURN_SPEED, dt):
                    blade.phase = "orbit"
            contacts = []
            for enemy in game.enemies:
                if not enemy.alive or enemy.blade_cooldown > 1e-9:
                    continue
                fraction = _segment_hit_fraction(start, blade.pos, enemy.pos, enemy.radius + BLADE_RADIUS)
                if fraction is not None:
                    contacts.append((fraction, enemy.uid, enemy))
            contacts.sort(key=lambda contact: (contact[0], contact[1]))
            for fraction, _, enemy in contacts:
                enemy.blade_cooldown = BLADE_HIT_COOLDOWN
                game.damage_enemy(enemy, damage)
                if blade.phase == "attack":
                    blade.pos = start.lerp(blade.pos, fraction)
                    blade.phase = "return"
                    blade.target_id = None
                    break

    def _fire_shock(self, game: Game) -> None:
        player = game.player
        level = player.weapons.get("shock", 0)
        if not level or self.cooldowns.get("shock", 0.0) > 1e-9:
            return
        damage, interval, radius = shock_stats(level)
        game.sound_events.add("shock")
        for enemy in game.enemies:
            if enemy.alive and enemy.pos.distance_squared_to(player.pos) <= (radius + enemy.radius) ** 2:
                game.damage_enemy(enemy, damage + player.power)
        game.effects.append(Effect(kind="shock", pos=player.pos.copy(), duration=0.42,
                                   max_duration=0.42, radius=radius))
        self.cooldowns["shock"] += interval
