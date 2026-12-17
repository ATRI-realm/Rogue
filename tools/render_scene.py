"""Render repeatable 2.5D visual-review scenes through the game's renderer."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from entities import Effect, Gem, SpawnWarning
from game import Game
from ui import HEIGHT, WIDTH, Renderer


def fresh(elapsed=100.0):
    game = Game(seed=25)
    game.start(start_time=elapsed)
    game.enemies.clear()
    game.spawn_warnings.clear()
    game.effects.clear()
    game.boss = None
    game.boss_spawned = False
    game.player.weapons = {"pulse": 4, "orbit": 4}
    game.player.passives = {"stride": 1, "magnet": 1}
    game.level = 12
    game.xp = 14
    game.kills = 143
    return game


def combat_scene():
    game = fresh(217.1)
    game.player.pos = pygame.Vector2(260, 260)
    for x in (370, 495, 625, 755):
        game.spawn_enemy("guard", (x, 260))
    for kind, pos in (("wanderer", (180, 180)), ("runner", (190, 360)),
                      ("wanderer", (700, 410)), ("runner", (815, 165)),
                      ("guard", (308, 405)), ("wanderer", (460, 130))):
        game.spawn_enemy(kind, pos)
    game.gems = [Gem(pygame.Vector2(x, y), value)
                 for x, y, value in ((330, 355, 1), (400, 330, 4),
                                     (550, 420, 2), (645, 165, 1))]
    game.spawn_warnings = [SpawnWarning(pygame.Vector2(30, 120), "runner", .35)]
    game.weapon_system.update(game, .08)
    return game


def depth_scene():
    game = fresh(153.5)
    game.player.pos = pygame.Vector2(470, 280)
    game.player.weapons = {"pulse": 3, "orbit": 2}
    game.player.shields = 2
    # Deliberately place overlapping bodies in an order that differs from depth.
    for kind, pos in (("guard", (478, 300)), ("wanderer", (466, 260)),
                      ("runner", (452, 282)), ("guard", (230, 250)),
                      ("runner", (320, 370)), ("wanderer", (650, 370)),
                      ("boss", (750, 245))):
        game.spawn_enemy(kind, pos)
    game.gems = [Gem(pygame.Vector2(x, y), value)
                 for x, y, value in ((365, 260, 1), (375, 285, 4),
                                     (575, 310, 2), (585, 285, 1))]
    # Initialize orbit slots without firing or damaging this static review scene.
    game.weapon_system.cooldowns["pulse"] = 10
    game.weapon_system.update(game, 0)
    game.effects.append(Effect("shock", pygame.Vector2(230, 250), .25, .42, 85))
    return game


def boss_warning_scene():
    game = fresh(387.0)
    game.boss_spawn_pos = pygame.Vector2(28, 90)
    game.player.pos = pygame.Vector2(520, 310)
    game.player.weapons = {"pulse": 3, "orbit": 2}
    game.weapon_system.cooldowns["pulse"] = 10
    for kind, pos in (("guard", (700, 320)), ("runner", (340, 210)),
                      ("wanderer", (810, 430))):
        game.spawn_enemy(kind, pos)
    game.weapon_system.update(game, 0)
    return game


def boss_telegraph_scene():
    game = fresh(398.5)
    game.player.pos = pygame.Vector2(560, 340)
    game.player.weapons = {"pulse": 3, "orbit": 2}
    boss = game.spawn_enemy("boss", (400, 240))
    boss.phase = "telegraph"
    boss.phase_timer = .6
    boss.dash_origin = boss.pos.copy()
    boss.dash_direction = (game.player.pos - boss.pos).normalize()
    game.weapon_system.cooldowns["pulse"] = 10
    game.weapon_system.update(game, 0)
    return game


def render(output_dir):
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    pygame.display.init()
    pygame.font.init()
    pygame.display.set_mode((WIDTH, HEIGHT))
    canvas = pygame.Surface((WIDTH, HEIGHT)).convert()
    renderer = Renderer(canvas)
    saved = []
    try:
        for name, factory in (("combat", combat_scene), ("depth", depth_scene),
                              ("boss-warning", boss_warning_scene),
                              ("boss-telegraph", boss_telegraph_scene)):
            game = factory()
            renderer.render(game, (-1, -1))
            path = output_dir / f"ui-2.5d-{name}.png"
            pygame.image.save(canvas, str(path))
            saved.append(path)
    finally:
        pygame.quit()
    return saved


def animate(output_path):
    """Export one short orbit/hover loop; Pillow is optional developer tooling."""
    from PIL import Image

    pygame.display.init()
    pygame.font.init()
    pygame.display.set_mode((WIDTH, HEIGHT))
    canvas = pygame.Surface((WIDTH, HEIGHT)).convert()
    renderer = Renderer(canvas)
    game = fresh(152.0)
    game.player.pos = pygame.Vector2(480, 270)
    game.player.weapons = {"orbit": 2}
    game.player.shields = 1
    for kind, pos in (("wanderer", (250, 220)), ("guard", (720, 300)),
                      ("runner", (330, 410))):
        game.spawn_enemy(kind, pos)
    game.gems = [Gem(pygame.Vector2(x, y), value)
                 for x, y, value in ((400, 310, 1), (575, 290, 4), (530, 360, 2))]
    frames = []
    try:
        for index in range(40):
            game.elapsed = 152.0 + index / 20
            game.weapon_system.update(game, 0)
            renderer.render(game, (-1, -1))
            frame = Image.frombytes("RGB", (WIDTH, HEIGHT), pygame.image.tobytes(canvas, "RGB"))
            # Crop the static HUD so the preview focuses on depth and hovering.
            frames.append(frame.crop((240, 300, 850, 570)))
        frames[0].save(output_path, save_all=True, append_images=frames[1:],
                       duration=50, loop=0, optimize=True)
    finally:
        pygame.quit()
    return output_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts")
    parser.add_argument("--animate", action="store_true", help="also export a short orbit and hovering GIF")
    args = parser.parse_args()
    for path in render(args.output_dir):
        print(path)
    if args.animate:
        print(animate(args.output_dir / "ui-2.5d-motion.gif"))


if __name__ == "__main__":
    main()
