"""Sustain a full normal-enemy population plus the Boss for 30 wall-clock seconds.

This isolates update + drawing costs from the 60 FPS pacing delay. SDL's dummy
driver is useful on CI; pass --visible to measure the development desktop.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import statistics
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")


def run(duration: float = 30, visible: bool = False) -> dict:
    if not visible:
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    import pygame
    from config import ENEMY_LIMIT
    from game import Game
    from ui import HEIGHT, WIDTH, Renderer

    pygame.init()
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    renderer = Renderer(screen)
    game = Game(seed=7601)
    game.start(start_time=400)
    game.enemies.clear()
    game.spawn_warnings.clear()
    # Hold the full normal-enemy population plus one Boss throughout.
    game.player.invulnerable = 1_000_000
    game.player.weapons = {"pulse": 4, "orbit": 4}
    game.player.passives = {"stride": 2, "magnet": 2}
    center = game.player.pos.copy()
    for i in range(ENEMY_LIMIT):
        angle = i * math.tau / ENEMY_LIMIT
        pos = center + (math.cos(angle) * 220, math.sin(angle) * 190)
        enemy = game.spawn_enemy(("wanderer", "runner", "guard")[i % 3], pos)
        enemy.hp = enemy.max_hp = 1_000_000
    boss = game.spawn_enemy("boss", center + (0, -220))
    boss.hp = boss.max_hp = 1_000_000
    timings = []
    clock = pygame.time.Clock()
    started = time.perf_counter()
    while time.perf_counter() - started < duration:
        pygame.event.pump()
        timestamp = time.perf_counter()
        # A small circular route exercises movement, targeting and blade drawing.
        angle = (time.perf_counter() - started) * .7
        game.update(1 / 60, pygame.Vector2(math.cos(angle), math.sin(angle)))
        renderer.render(game)
        pygame.display.flip()
        timings.append((time.perf_counter() - timestamp) * 1000)
        clock.tick(60)
    elapsed = time.perf_counter() - started
    actual_normals = sum(e.kind != "boss" and e.alive for e in game.enemies)
    actual_bosses = sum(e.kind == "boss" and e.alive for e in game.enemies)
    pygame.quit()
    ordered = sorted(timings)
    within = sum(value <= 16.7 for value in timings) / len(timings)
    return {
        "scene": f"{ENEMY_LIMIT} normal enemies + 1 Boss; max pulse + orbit",
        "driver": "desktop" if visible else "SDL dummy (offscreen)",
        "wall_seconds": round(elapsed, 3),
        "frames": len(timings),
        "mean_ms": round(statistics.mean(timings), 3),
        "p95_ms": round(ordered[max(0, math.ceil(len(ordered) * .95) - 1)], 3),
        "max_ms": round(max(timings), 3),
        "minimum_equivalent_fps": round(1000 / max(timings), 2),
        "fraction_within_16_7ms": round(within, 5),
        "normal_enemies_at_end": actual_normals,
        "bosses_at_end": actual_bosses,
        "passed": within >= .95 and actual_normals == ENEMY_LIMIT and actual_bosses == 1,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=30)
    parser.add_argument("--visible", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = run(args.seconds, args.visible)
    rendered = json.dumps(result, ensure_ascii=False, indent=2)
    print(rendered)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    raise SystemExit(0 if result["passed"] else 1)


if __name__ == "__main__":
    main()
