"""Window, inputs and the single event/update/render loop."""

import argparse
import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame

from art import fit_size, stamp
from audio import SoundPlayer
from game import Game
from ui import HEIGHT, WIDTH, Renderer
from ui_theme import BG

DEFAULT_WINDOW_SIZE = (1600, 900)


def combat_time(value):
    try:
        parts = value.split(":")
        if len(parts) == 2:
            minutes, seconds = map(int, parts)
            if minutes < 0 or not 0 <= seconds < 60:
                raise ValueError
            result = minutes * 60 + seconds
        elif len(parts) == 1:
            result = float(value)
        else:
            raise ValueError
        if not 0 <= result < 480:
            raise ValueError
        return result
    except ValueError as exc:
        raise argparse.ArgumentTypeError("请输入 0 至 479.99 秒，或 MM:SS（例如 6:25）") from exc


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="最后八分钟 · 单人生存游戏")
    parser.add_argument("--seed", type=int, default=None, help="固定随机种子，便于复现")
    parser.add_argument("--start-at", type=combat_time, default=0, metavar="MM:SS", help="调试：从指定战斗时间开始")
    parser.add_argument("--debug-boss", action="store_true", help="调试：直接从 6:25 Boss 预警开始")
    parser.add_argument("--speed", type=float, default=1.0, metavar="倍率", help="战斗模拟倍速，默认 1，最大 10")
    parser.add_argument("--fps", type=int, choices=(30, 60, 120), default=60, help="目标渲染帧率")
    args = parser.parse_args(argv)
    if not 0 < args.speed <= 10:
        parser.error("--speed 必须大于 0 且不超过 10")
    return args


def canvas_rect(window_size):
    scale = min(window_size[0] / WIDTH, window_size[1] / HEIGHT)
    rect = pygame.Rect(0, 0, max(1, round(WIDTH * scale)), max(1, round(HEIGHT * scale)))
    rect.center = (window_size[0] // 2, window_size[1] // 2)
    return rect


def pointer_in_canvas(pointer, window_size):
    rect = canvas_rect(window_size)
    return ((pointer[0] - rect.x) * WIDTH / rect.w, (pointer[1] - rect.y) * HEIGHT / rect.h)


def initial_window_size():
    desktop_width, desktop_height = pygame.display.get_desktop_sizes()[0]
    preferred_width, preferred_height = DEFAULT_WINDOW_SIZE
    available = (min(preferred_width, round(desktop_width * .94)),
                 min(preferred_height, round(desktop_height * .88)))
    return canvas_rect(available).size


def perform_action(game, action):
    if action == "start":
        game.start()
    elif action == "endless":
        game.start(endless=True)
    elif action == "restart":
        game.start(endless=game.endless)
    elif action == "resume":
        game.toggle_pause()
    elif action == "title":
        game.return_to_title()
    elif action and action.startswith("card_"):
        game.choose_upgrade(int(action.split("_")[1]))
    return action != "quit"


def run(argv=None):
    args = parse_args(argv)
    pygame.display.init()
    pygame.font.init()
    pygame.display.set_caption("最后八分钟")
    window = pygame.display.set_mode(initial_window_size(), pygame.RESIZABLE)
    canvas = pygame.Surface((WIDTH, HEIGHT)).convert()
    renderer = Renderer(canvas)
    audio = SoundPlayer()
    game = Game(seed=args.seed, start_time=385 if args.debug_boss else args.start_at)
    icon = pygame.Surface((32, 32), pygame.SRCALPHA)
    icon_path = "structures/beacon/body.png"
    stamp(icon, icon_path, (16, 16), fit_size(icon_path, (30, 30)))
    pygame.display.set_icon(icon)
    clock = pygame.time.Clock()
    renderer.render(game, (-1, -1), muted=audio.muted, audio_available=bool(audio.sounds))
    running = True
    pressed_button = None
    scaled_canvas = None
    while running:
        dt = min(clock.tick(args.fps) / 1000.0, 0.1)
        # Frames that open or close a frozen state never consume UI time.
        state_changed = False
        for event in pygame.event.get():
            previous = game.state
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.WINDOWFOCUSLOST:
                pressed_button = None
                if game.state == "playing":
                    game.toggle_pause()
            elif state_changed:
                # Consume only one menu action per displayed frame. A double
                # click must never select a chained upgrade the player has not
                # seen, or activate a button left over from a closed menu.
                continue
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    if game.state in ("playing", "upgrade", "paused"):
                        game.toggle_pause()
                elif game.state == "title" and event.key == pygame.K_SPACE:
                    game.start()
                elif game.state == "result" and event.key in (pygame.K_SPACE, pygame.K_r):
                    perform_action(game, "restart")
                elif game.state == "paused" and event.key == pygame.K_r:
                    perform_action(game, "restart")
                elif game.state == "upgrade" and event.key in (pygame.K_1, pygame.K_2, pygame.K_3,
                                                              pygame.K_KP1, pygame.K_KP2, pygame.K_KP3):
                    numbers = {pygame.K_1: 0, pygame.K_2: 1, pygame.K_3: 2,
                               pygame.K_KP1: 0, pygame.K_KP2: 1, pygame.K_KP3: 2}
                    state_changed = game.choose_upgrade(numbers[event.key])
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                pointer = pointer_in_canvas(event.pos, window.get_size())
                action = next((key for key, rect in renderer.buttons.items() if rect.collidepoint(pointer)), None)
                if action and action.startswith("card_"):
                    perform_action(game, action)
                    state_changed = True
                else:
                    pressed_button = action
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                rect = renderer.buttons.get(pressed_button)
                pointer = pointer_in_canvas(event.pos, window.get_size())
                if rect is not None and rect.collidepoint(pointer):
                    if pressed_button == "mute":
                        audio.toggle_mute()
                    else:
                        running = perform_action(game, pressed_button) and running
                        state_changed = True
                pressed_button = None
            state_changed = state_changed or previous != game.state
            if state_changed:
                pressed_button = None
        if not running:
            break
        if not state_changed:
            keys = pygame.key.get_pressed()
            direction = pygame.Vector2(
                int(keys[pygame.K_d] or keys[pygame.K_RIGHT]) - int(keys[pygame.K_a] or keys[pygame.K_LEFT]),
                int(keys[pygame.K_s] or keys[pygame.K_DOWN]) - int(keys[pygame.K_w] or keys[pygame.K_UP]),
            )
            game.update(dt * args.speed, direction)
        audio.update(game)
        pointer = pointer_in_canvas(pygame.mouse.get_pos(), window.get_size())
        renderer.render(game, pointer, pressed_button, muted=audio.muted, audio_available=bool(audio.sounds))
        frame = canvas_rect(window.get_size())
        target = canvas
        if frame.size != canvas.get_size():
            if scaled_canvas is None or scaled_canvas.get_size() != frame.size:
                scaled_canvas = pygame.Surface(frame.size).convert()
            target = pygame.transform.smoothscale(canvas, frame.size, scaled_canvas)
        if frame.size != window.get_size():
            window.fill(BG)
        window.blit(target, frame)
        pygame.display.flip()
    pygame.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
