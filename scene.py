"""Sprite rendering and 2.5D ground projection for the combat arena.

World positions stay in the simulation's original coordinates.  Height is a
visual offset only; drawing never changes entities or their collision shapes.
"""

from __future__ import annotations

import math
from collections import OrderedDict

import pygame

from art import fit_size, load_art, stamp
from camera import Camera, ORIGIN_X, ORIGIN_Y, SCALE_X, SCALE_Y, VIEW_HEIGHT, VIEW_WIDTH, world_sprite_size
from config import ARENA_HEIGHT, ARENA_WIDTH


PLAYER_SPRITE_SIZE = world_sprite_size((70, 70))
PLAYER_SPRITE_ANCHOR = (64 / 128, 112 / 128)
PLAYER_MOVE_FPS = 9
PLAYER_MOVE_FRAMES = 4
ENEMY_ART = {
    "wanderer": ("characters/enemies/wanderer.png", world_sprite_size((42, 52)), (.48, .98)),
    "runner": ("characters/enemies/runner.png", world_sprite_size((38, 45)), (.55, .98)),
    "guard": ("characters/enemies/guardian.png", world_sprite_size((59, 57)), (.47, .97)),
    "boss": ("characters/boss/breaker.png", world_sprite_size((98, 86)), (.47, .98)),
}
BEACON_BASE_SIZE = world_sprite_size((63, 47))
BEACON_BODY_SIZE = world_sprite_size((45, 58))
SHIELD_SIZE = world_sprite_size((67, 64))
GROUND_PADDING = max(ORIGIN_X, ORIGIN_Y)
# Leave the initial player silhouette clear below the beacon.
BEACON_POS = (ARENA_WIDTH / 2, ARENA_HEIGHT / 2 - 88)


def enemy_height(kind):
    """Distance from the ground anchor to the top of the drawn sprite."""
    path, box, (_, foot_y) = ENEMY_ART[kind]
    return fit_size(path, box)[1] * foot_y


