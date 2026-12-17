"""Palette and cached ornament surfaces for the crystal interface."""

import math
from functools import lru_cache
from random import Random

import pygame


BG = (14, 12, 28)
TEXT = (249, 242, 255)
MUTED = (184, 174, 209)
DIM = (151, 138, 182)
LINE = (77, 61, 111)
ACCENT = (183, 159, 247)
GOLD = (253, 218, 167)
GOLD_EDGE = (143, 113, 104)
ROSE = (255, 145, 167)
INK = (38, 26, 75)
INK_SOFT = (57, 42, 91)


def diamond(surface, pos, radius, color, width=0):
    x, y = pos
    half_width = max(2, round(radius * .7))
    pygame.draw.polygon(surface, color, ((x, y - radius), (x + half_width, y),
                                         (x, y + radius), (x - half_width, y)), width)


def flourish(surface, pos, half_span, color=GOLD_EDGE):
    x, y = pos
    pygame.draw.line(surface, color, (x - half_span, y), (x - 9, y))
    pygame.draw.line(surface, color, (x + 9, y), (x + half_span, y))
    diamond(surface, pos, 5, color)


def _chamfer(rect, cut):
    x, y, r, b = rect.left, rect.top, rect.right - 1, rect.bottom - 1
    return ((x + cut, y), (r - cut, y), (r, y + cut), (r, b - cut),
            (r - cut, b), (x + cut, b), (x, b - cut), (x, y + cut))


@lru_cache(maxsize=32)
def panel_art(size, edge=LINE, cut=9, *, alpha=255):
    """A dark amethyst panel with beveled borders."""
    w, h = size
    panel = pygame.Surface(size, pygame.SRCALPHA)
    for y in range(h):
        fraction = y / max(1, h - 1)
        inset = max(0, cut - y, cut - h + 1 + y)
        color = (round(42 - 21 * fraction), round(32 - 16 * fraction),
                 round(67 - 30 * fraction), alpha)
        pygame.draw.line(panel, color, (inset, y), (w - 1 - inset, y))
    pygame.draw.polygon(panel, (*edge, min(255, alpha + 45)), _chamfer(panel.get_rect(), cut), 1)
    inner = panel.get_rect().inflate(-8, -8)
    pygame.draw.polygon(panel, (61, 47, 88, alpha), _chamfer(inner, max(2, cut - 2)), 1)
    return panel


@lru_cache(maxsize=8)
def speaker_icon(color, muted):
    """Supersample the small speaker and its two sound waves."""
    icon = pygame.Surface((128, 128), pygame.SRCALPHA)
    pygame.draw.polygon(icon, color, ((12, 48), (32, 48), (60, 24),
                                      (60, 104), (32, 80), (12, 80)))
    if muted:
        for dy in (-17, 17):
            pygame.draw.line(icon, color, (79, 64-dy), (113, 64+dy), 9)
    else:
        for radius in (25, 47):
            arc = [(64 + radius * math.cos(i / 20), 64 + radius * math.sin(i / 20))
                   for i in range(-16, 17)]
            pygame.draw.lines(icon, color, False, arc, 9)
    return pygame.transform.smoothscale(icon, (32, 32))


@lru_cache(maxsize=4)
def aura(size, color):
    """Soft transparent glow, reused for hover and modal highlights."""
    low = pygame.Surface((48, 48), pygame.SRCALPHA)
    for y in range(48):
        for x in range(48):
            radius = math.hypot((x - 23.5) / 23.5, (y - 23.5) / 23.5)
            low.set_at((x, y), (*color, round(137 * max(0, 1 - radius) ** 1.6)))
    return pygame.transform.smoothscale(low, size)


@lru_cache(maxsize=1)
def title_art(size):
    """Star field and gold orbit behind the existing beacon sprites."""
    w, h = size
    center = (w // 2 + 242, 309)
    background = pygame.Surface(size)
    for y in range(h):
        fraction = y / (h - 1)
        color = (round(15 + 16 * fraction), round(13 + 7 * fraction), round(33 + 23 * fraction))
        pygame.draw.line(background, color, (0, y), (w, y))
    for fade, color in (((742, 688), (103, 68, 178)), ((497, 502), (146, 98, 192))):
        glow = aura(fade, color)
        background.blit(glow, glow.get_rect(center=center))

    rng = Random(48)
    for _ in range(125):
        x, y = rng.randrange(40, w - 40), rng.randrange(40, h - 55)
        tint = rng.randrange(44, 92) if x > w // 2 - 15 else rng.randrange(30, 58)
        pygame.draw.circle(background, (tint, tint - 8, tint + 22), (x, y), rng.choice((1, 1, 1, 2)))
    for radius, color in ((124, (66, 48, 104)), (197, (118, 83, 115)), (214, (70, 52, 101))):
        pygame.draw.circle(background, color, center, radius, 1)
    pygame.draw.line(background, (71, 51, 98), (center[0], 68), (center[0], 544))
    pygame.draw.line(background, (71, 51, 98), (center[0] - 237, center[1]), (center[0] + 237, center[1]))
    for angle in (0, math.pi / 2, math.pi, math.pi * 1.5):
        x = center[0] + round(197 * math.cos(angle))
        y = center[1] + round(197 * math.sin(angle))
        diamond(background, (x, y), 7, GOLD_EDGE, 1)
    for dx, y, radius in ((-178, 165, 9), (160, 213, 12), (-151, 438, 8), (190, 448, 6),
                          (-87, 104, 5), (203, 109, 4), (107, 500, 7)):
        x = center[0] + dx
        diamond(background, (x, y), radius, GOLD_EDGE, 1)
        pygame.draw.circle(background, GOLD, (x, y), 1)
    pygame.draw.polygon(background, (82, 60, 106), _chamfer(background.get_rect().inflate(-40, -40), 22), 1)
    return background
