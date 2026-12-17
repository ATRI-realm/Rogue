"""Shared combat viewport for rendering and on/off-screen spawn selection."""

import pygame

from config import ARENA_HEIGHT, ARENA_WIDTH, CANVAS_HEIGHT, CANVAS_WIDTH


VIEW_WIDTH = 960
VIEW_HEIGHT = 540
VIEWPORT = pygame.Rect(0, 0, CANVAS_WIDTH, CANVAS_HEIGHT)
VIEW_SCALE = CANVAS_WIDTH / VIEW_WIDTH
SCALE_X = 0.95 * VIEW_SCALE
SCALE_Y = 0.84 * VIEW_SCALE
# Leave room to draw the sides of the platform and sprites at its far edge.
ORIGIN_X = round(24 * VIEW_SCALE)
ORIGIN_Y = round(58 * VIEW_SCALE)


def world_sprite_size(size):
    return tuple(round(length * VIEW_SCALE) for length in size)


class Camera:
    def __init__(self, target=(VIEW_WIDTH / 2, VIEW_HEIGHT / 2)):
        self.track(target)

    def track(self, target):
        x = max(0, min(ARENA_WIDTH - VIEW_WIDTH, target[0] - VIEW_WIDTH / 2))
        y = max(0, min(ARENA_HEIGHT - VIEW_HEIGHT, target[1] - VIEW_HEIGHT / 2))
        # Snap to the projected center so the tracked player stays on one pixel.
        center_x, center_y = VIEW_WIDTH / 2, VIEW_HEIGHT / 2
        self.origin_x = ORIGIN_X + round(center_x * SCALE_X) - round((x + center_x) * SCALE_X)
        self.origin_y = ORIGIN_Y + round(center_y * SCALE_Y) - round((y + center_y) * SCALE_Y)

    def project(self, pos, height=0):
        return (self.origin_x + round(pos[0] * SCALE_X),
                self.origin_y + round(pos[1] * SCALE_Y - height))

    def contains(self, pos, margin=0):
        x, y = self.project(pos)
        margin *= VIEW_SCALE
        return (VIEWPORT.left - margin <= x < VIEWPORT.right + margin
                and VIEWPORT.top - margin <= y < VIEWPORT.bottom + margin)
