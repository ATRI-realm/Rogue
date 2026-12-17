"""Logical-canvas renderer for the world and interface of 最后八分钟.

The renderer works in a fixed logical canvas.  The application is free to scale
that canvas to the actual window; all button rectangles use logical coordinates.
"""
from __future__ import annotations

import math
import os
import re
from collections import OrderedDict

import pygame

from art import button_art, fit_size, preload_art, stamp
from camera import SCALE_X, SCALE_Y, VIEWPORT, VIEW_SCALE, world_sprite_size
from config import (ARENA_HEIGHT, ARENA_WIDTH, BOSS_DASH_DISTANCE,
                    BOSS_SPAWN_TIME, BOSS_WARNING_TIME, CANVAS_HEIGHT, CANVAS_WIDTH, ROUND_DURATION,
                    THIRD_WEAPON_UNLOCK_LEVEL, WEAPON_SLOTS)
from scene import BEACON_POS, GROUND_PADDING, ScenePainter, enemy_height
from ui_theme import (ACCENT, BG, DIM, GOLD, GOLD_EDGE, INK, INK_SOFT, LINE,
                      MUTED, ROSE, TEXT, aura, diamond, flourish, panel_art, speaker_icon, title_art)
from weapons import WEAPON_NAMES

WIDTH, HEIGHT = CANVAS_WIDTH, CANVAS_HEIGHT
CENTER_X = WIDTH // 2
HUD_MARGIN = 16
HUD_ALPHA = 192
AMBER = (255, 194, 104)
RED = (251, 107, 123)
HEAL_GREEN = (170, 247, 195)
ENEMY_COLORS = {
    "wanderer": (238, 143, 122),
    "runner": (251, 196, 109),
    "guard": (162, 143, 209),
    "boss": (255, 106, 130),
}
WEAPON_ICONS = {
    "pulse": "ui/icons/weapons/pulse_gun.png",
    "orbit": "ui/icons/weapons/orbit_blade.png",
    "shock": "ui/icons/weapons/shockwave_ring.png",
}
UPGRADE_ICONS = {
    **WEAPON_ICONS,
    "stride": "ui/icons/upgrades/swiftness.png",
    "magnet": "ui/icons/upgrades/magnet.png",
    "power": "ui/icons/upgrades/power_strike.png",
    "fortify": "ui/icons/upgrades/reinforce.png",
    "shield": "ui/icons/upgrades/shield.png",
}
RAISED_EFFECTS = frozenset(("death", "kill", "hit", "spark", "muzzle", "shield", "heal"))
TEXT_TOKEN = re.compile(r"[A-Za-z0-9]+(?:[./:][0-9]+)*|.")
CLOSING_PUNCTUATION = frozenset("。！，；：、？）】》％…")
BODY_FONTS = ("Microsoft YaHei", "Noto Sans CJK SC", "WenQuanYi Zen Hei", "SimHei", "Arial Unicode MS")


def _angle(vector):
    return -math.degrees(math.atan2(vector[1], vector[0]))


def _time(seconds, *, countdown=False):
    seconds = math.ceil(seconds - 1e-8) if countdown else math.floor(seconds + 1e-8)
    seconds = max(0, seconds)
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


