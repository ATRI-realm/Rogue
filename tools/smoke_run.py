"""Repeatable autonomous playthroughs through the ordinary Game API.

The bot only sends movement and selects offered cards: it never grants health,
experience, damage or equipment. This is a regression aid, not a human playtest.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
from config import ARENA_HEIGHT, ARENA_WIDTH, BOSS_DASH_DISTANCE, BOSS_WARNING_TIME
from game import Game


def choose_card(game: Game, build: str, strategy: str = "boss") -> int:
    second = "orbit" if build == "orbit" else "shock"
    priorities = {
        "pulse": 80 if game.player.weapons.get("pulse", 0) < 3 else 65,
        second: 70,
        "stride": 55,
        "magnet": 60,
        "power": 45,
        "shield": 35,
        "fortify": 30 if game.player.hp > 65 else 75,
    }
    if strategy == "timer":
        priorities = {"orbit": 110, "stride": 100, "magnet": 95, "shield": 90, "fortify": 85,
                      "shock": 60, "pulse": 5, "power": 0}
    return max(range(len(game.choices)), key=lambda i: priorities.get(game.choices[i].key, -10))


def bot_movement(game: Game) -> pygame.Vector2:
    player = game.player
    if game.gems:
        goal = min(game.gems, key=lambda gem: player.pos.distance_squared_to(gem.pos)).pos
    else:
        goal = pygame.Vector2(ARENA_WIDTH / 2 + 440 * math.cos(game.elapsed * .16),
                              ARENA_HEIGHT / 2 + 260 * math.sin(game.elapsed * .16))
    delta = goal - player.pos
    candidates = [pygame.Vector2(math.cos(i * math.tau / 24), math.sin(i * math.tau / 24))
                  for i in range(24)]
    if delta.length_squared():
        candidates.append(delta.normalize())
    nearby = [e for e in game.enemies if e.alive and e.pos.distance_squared_to(player.pos) < 260 ** 2]
    if not nearby:
        candidates.append(pygame.Vector2())
    best_score = float("inf")
    best = pygame.Vector2()
    for heading in candidates:
        projected = player.pos + heading * player.speed * .35
        game._clamp_position(projected, player.radius)
        score = projected.distance_to(goal)
        score += max(0, heading.length() * player.speed * .35 - projected.distance_to(player.pos)) * 5
        for enemy in nearby:
            pursuit = player.pos - enemy.pos
            predicted = enemy.pos.copy()
            if pursuit.length_squared():
                predicted += pursuit.normalize() * enemy.speed * .25
            separation = projected.distance_to(predicted) - player.radius - enemy.radius
            score += max(0, 75 - separation) ** 2 * .09
            if separation < 6:
                score += 2000
            if enemy.kind == "boss" and enemy.phase in ("telegraph", "dash"):
                # Keep the predicted point away from the locked dash segment.
                line_start = enemy.dash_origin
                line_delta = enemy.dash_direction * BOSS_DASH_DISTANCE
                t = max(0, min(1, (projected - line_start).dot(line_delta) / line_delta.length_squared()))
                line_distance = projected.distance_to(line_start + line_delta * t)
                score += max(0, 70 - line_distance) ** 2 * .2
        score += max(0, 45 - projected.x) * 2
        score += max(0, projected.x - (ARENA_WIDTH - 45)) * 2
        score += max(0, 45 - projected.y) * 2
        score += max(0, projected.y - (ARENA_HEIGHT - 45)) * 2
        if score < best_score:
            best_score, best = score, heading
    return best


def timer_movement(game: Game) -> pygame.Vector2:
    """Leave the signalled area before arrival, then kite outside gun range."""
    if game.elapsed < BOSS_WARNING_TIME:
        return bot_movement(game)
    player = game.player
    boss_pos = game.boss.pos if game.boss is not None else game.boss_spawn_pos
    right, bottom = ARENA_WIDTH - 48, ARENA_HEIGHT - 48
    corners = [pygame.Vector2(48, 48), pygame.Vector2(right, 48),
               pygame.Vector2(right, bottom), pygame.Vector2(48, bottom)]
    if not hasattr(game, "_bot_waypoint"):
        game._bot_waypoint = max(range(4), key=lambda i: corners[i].distance_to(boss_pos))
    if player.pos.distance_to(corners[game._bot_waypoint]) < 65:
        game._bot_waypoint = (game._bot_waypoint + 1) % 4
    goal = corners[game._bot_waypoint]
    candidates = [pygame.Vector2(math.cos(i * math.tau / 48), math.sin(i * math.tau / 48))
                  for i in range(48)]
    candidates.append(pygame.Vector2())
    nearby = [e for e in game.enemies if e.alive and e.kind != "boss"
              and e.pos.distance_squared_to(player.pos) < 220 ** 2]
    best_score, best = float("inf"), pygame.Vector2()
    for heading in candidates:
        projected = player.pos + heading * player.speed * .65
        game._clamp_position(projected, player.radius)
        distance = projected.distance_to(boss_pos)
        score = projected.distance_to(goal)
        score += max(0, 100 - distance) ** 2
        for enemy in nearby:
            separation = projected.distance_to(enemy.pos) - enemy.radius - player.radius
            score += max(0, 75 - separation) ** 2 * .1
        # Retain a route along the walls instead of getting wedged in a corner.
        score += max(0, 38 - projected.x) * 3
        score += max(0, projected.x - (ARENA_WIDTH - 38)) * 3
        score += max(0, 38 - projected.y) * 3
        score += max(0, projected.y - (ARENA_HEIGHT - 38)) * 3
        if score < best_score:
            best_score, best = score, heading
    return best


def play(seed: int, build: str, render: bool = True, strategy: str = "boss") -> dict:
    game = Game(seed=seed)
    if game.state != "title":
        raise AssertionError("Normal startup must show the title page")
    game.start(start_time=0)
    renderer = None
    if render:
        from ui import HEIGHT, WIDTH, Renderer
        screen = pygame.display.set_mode((WIDTH, HEIGHT))
        renderer = Renderer(screen)
    first_upgrade = None
    weapons_at_boss = None
    max_frame = 0
    samples = 0
    minimum_hp = game.player.hp
    frame = 0
    movement = pygame.Vector2()
    wall_started = time.perf_counter()
    while game.state != "result" and frame < 60 * 481:
        if game.state == "upgrade":
            if first_upgrade is None:
                first_upgrade = game.elapsed
            game.choose_upgrade(choose_card(game, build, strategy))
            continue
        if frame % 6 == 0:
            movement = (pygame.Vector2() if strategy == "idle" else
                        timer_movement(game) if strategy == "timer" else bot_movement(game))
        timestamp = time.perf_counter()
        game.update(1 / 60, movement)
        # Render periodically while keeping the full 60 Hz simulation. The
        # measured samples include an entire draw, not just the update alone.
        if renderer and frame % 6 == 0:
            renderer.render(game)
            pygame.display.flip()
            max_frame = max(max_frame, time.perf_counter() - timestamp)
            samples += 1
        minimum_hp = min(minimum_hp, game.player.hp)
        if weapons_at_boss is None and game.elapsed >= 390 - 1e-6:
            weapons_at_boss = dict(game.player.weapons)
        frame += 1
    if game.state != "result":
        raise AssertionError("A normal run did not reach a result by 8:01")
    return {
        "seed": seed,
        "preferred_build": "pulse + " + build,
        "strategy": strategy,
        "first_upgrade_seconds": round(first_upgrade, 3) if first_upgrade is not None else None,
        "weapons_at_6_30": weapons_at_boss,
        "result": game.result_reason,
        "survival_seconds": round(game.result_time, 3),
        "kills": game.kills,
        "level": game.level,
        "final_weapons": dict(game.player.weapons),
        "minimum_hp": minimum_hp,
        "boss_hp_at_end": game.boss.hp if game.boss is not None else None,
        "minimum_equivalent_fps": round(1 / max_frame, 2) if max_frame else None,
        "measured_draw_frames": samples,
        "wall_seconds": round(time.perf_counter() - wall_started, 3),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--no-render", action="store_true")
    parser.add_argument("--strategy", choices=("boss", "timer", "idle"), default="boss")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    pygame.init()
    results = []
    for index in range(args.runs):
        result = play(args.seed + index, "orbit" if index % 2 == 0 else "shock", not args.no_render, args.strategy)
        results.append(result)
        print(json.dumps(result, ensure_ascii=False), flush=True)
    pygame.quit()
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps({"mode": "automated movement; no rule overrides", "runs": results},
                                         ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