class ScenePainter:
    def __init__(self, screen):
        self.screen = screen
        self.camera = Camera()
        self._shadow_cache = OrderedDict()

    @staticmethod
    def make_ground():
        """Bake the platform with a dark stone surround beyond the playable edges."""
        left, top = 0, 0
        right = round(ARENA_WIDTH * SCALE_X)
        bottom = round(ARENA_HEIGHT * SCALE_Y)
        floor = pygame.Rect(left, top, right + 1, bottom + 1)
        ground = pygame.Surface((floor.w, floor.h + 14)).convert()
        ground.fill((17, 13, 34))

        # The lower face and the lit bevel establish the platform's thickness.
        pygame.draw.polygon(ground, (36, 27, 62), [
            (left, bottom), (right, bottom), (right, bottom + 14), (left, bottom + 14)])
        pygame.draw.line(ground, (72, 55, 106), (left, bottom + 14), (right, bottom + 14))
        # Mirror neighboring tiles so their shared edges sample the same source.
        # Tint the floor at bake time to keep pale sprites and red hazards legible.
        tile_size = (math.ceil(VIEW_WIDTH * SCALE_X / 5), math.ceil(VIEW_HEIGHT * SCALE_Y / 3))
        tile = pygame.transform.smoothscale(load_art("ground/base.png"), tile_size)
        tile.fill((117, 111, 158), special_flags=pygame.BLEND_RGB_MULT)
        tiles = {(x, y): pygame.transform.flip(tile, x, y)
                 for x in (False, True) for y in (False, True)}
        ground.set_clip(floor)
        for row in range(math.ceil(floor.h / tile_size[1])):
            for column in range(math.ceil(floor.w / tile_size[0])):
                ground.blit(tiles[column % 2, row % 2],
                            (left + column * tile_size[0], top + row * tile_size[1]))
        ground.set_clip(None)

        center = round(BEACON_POS[0] * SCALE_X), round(BEACON_POS[1] * SCALE_Y)
        for radius in (52, 72, 110):
            rect = pygame.Rect(0, 0, round(radius * 2 * SCALE_X), round(radius * 2 * SCALE_Y))
            rect.center = center
            pygame.draw.ellipse(ground, (86, 77, 127), rect, 1)

        pygame.draw.line(ground, (105, 82, 136), (left, top), (right, top), 2)
        pygame.draw.line(ground, (76, 59, 110), (left, top), (left, bottom), 2)
        pygame.draw.line(ground, (67, 51, 95), (right, top), (right, bottom), 2)
        pygame.draw.line(ground, (120, 93, 150), (left, bottom), (right, bottom), 2)
        for x in range(left + 24, right, 48):
            pygame.draw.line(ground, (57, 43, 83), (x, bottom + 3), (x, bottom + 11))
        for x, sign in ((left, 1), (right, -1)):
            for y, vertical in ((top, 1), (bottom, -1)):
                pygame.draw.line(ground, (175, 137, 152), (x, y), (x + sign * 14, y), 2)
                pygame.draw.line(ground, (175, 137, 152), (x, y), (x, y + vertical * 11), 2)
        surround = pygame.Surface((ground.get_width() + 2 * GROUND_PADDING,
                                   ground.get_height() + 2 * GROUND_PADDING)).convert()
        # Continue the texture beyond the platform so the expanded camera has
        # scenery behind the platform edges when it stops following the player.
        for border_tile in tiles.values():
            border_tile.fill((56, 52, 77), special_flags=pygame.BLEND_RGB_MULT)
        for row in range(math.ceil(surround.get_height() / tile_size[1])):
            for column in range(math.ceil(surround.get_width() / tile_size[0])):
                surround.blit(tiles[column % 2, row % 2],
                              (column * tile_size[0], row * tile_size[1]))
        surround.blit(ground, (GROUND_PADDING, GROUND_PADDING))
        return surround

    def shadow(self, pos, radius, height=0, *, centered=False):
        """Draw a soft ground shadow under the feet or offset from the light."""
        radius_key = max(2, round(radius))
        height_key = max(0, round(height / 4) * 4)
        key = (radius_key, height_key)
        cached = self._shadow_cache.get(key)
        if cached is None:
            spread = 1 + height_key * 0.006
            width = max(8, round(radius_key * 2.2 * SCALE_X * spread))
            ellipse_height = max(4, round(radius_key * 0.90 * spread))
            shadow = pygame.Surface((width + 8, ellipse_height + 8), pygame.SRCALPHA)
            alpha = round(112 / (1 + height_key * 0.025))
            pygame.draw.ellipse(shadow, (0, 5, 12, alpha // 4), shadow.get_rect())
            pygame.draw.ellipse(shadow, (0, 5, 12, alpha // 2), shadow.get_rect().inflate(-4, -4))
            pygame.draw.ellipse(shadow, (0, 5, 12, alpha), shadow.get_rect().inflate(-8, -6))
            cached = shadow
            self._shadow_cache[key] = cached
            if len(self._shadow_cache) > 96:
                self._shadow_cache.popitem(last=False)
        else:
            self._shadow_cache.move_to_end(key)
        anchor = self.camera.project(pos)
        light_offset = 0 if centered else 4
        center = (round(anchor[0] + light_offset + height_key * .18),
                  round(anchor[1] + light_offset + height_key * .10))
        self.screen.blit(cached, cached.get_rect(center=center))

    def ground_ring(self, pos, radius, color, width=1, *, height_scale=1):
        rect = pygame.Rect(0, 0, max(2, round(radius * 2 * SCALE_X)),
                           max(2, round(radius * 2 * SCALE_Y * height_scale)))
        rect.center = self.camera.project(pos)
        pygame.draw.ellipse(self.screen, color, rect, max(1, round(width)))

    def beacon_base(self):
        path = "structures/beacon/base.png"
        self.shadow(BEACON_POS, 26)
        stamp(self.screen, path, self.camera.project(BEACON_POS),
              fit_size(path, BEACON_BASE_SIZE), anchor=(.5, .69))

    def beacon_body(self, elapsed):
        path = "structures/beacon/body.png"
        height = 29 + math.sin(elapsed * 2.2) * 3
        stamp(self.screen, path, self.camera.project(BEACON_POS, height),
              fit_size(path, BEACON_BODY_SIZE), anchor=(.5, 1))

    def enemy(self, enemy, elapsed):
        path, box, feet = ENEMY_ART[enemy.kind]
        stamp(self.screen, path, self.camera.project(enemy.pos), fit_size(path, box), anchor=feet)

    def player(self, player, elapsed):
        visible = player.invulnerable <= 0 or int(player.invulnerable * 18) % 2 == 0
        if visible:
            self.ground_ring(player.pos, player.radius + 3, (110, 146, 182), height_scale=.55)
            if player.move_time is None:
                path = f"characters/player/idle_{player.facing}_00.png"
            else:
                frame = int(player.move_time * PLAYER_MOVE_FPS) % PLAYER_MOVE_FRAMES + 1
                path = f"characters/player/move_{player.facing}_{frame:02d}.png"
            stamp(self.screen, path, self.camera.project(player.pos),
                  PLAYER_SPRITE_SIZE, anchor=PLAYER_SPRITE_ANCHOR)
        if player.shields > 0:
            stamp(self.screen, "effects/status/player_shield.png",
                  self.camera.project(player.pos, 31), SHIELD_SIZE, opacity=.48)