class Renderer:
    def __init__(self, screen):
        preload_art()
        self.screen = screen
        self.buttons = {}
        self.fonts = {}
        self.text_cache = OrderedDict()
        self.mouse = (-1, -1)
        self.pressed_button = None
        self.body_paths = {
            False: self._find_font(("msyh.ttc", "simhei.ttf"), BODY_FONTS),
            True: self._find_font(("msyhbd.ttc", "msyh.ttc", "simhei.ttf"), BODY_FONTS, bold=True),
        }
        self.display_path = self._find_font(("NotoSerifSC-VF.ttf", "STSONG.TTF", "simsun.ttc"),
                                            ("Noto Serif CJK SC", "Songti SC", "SimSun"))
        # Use lining, tabular digits so values share a baseline and clocks stay centered.
        self.number_path = self._find_font(
            ("cambria.ttc", "consola.ttf"),
            ("Cambria", "DejaVu Sans Mono", "Liberation Mono", "Menlo", "Courier New"),
        )
        self.scene = ScenePainter(screen)
        self.camera = self.scene.camera
        self.project = self.camera.project
        self.background = self.scene.make_ground()
        self.overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        self.overlay.fill((13, 8, 34, 211))
        self.telegraph_surface = pygame.Surface(VIEWPORT.size, pygame.SRCALPHA)

    @staticmethod
    def _find_font(names, families, *, bold=False):
        font_dir = os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts")
        for name in names:
            path = os.path.join(font_dir, name)
            if os.path.isfile(path):
                return path
        for family in families:
            path = pygame.font.match_font(family, bold=bold)
            if path:
                return path
        return None

    def font(self, size, bold=False, face="body"):
        key = (size, bold, face)
        if key not in self.fonts:
            body_path = self.body_paths[bold]
            display_path = {"title": self.display_path, "number": self.number_path}.get(face)
            font = pygame.font.Font(display_path or body_path, size)
            if bold and display_path:
                font.set_bold(True)
            self.fonts[key] = font
        return self.fonts[key]

    def text(self, text, pos, size=16, color=TEXT, bold=False, anchor="topleft", *, face="body"):
        text = str(text)
        key = (text, size, color, bold, face)
        surface = self.text_cache.get(key)
        if surface is None:
            surface = self.font(size, bold, face).render(text, True, color)
            self.text_cache[key] = surface
            if len(self.text_cache) > 800:
                self.text_cache.popitem(last=False)
        else:
            self.text_cache.move_to_end(key)
        rect = surface.get_rect(**{anchor: pos})
        self.screen.blit(surface, rect)
        return rect

    def keycap(self, label, pos, *, anchor="midleft", light=False):
        width = max(24, self.font(12, True).size(label)[0] + 12)
        rect = pygame.Rect(0, 0, width, 21)
        setattr(rect, anchor, pos)
        fill, edge, ink = ((93, 74, 148), (177, 157, 216), TEXT) if light else ((40, 30, 65), LINE, GOLD)
        pygame.draw.rect(self.screen, fill, rect, border_radius=4)
        pygame.draw.rect(self.screen, edge, rect, 1, border_radius=4)
        self.text(label, rect.center, 12, ink, True, "center")
        return rect.right

    def wrapped(self, text, pos, width, size=16, color=MUTED, line_height=None):
        font = self.font(size)
        x, y = pos
        line_height = line_height or int(size * 1.65)
        for paragraph in str(text).split("\n"):
            line = []
            for token in TEXT_TOKEN.findall(paragraph):
                if line and font.size("".join(line) + token)[0] > width:
                    next_line = [line.pop(), token] if token in CLOSING_PUNCTUATION and len(line) > 1 else [token]
                    self.text("".join(line).rstrip(), (x, y), size, color)
                    y += line_height
                    line = [part for part in next_line if part.strip()]
                elif line or token.strip():
                    line.append(token)
            self.text("".join(line).rstrip(), (x, y), size, color)
            y += line_height
        return y

    def button(self, action, label, rect, primary=False, shortcut=None):
        rect = pygame.Rect(rect)
        self.buttons[action] = rect
        hover = rect.collidepoint(self.mouse)
        pressed = hover and action == self.pressed_button
        state = "pressed" if pressed else "hover" if hover else "default"
        if hover and not pressed:
            glow = aura((rect.w + 42, rect.h + 28), (178, 139, 249) if primary else (133, 109, 211))
            self.screen.blit(glow, glow.get_rect(center=rect.center))
        self.screen.blit(button_art(state, rect.size), rect)
        text_y = rect.centery + 1 + int(pressed)
        self.text(label, (rect.centerx - (15 if shortcut else 0), text_y), 18,
                  (33, 21, 67), True, "center")
        if shortcut:
            self.keycap(shortcut, (rect.right - 23, text_y), anchor="midright", light=True)

    def render(self, game, mouse_pos=None, pressed_button=None, *, muted=False, audio_available=True):
        self.mouse = mouse_pos if mouse_pos is not None else pygame.mouse.get_pos()
        self.pressed_button = pressed_button
        self.buttons.clear()
        self.screen.fill(BG)
        if game.state == "title":
            self._title(game)
        else:
            self._world(game)
            self._hud(game)
            if game.state == "paused":
                self._paused(game)
            elif game.state == "upgrade":
                self._upgrade(game)
            elif game.state == "result":
                self._result(game)
        self._mute_button(muted, audio_available)

    def _mute_button(self, muted, available):
        rect = pygame.Rect(WIDTH - HUD_MARGIN - 54, HUD_MARGIN, 54, 54)
        if available:
            self.buttons["mute"] = rect
        hover = rect.collidepoint(self.mouse)
        edge = GOLD if hover and available else GOLD_EDGE if muted else LINE
        self.screen.blit(panel_art(rect.size, edge, alpha=245 if hover else 215), rect)
        x, y = rect.center
        y += int(hover and self.pressed_button == "mute")
        color = DIM if not available else ROSE if muted else GOLD if hover else TEXT
        icon = speaker_icon(color, muted or not available)
        self.screen.blit(icon, icon.get_rect(center=(x, y)))
        if hover:
            label = "音频不可用" if not available else "开启音效" if muted else "静音"
            tip = pygame.Rect(rect.right - 94, rect.bottom + 4, 94, 30)
            self.screen.blit(panel_art(tip.size, LINE, 6), tip)
            self.text(label, tip.center, 13, TEXT, anchor="center")

    def _title(self, game):
        self.screen.blit(title_art((WIDTH, HEIGHT)), (0, 0))
        left = CENTER_X - 476
        beacon_x = CENTER_X + 242
        flourish(self.screen, (left + 56, 111), 48)
        self.text("最后", (left + 6, 128), 65, TEXT, True, face="title")
        self.text("八分钟", (left, 196), 99, GOLD, True, face="title")
        self.wrapped("武器会自动攻击。移动躲避敌群，拾取晶体获得强化。",
                     (left + 11, 366), 400, 16, MUTED, 25)
        self.button("start", "开始守卫", (left + 5, 443, 260, 64), True, "")
        self.button("endless", "无尽模式", (left + 5, 519, 260, 54))
        self.button("quit", "退出游戏", (left + 280, 448, 146, 54))

        for part, y, box in (("base", 429, (205, 140)), ("body", 264, (227, 263))):
            path = f"structures/beacon/{part}.png"
            stamp(self.screen, path, (beacon_x, y), fit_size(path, box))
        self.text(_time(ROUND_DURATION), (beacon_x, 527), 43, GOLD, False, "midtop", face="number")
        self.text("信标充能时长", (beacon_x, 572), 13, MUTED, anchor="midtop")

        controls = pygame.Rect(left, 615, 952, 53)
        self.screen.blit(panel_art(controls.size), controls)
        for dx, key, label in ((24, "WASD / 方向键", "移动"), (359, "1 / 2 / 3", "选择强化"),
                               (657, "Esc", "暂停")):
            end = self.keycap(key, (left + dx, controls.centery))
            self.text(label, (end + 13, controls.centery), 14, MUTED, anchor="midleft")
        for x in (left + 331, left + 629):
            pygame.draw.line(self.screen, LINE, (x, 628), (x, 654))

    def _world(self, game):
        self.camera.track(game.player.pos)
        self.screen.fill((17, 13, 34), VIEWPORT)
        pygame.draw.rect(self.screen, LINE, VIEWPORT, 1)
        for x, sx in ((VIEWPORT.left, 1), (VIEWPORT.right - 1, -1)):
            for y, sy in ((VIEWPORT.top, 1), (VIEWPORT.bottom - 1, -1)):
                pygame.draw.line(self.screen, GOLD_EDGE, (x, y), (x + sx * 24, y))
                pygame.draw.line(self.screen, GOLD_EDGE, (x, y), (x, y + sy * 24))
        self.screen.set_clip(VIEWPORT.inflate(-2, -2))
        ground_x, ground_y = self.project((0, 0))
        self.screen.blit(self.background, (ground_x - GROUND_PADDING, ground_y - GROUND_PADDING))
        beacon_visible = self.camera.contains(BEACON_POS, margin=110)
        if beacon_visible:
            if not game.endless and game.elapsed > 0:
                center = self.project(BEACON_POS)
                progress = min(1, game.elapsed / ROUND_DURATION)
                pygame.draw.arc(self.screen, (167, 141, 219),
                                (center[0]-72*SCALE_X, center[1]-72*SCALE_Y, 144*SCALE_X, 144*SCALE_Y),
                                math.pi / 2 - progress * math.tau, math.pi / 2, 3)
            self.scene.beacon_base()
        self._boss_path(game)
        if game.boss_warning and self.camera.contains(game.boss_spawn_pos, margin=-12):
            self._arrival_marker(game)
        boss = game.boss
        if (boss is not None and boss.alive and boss.phase in ("telegraph", "recover")
                and self.camera.contains(boss.pos, margin=50)):
            self.scene.ground_ring(boss.pos, boss.radius + 6,
                                   RED if boss.phase == "telegraph" else AMBER, 2)
        for warning in game.spawn_warnings:
            if not self.camera.contains(warning.pos, margin=50):
                continue
            ratio = max(0, min(1, warning.remaining / warning.total))
            color = ENEMY_COLORS.get(warning.kind, RED)
            radius = round(12 + ratio * 17)
            self.scene.ground_ring(warning.pos, radius, color)
            stamp(self.screen, "effects/warning/enemy_spawn.png", self.project(warning.pos),
                  (radius * 2, radius * 1.8), anchor=(.5, .83), opacity=.65 + (1-ratio) * .35)
        for effect in game.effects:
            if effect.kind not in RAISED_EFFECTS and self.camera.contains(effect.pos, margin=125):
                self._effect(effect)
        for laser in game.lasers:
            self._laser_ground(laser)
        # All shadows belong to the floor, before any raised geometry is drawn.
        enemies = [enemy for enemy in game.enemies
                   if enemy.alive and self.camera.contains(enemy.pos, margin=100)]
        gems = [gem for gem in game.gems if self.camera.contains(gem.pos, margin=30)]
        hearts = [heart for heart in game.hearts if self.camera.contains(heart.pos, margin=30)]
        blades = game.weapon_system.blade_positions(game.player, game.elapsed)
        for enemy in enemies:
            self.scene.shadow(enemy.pos, enemy.radius)
        self.scene.shadow(game.player.pos, game.player.radius, centered=True)
        for gem in gems:
            self.scene.shadow(gem.pos, 5 if gem.value < 4 else 7, self._pickup_height(gem.pos, game.elapsed))
        for heart in hearts:
            self.scene.shadow(heart.pos, 7, self._pickup_height(heart.pos, game.elapsed))
        for index, pos in enumerate(blades):
            self.scene.shadow(pos, 7, self._blade_height(index, game.elapsed))
        for _, _, _, kind, item in self._world_items(game, enemies, gems, hearts, blades, beacon_visible):
            self._draw_world_item(game, kind, item)
        # Health bars are readable overlays, anchored above each raised body.
        for enemy in enemies:
            if enemy.kind != "boss" and enemy.hp < enemy.max_hp:
                pos = self.project(enemy.pos, enemy_height(enemy.kind) + 6)
                width = max(18, round(enemy.radius * 2 * SCALE_X))
                pygame.draw.rect(self.screen, (27, 32, 43), (pos[0]-width/2, pos[1], width, 3))
                pygame.draw.rect(self.screen, ENEMY_COLORS[enemy.kind],
                                 (pos[0]-width/2, pos[1], width*max(0, enemy.hp/enemy.max_hp), 3))
        self.screen.set_clip(None)
        self._world_status(game)

    def _world_items(self, game, enemies, gems, hearts, blades, beacon_visible):
        """Sort by ground depth, never by an object's elevated screen position."""
        items = [(enemy.pos.y, 1, enemy.uid, "enemy", enemy) for enemy in enemies]
        if beacon_visible:
            items.append((BEACON_POS[1], 0, -1, "beacon", None))
        items.append((game.player.pos.y, 1, 0, "player", game.player))
        items.extend((gem.pos.y, 0, index, "gem", gem) for index, gem in enumerate(gems))
        items.extend((heart.pos.y, 0, index, "heart", heart) for index, heart in enumerate(hearts))
        for bullet in game.bullets:
            if self.camera.contains(bullet.pos, margin=40):
                items.append((bullet.pos.y, 2, 0, "bullet", bullet))
        for index, pos in enumerate(blades):
            items.append((pos.y, 2, index, "blade", (index, pos)))
        for laser in game.lasers:
            # Segments let a diagonal laser pass behind and in front of bodies
            # along its length, rather than taking the depth of its muzzle.
            direction = pygame.Vector2(laser.direction.x * SCALE_X, laser.direction.y * SCALE_Y)
            angle = _angle(direction)
            end = laser.pos + laser.direction * laser.length
            items.append((laser.pos.y, 2, 0, "laser_start", (laser, laser.pos, angle)))
            items.append((end.y, 2, 0, "laser_end", (laser, end, angle)))
            count = max(1, math.ceil(laser.length / 32))
            for index in range(count):
                start = laser.pos + laser.direction * (laser.length * index / count)
                end = laser.pos + laser.direction * (laser.length * (index + 1) / count)
                items.append(((start.y+end.y)/2, 2, index + 1, "laser", (laser, start, end, angle)))
        for index, effect in enumerate(game.effects):
            if effect.kind in RAISED_EFFECTS and self.camera.contains(effect.pos, margin=65):
                items.append((effect.pos.y, 3, index, "effect", effect))
        return sorted(items, key=lambda item: item[:3])

    def _draw_world_item(self, game, kind, item):
        if kind == "enemy":
            self.scene.enemy(item, game.elapsed)
        elif kind == "player":
            self.scene.player(item, game.elapsed)
        elif kind == "beacon":
            self.scene.beacon_body(game.elapsed)
        elif kind in ("gem", "heart"):
            self._pickup(item, game.elapsed, kind)
        elif kind == "blade":
            self._blade(game, *item)
        elif kind == "bullet":
            direction = (item.velocity.x * SCALE_X, item.velocity.y * SCALE_Y)
            stamp(self.screen, "weapons/pulse_bullet.png", self.project(item.pos, 18), (28, 13),
                  anchor=(.73, .5), angle=_angle(direction))
        elif kind == "laser":
            self._laser(*item)
        elif kind in ("laser_start", "laser_end"):
            laser, pos, angle = item
            size, anchor_x = ((45, 34), .30) if kind == "laser_start" else ((44, 30), .83)
            stamp(self.screen, f"effects/attack/{kind}.png", self.project(pos, 18), size,
                  anchor=(anchor_x, .5), angle=angle, opacity=self._laser_opacity(laser))
        elif kind == "effect":
            self._effect(item)

    @staticmethod
    def _pickup_height(pos, elapsed):
        return VIEW_SCALE * (9 + 2 * math.sin(elapsed * 3.2 + pos.x * .035 + pos.y * .02))

    @staticmethod
    def _blade_height(index, elapsed):
        return 18 + 2 * math.sin(elapsed * 4 + index * math.pi)

    def _pickup(self, pickup, elapsed, kind):
        if kind == "heart":
            path, box = "pickups/heart.png", (26, 24)
        elif pickup.value >= 4:
            path, box = "pickups/xp_high.png", (21, 23)
        else:
            path, box = "pickups/xp_normal.png", (14, 18)
        stamp(self.screen, path, self.project(pickup.pos, self._pickup_height(pickup.pos, elapsed)),
              fit_size(path, world_sprite_size(box)))

    def _blade(self, game, index, pos):
        bp = self.project(pos, self._blade_height(index, game.elapsed))
        states = game.weapon_system.blades
        state = states[index] if index < len(states) else None
        flying = state is not None and state.phase != "orbit" and state.velocity.length_squared() > 0
        if flying:
            direction = pygame.Vector2(state.velocity.x*SCALE_X, state.velocity.y*SCALE_Y).normalize()
            pygame.draw.line(self.screen, (45, 111, 113), pygame.Vector2(bp)-direction*19, bp, 3)
        else:
            radial = pos - game.player.pos
            direction = pygame.Vector2(-radial.y*SCALE_X, radial.x*SCALE_Y)
            direction = direction.normalize() if direction.length_squared() else pygame.Vector2(1,0)
        stamp(self.screen, "weapons/orbit_blade.png", bp, (31, 24), angle=_angle(direction))

    def _world_status(self, game):
        if game.boss_warning:
            banner = pygame.Rect(CENTER_X - 150, 80, 300, 34)
            self.screen.blit(panel_art(banner.size, (160, 84, 109), alpha=HUD_ALPHA), banner)
            diamond(self.screen, (banner.left + 21, banner.centery), 6, ROSE, 1)
            diamond(self.screen, (banner.right - 21, banner.centery), 6, ROSE, 1)
            self.text("破阵者接近", (CENTER_X - 28, banner.centery), 17, ROSE, True, "center", face="title")
            self.text(_time(BOSS_SPAWN_TIME - game.elapsed, countdown=True), (CENTER_X + 72, banner.centery), 18,
                      TEXT, False, "center", face="number")
            if not self.camera.contains(game.boss_spawn_pos, margin=-12):
                self._boss_indicator(game.boss_spawn_pos, "现身方向")
        elif game.boss is not None and game.boss.alive:
            boss = game.boss
            boss_panel = pygame.Rect(CENTER_X - 173, 80, 346, 43)
            self.screen.blit(panel_art(boss_panel.size, (160, 84, 109), alpha=HUD_ALPHA), boss_panel)
            self.text("破阵者", (CENTER_X, 85), 15, ROSE, True, "midtop", face="title")
            rect = pygame.Rect(CENTER_X - 154, 107, 308, 7)
            self._progress(rect, boss.hp / boss.max_hp, (231, 105, 143), (94, 47, 78))
            for x in (rect.left - 5, rect.right + 4):
                diamond(self.screen, (x, rect.centery), 6, GOLD_EDGE)
            if not self.camera.contains(boss.pos):
                self._boss_indicator(boss.pos, "破阵者")

    def _boss_path(self, game):
        boss = game.boss
        if boss is None or not boss.alive or boss.phase != "telegraph":
            return

        origin, direction = boss.dash_origin, boss.dash_direction
        distances = [0, BOSS_DASH_DISTANCE]
        # The simulation clamps each axis, so a diagonal dash can reach a wall
        # and continue along it. Keep that turn in the projected warning.
        for axis, limit in enumerate((ARENA_WIDTH, ARENA_HEIGHT)):
            component = direction[axis]
            if component:
                edge = limit - boss.radius if component > 0 else boss.radius
                distance = (edge - origin[axis]) / component
                if 0 < distance < BOSS_DASH_DISTANCE:
                    distances.append(distance)
        points = [origin + direction * distance for distance in sorted(distances)]
        for point in points:
            game._clamp_position(point, boss.radius)

        radius = boss.radius + game.player.radius
        surface = self.telegraph_surface
        surface.fill((0, 0, 0, 0))
        offset = pygame.Vector2(VIEWPORT.topleft)
        fill = (237, 40, 85, 100)
        outline = (255, 110, 150, 215)
        for point in points:
            cap = pygame.Rect(0, 0, round(radius * 2 * SCALE_X), round(radius * 2 * SCALE_Y))
            cap.center = pygame.Vector2(self.project(point)) - offset
            pygame.draw.ellipse(surface, fill, cap)
        for start, end in zip(points, points[1:]):
            if start == end:
                continue
            side = (end - start).normalize().rotate(90) * radius
            corners = [pygame.Vector2(self.project(p)) - offset for p in
                       (start - side, start + side, end + side, end - side)]
            pygame.draw.polygon(surface, fill, corners)
            pygame.draw.line(surface, outline, corners[0], corners[3], 2)
            pygame.draw.line(surface, outline, corners[1], corners[2], 2)

        for start, end in zip(points, points[1:]):
            a, b = (pygame.Vector2(self.project(point)) - offset for point in (start, end))
            length = a.distance_to(b)
            if length < 18:
                continue
            count = max(1, math.ceil(length / 52))
            angle = _angle(b - a) - 90  # Source artwork points up.
            for index in range(count):
                stamp(surface, "effects/warning/boss_dash_path.png",
                      a.lerp(b, (index + .5) / count), (44, length / count), angle=angle, opacity=.85)
        self.screen.blit(surface, VIEWPORT)

    def _arrival_marker(self, game):
        """Mark the fixed world position where the Boss will appear."""
        pos = game.boss_spawn_pos
        inward = game.player.pos - pos
        if inward.length_squared():
            inward.normalize_ip()
        else:
            inward = pygame.Vector2(0,1)
        side = pygame.Vector2(-inward.y,inward.x)
        pulse = int(game.elapsed*4) % 2 == 0
        self.scene.ground_ring(pos, 31 if pulse else 27, RED, 3)
        self.scene.ground_ring(pos, 40, RED)
        tip = pos+inward*66
        pygame.draw.line(self.screen, RED, self.project(pos+inward*35), self.project(tip), 3)
        pygame.draw.polygon(self.screen, RED, [self.project(v) for v in
                                             (tip,tip-inward*13+side*8,tip-inward*13-side*8)])
        label_pos = self.project(pos+inward*92)
        self.text("破阵者现身处", label_pos, 12, ROSE, True, "center")

    def _boss_indicator(self, world_pos, label):
        bounds = VIEWPORT.inflate(-148, -184)
        center = pygame.Vector2(bounds.center)
        delta = pygame.Vector2(self.project(world_pos)) - center
        scale = max(abs(delta.x) / (bounds.w / 2), abs(delta.y) / (bounds.h / 2))
        anchor = center + delta / scale
        panel = panel_art((112, 30), (160, 84, 109))
        self.screen.blit(panel, panel.get_rect(center=anchor))
        direction = delta.normalize()
        side = direction.rotate(90)
        arrow = anchor + (-37, 0)
        pygame.draw.polygon(self.screen, ROSE, (arrow + direction * 8,
                                               arrow - direction * 5 + side * 5,
                                               arrow - direction * 5 - side * 5))
        self.text(label, (round(anchor.x + 10), round(anchor.y)), 13, ROSE, True, "center")

    def _laser_ground(self, laser):
        start = pygame.Vector2(self.project(laser.pos))
        end = pygame.Vector2(self.project(laser.pos + laser.direction * laser.length))
        stamp(self.screen, "effects/attack/laser_body.png", (start + end) * .5,
              (start.distance_to(end), laser.radius * 4), angle=_angle(end - start),
              opacity=.24 * self._laser_opacity(laser))

    @staticmethod
    def _laser_opacity(laser):
        return max(0, min(1, 3 * laser.duration / max(.001, laser.max_duration)))

    def _laser(self, laser, world_start, world_end, angle):
        start, end = (pygame.Vector2(self.project(point, 18)) for point in (world_start, world_end))
        opacity = self._laser_opacity(laser)
        stamp(self.screen, "effects/attack/laser_body.png", (start + end) * .5,
              (start.distance_to(end) + 6, laser.radius * 3 + 4), angle=angle, opacity=opacity)

    def _effect(self, effect):
        ratio = max(0, min(1, effect.duration / max(.001, effect.max_duration)))
        kind = effect.kind
        progress = 1 - ratio
        if kind in ("shock", "ring"):
            radius = max(1, effect.radius * (1 - ratio * .7))
            stamp(self.screen, "effects/attack/shockwave_ring.png", self.project(effect.pos),
                  (radius * 2 * SCALE_X, radius * 2 * SCALE_Y), opacity=ratio)
        elif kind in ("death", "kill", "hit", "spark"):
            path = "effects/attack/enemy_defeat.png" if kind in ("death", "kill") else "effects/attack/hit_spark.png"
            diameter = max(17, round(effect.radius * (1.2 + progress * .6)))
            stamp(self.screen, path, self.project(effect.pos, 14 + progress * 17),
                  fit_size(path, (diameter, diameter)), opacity=min(1, ratio * 1.7))
        elif kind == "shield":
            size = effect.radius * (1.7 + progress * .65)
            stamp(self.screen, "effects/status/player_shield.png", self.project(effect.pos, 23),
                  (size, size), opacity=ratio * .72)
        elif kind in ("hurt", "damage"):
            self.scene.ground_ring(effect.pos, round(18 + progress * 18), RED, 2)
        elif kind == "muzzle":
            stamp(self.screen, "effects/attack/hit_spark.png", self.project(effect.pos, 18),
                  (15, 15), opacity=ratio)
        elif kind == "spawn":
            size = max(30, effect.radius * (1.25 + progress * .35))
            stamp(self.screen, "effects/warning/enemy_spawn.png", self.project(effect.pos),
                  (size, size), anchor=(.5, .83), opacity=ratio)
        elif kind == "announcement":
            # The world marker and banner display the arrival countdown.
            return
        elif kind in ("pickup", "level"):
            self.scene.ground_ring(effect.pos, max(1, round(progress * effect.radius)), ACCENT)
        if effect.text:
            color = HEAL_GREEN if kind == "heal" else AMBER
            self.text(effect.text, self.project(effect.pos, 20 + progress * 20), 14, color, True, "center")

    def _hud(self, game):
        self.screen.blit(panel_art((248, 54), alpha=HUD_ALPHA), (HUD_MARGIN, HUD_MARGIN))
        for label, value, maximum, y, color in (
            ("生命", game.player.hp, game.player.max_hp, 33, ROSE),
            ("经验", game.xp, game.xp_needed, 53, ACCENT),
        ):
            self.text(label, (32, y), 13, MUTED, anchor="midleft")
            self._progress(pygame.Rect(69, y - 3, 112, 6), value / maximum, color)
            self.text(f"{max(0, math.ceil(value))}/{maximum:g}", (250, y), 13, TEXT, True, "midright")

        clock_panel = panel_art((152, 54), GOLD_EDGE, alpha=HUD_ALPHA)
        self.screen.blit(clock_panel, (CENTER_X - 76, HUD_MARGIN))
        if game.endless:
            clock_label = "无尽模式 · 生存时长"
            clock_time = _time(game.elapsed)
            clock_color = TEXT
        else:
            remaining = game.remaining
            clock_color = ROSE if remaining <= 15 else GOLD if remaining <= 90 else TEXT
            clock_label = "信标充能"
            clock_time = _time(remaining, countdown=True)
            self._progress(pygame.Rect(CENTER_X - 46, 62, 92, 3), game.elapsed / ROUND_DURATION, GOLD)
        self.text(clock_label, (CENTER_X, 21), 12, GOLD, anchor="midtop")
        self.text(clock_time, (CENTER_X, 35), 25, clock_color, False, "midtop", face="number")

        stats_left = WIDTH - HUD_MARGIN - 54 - 8 - 216
        self.screen.blit(panel_art((216, 54), alpha=HUD_ALPHA), (stats_left, HUD_MARGIN))
        for dx, label, value, color in (
            (36, "等级", game.level, GOLD),
            (108, "击破", game.kills, TEXT),
            (180, "护盾", game.player.shields, ACCENT),
        ):
            x = stats_left + dx
            self.text(label, (x, 22), 11, MUTED, anchor="midtop")
            self.text(value, (x, 36), 20, color, False, "midtop", face="number")
        for x in (stats_left + 72, stats_left + 144):
            pygame.draw.line(self.screen, LINE, (x, 27), (x, 58))

        bottom = HEIGHT - HUD_MARGIN - 36
        weapons = list(game.player.weapons.items())
        for index in range(WEAPON_SLOTS + 1):
            slot = pygame.Rect(HUD_MARGIN + 147 * index, bottom, 139, 36)
            weapon = weapons[index] if index < len(weapons) else None
            self._weapon_slot(game, slot, weapon, locked=index >= game.weapon_slots)

        phase_left = WIDTH - HUD_MARGIN - 114
        passive_left = phase_left - 8 - 174
        self.screen.blit(panel_art((174, 36), alpha=HUD_ALPHA), (passive_left, bottom))
        player = game.player
        for dx, label, value in (
            (29, "轻步", f"{player.passives.get('stride', 0)}/2"),
            (87, "磁吸", f"{player.passives.get('magnet', 0)}/2"),
            (145, "强击", f"+{player.power}"),
        ):
            x = passive_left + dx
            self.text(label, (x, bottom + 4), 11, MUTED, anchor="midtop")
            self.text(value, (x, bottom + 17), 12, GOLD, True, "midtop")

        if game.endless:
            phase = f"难度 {game.endless_stage + 1}"
            phase_color = GOLD
        else:
            phase = ("守卫信标" if game.elapsed < 60 else "疾行者来袭" if game.elapsed < 180 else
                     "重卫来袭" if game.elapsed < 300 else "敌群高涨" if game.elapsed < BOSS_SPAWN_TIME
                     else "最终防线")
            phase_color = ROSE if game.elapsed >= BOSS_WARNING_TIME else GOLD
        self.screen.blit(panel_art((114, 36), alpha=HUD_ALPHA), (phase_left, bottom))
        self.text(phase, (phase_left + 57, bottom + 3), 12, phase_color, True, "midtop")
        self.text("Esc 暂停", (phase_left + 57, bottom + 18), 11, MUTED, anchor="midtop")

    def _weapon_slot(self, game, slot, weapon, *, locked):
        self.screen.blit(panel_art(slot.size, GOLD_EDGE if weapon else LINE, alpha=HUD_ALPHA), slot)
        if not weapon:
            diamond(self.screen, (slot.x + 18, slot.centery), 7, DIM, 1)
            label = f"{THIRD_WEAPON_UNLOCK_LEVEL} 级解锁" if locked else "空槽 · 升级时装备"
            self.text(label, (slot.x + 32, slot.centery), 11, MUTED, anchor="midleft")
            return
        key, level = weapon
        path = WEAPON_ICONS[key]
        stamp(self.screen, path, (slot.x + 20, slot.centery), fit_size(path, (25, 24)))
        self.text(WEAPON_NAMES[key], (slot.x + 37, slot.y + 5), 12, TEXT, True)
        self.text(f"Lv {level}", (slot.right - 10, slot.y + 6), 11, GOLD, True, "topright")
        fraction = game.weapon_system.cooldown_fraction(key, game.player)
        self._progress(pygame.Rect(slot.x + 37, slot.y + 25, slot.w - 47, 3), 1 - fraction, ACCENT)

    def _progress(self, rect, ratio, color, track=(64, 48, 103)):
        pygame.draw.rect(self.screen, track, rect, border_radius=2)
        width = round(rect.w * max(0, min(1, ratio)))
        if width:
            fill = pygame.Rect(rect.x, rect.y, width, rect.h)
            pygame.draw.rect(self.screen, color, fill, border_radius=2)

    def _paused(self, game):
        self.screen.blit(self.overlay, (0, 0))
        panel = pygame.Rect(CENTER_X - 197, 143, 394, 426)
        self.screen.blit(panel_art(panel.size, GOLD_EDGE, 19), panel)
        flourish(self.screen, (CENTER_X, 178), 94)
        self.text("游戏暂停", (CENTER_X, 201), 45, GOLD, True, "midtop", face="title")
        if game.endless:
            status = f"无尽模式 · 已生存 {_time(game.elapsed)}"
            resume_label = "继续挑战"
        else:
            status = f"距离信标启动  {_time(game.remaining, countdown=True)}"
            resume_label = "继续守卫"
        self.text(status, (CENTER_X, 271), 15, MUTED, anchor="midtop")
        self.button("resume", resume_label, (CENTER_X - 128, 321, 256, 58), True, "Esc")
        self.button("restart", "重新开始", (CENTER_X - 128, 393, 256, 54), shortcut="R")
        self.button("title", "返回标题", (CENTER_X - 128, 460, 256, 54))
        flourish(self.screen, (CENTER_X, 539), 66)

    def _upgrade(self, game):
        self.screen.blit(self.overlay, (0, 0))
        flourish(self.screen, (CENTER_X, 95), 114)
        self.text("选择一项强化", (CENTER_X, 114), 46, GOLD, True, "midtop", face="title")
        self.text(f"等级 {game.level}  ·  按 1–3 或点击卡牌", (CENTER_X, 180),
                  15, MUTED, anchor="midtop")
        for index, card in enumerate(game.choices):
            rect = pygame.Rect(CENTER_X - 430 + index * 300, 232, 260, 360)
            self.buttons[f"card_{index}"] = rect
            hover = rect.collidepoint(self.mouse)
            self._upgrade_card(card, rect, index + 1, hover)

    def _upgrade_card(self, card, rect, number, hover):
        if hover:
            glow = aura((384, 428), (185, 143, 255))
            self.screen.blit(glow, glow.get_rect(center=rect.center))
            for x in (rect.left - 7, rect.right + 7):
                diamond(self.screen, (x, rect.centery), 7, GOLD)
        stamp(self.screen, "ui/cards/upgrade_bg.png", rect.center, rect.size)
        label = {"weapon": "武器强化", "passive": "生存能力", "supply": "战地补给"}[card.category]
        self.text(label, (rect.centerx, rect.y + 64), 13, INK_SOFT, True, "midtop")
        path = UPGRADE_ICONS[card.key]
        icon_box = (72, 68) if hover else (65, 61)
        stamp(self.screen, path, (rect.centerx, rect.y + 122), fit_size(path, icon_box))
        self.text(card.title, (rect.centerx, rect.y + 167), 19, INK, True, "midtop")
        flourish(self.screen, (rect.centerx, rect.y + 197), 66, (137, 106, 156))
        self.wrapped(card.description, (rect.x + 24, rect.y + 218), rect.w - 48, 14, INK_SOFT, 20)
        self.keycap(str(number), (rect.centerx, rect.bottom - 36), anchor="center", light=True)

    def _result(self, game):
        self.screen.blit(self.overlay, (0, 0))
        reason = game.result_reason
        color, edge = (ROSE, (158, 85, 119)) if reason == "death" else (GOLD, GOLD_EDGE)
        messages = {
            "death": ("守卫失利", "信标尚未充能完毕。"),
            "boss": ("破阵者已击败", "威胁解除，信标提前点亮。"),
            "survived": ("信标已点亮", "你守住了最后八分钟。"),
        }
        title, description = messages.get(reason, ("守卫结束", ""))
        if game.endless:
            title, description = "无尽挑战结束", ""
        panel = pygame.Rect(CENTER_X - 336, 124, 672, 464)
        self.screen.blit(panel_art(panel.size, edge, 20), panel)
        flourish(self.screen, (CENTER_X, 161), 125, edge)
        self.text(title, (CENTER_X, 183 if description else 207), 47, color, True, "midtop", face="title")
        if description:
            self.text(description, (CENTER_X, 253), 16, MUTED, anchor="midtop")
        flourish(self.screen, (CENTER_X, 293), 274, edge)

        time_label = "生存时长" if game.endless else "坚守时长"
        stats = ((time_label, _time(game.result_time)),
                 ("击破敌人", game.kills), ("最终等级", game.level))
        for x, (label, value) in zip((CENTER_X - 190, CENTER_X, CENTER_X + 190), stats):
            self.text(label, (x, 318), 14, MUTED, anchor="midtop")
            self.text(value, (x, 345), 34, TEXT, False, "midtop", face="number")
        for x in (CENTER_X - 95, CENTER_X + 95):
            pygame.draw.line(self.screen, LINE, (x, 325), (x, 378))
        weapons = list(game.player.weapons.items())
        for index, (key, level) in enumerate(weapons):
            x = CENTER_X + (2 * index + 1 - len(weapons)) * 93
            path = WEAPON_ICONS[key]
            stamp(self.screen, path, (x - 57, 420), fit_size(path, (35, 32)))
            self.text(f"{WEAPON_NAMES[key]}  Lv {level}", (x - 33, 420),
                      15, TEXT, anchor="midleft")
        restart_label = "再次挑战" if game.endless else "再次守卫"
        self.button("restart", restart_label, (CENTER_X - 231, 476, 255, 60), True, "R")
        self.button("title", "返回标题", (CENTER_X + 44, 479, 180, 54))
        flourish(self.screen, (CENTER_X, 556), 85, edge)
