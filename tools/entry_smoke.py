"""Drive main.run's actual event loop from title to result and restart.

Only clock pacing, keyboard state and input events are replaced. The game still
uses its ordinary 60 Hz simulation, complete renderer and all normal rules.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import main
from smoke_run import bot_movement, choose_card


def run(seed: int = 17) -> dict:
    holder = {}
    original_game = main.Game
    result = {"seed": seed, "entry": "main.run", "inputs": "ordinary 8-direction keyboard + offered upgrade keys"}
    frames = 0
    requested_restart = False
    paused = False
    resumed = False
    direction = pygame.Vector2()

    def make_game(*args, **kwargs):
        holder["game"] = original_game(*args, **kwargs)
        return holder["game"]

    class FastClock:
        def tick(self, fps):
            return 1000 / 60

    class Keys:
        def __getitem__(self, key):
            if key == pygame.K_d:
                return direction.x > .38
            if key == pygame.K_a:
                return direction.x < -.38
            if key == pygame.K_s:
                return direction.y > .38
            if key == pygame.K_w:
                return direction.y < -.38
            return False

    def events():
        nonlocal frames, requested_restart, paused, resumed, direction
        game = holder["game"]
        frames += 1
        if frames > 60 * 490:
            raise AssertionError("Entry smoke failed to finish in 8:10 simulated seconds")
        if game.state == "title":
            result["title_seen"] = True
            return [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE)]
        if game.state == "upgrade":
            result.setdefault("first_upgrade_seconds", round(game.elapsed, 3))
            key = (pygame.K_1, pygame.K_2, pygame.K_3)[choose_card(game, "orbit")]
            return [pygame.event.Event(pygame.KEYDOWN, key=key)]
        if game.state == "playing":
            if requested_restart:
                result["restart_clean"] = (game.elapsed == 0 and game.player.hp == 100 and
                                           game.player.weapons == {"pulse": 1} and game.kills == 0 and
                                           game.level == 1 and game.xp == 0 and game.player.shields == 0)
                return [pygame.event.Event(pygame.QUIT)]
            if not paused and game.elapsed >= 150:
                paused = True
                holder["paused_at"] = game.elapsed
                return [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE)]
            if frames % 6 == 0:
                direction = bot_movement(game)
        if game.state == "paused" and not resumed:
            result["pause_froze_clock"] = game.elapsed == holder["paused_at"]
            resumed = True
            return [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE)]
        if game.state == "result":
            result.update({"result": game.result_reason, "survival_seconds": round(game.result_time, 3),
                           "final_weapons": dict(game.player.weapons), "kills": game.kills})
            requested_restart = True
            return [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_r)]
        return []

    with patch.object(main, "Game", make_game), patch.object(pygame.time, "Clock", FastClock), \
         patch.object(pygame.event, "get", events), patch.object(pygame.key, "get_pressed", lambda: Keys()):
        result["exit_code"] = main.run(["--seed", str(seed)])
    result["loop_frames"] = frames
    if not result.get("restart_clean") or not result.get("pause_froze_clock"):
        raise AssertionError("Main entry pause or restart failed")
    return result


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = run(args.seed)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    print(text)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    cli()
