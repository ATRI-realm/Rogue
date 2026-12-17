"""Load and prepare the game's PNG artwork in logical screen pixels."""

from functools import lru_cache
from pathlib import Path

import pygame


ASSET_ROOT = Path(__file__).resolve().parent / "assets"


@lru_cache(maxsize=None)
def load_art(path):
    image = pygame.image.load(ASSET_ROOT / path)
    if path.startswith("ui/buttons/"):
        # Use the same canvas in all three states so the frame does not jump.
        width, height = image.get_size()
        inset_x, inset_y = round(width * .024), round(height * .05)
        image = image.subsurface(image.get_rect().inflate(-2 * inset_x, -2 * inset_y))
    # Keep the full animation canvas so every frame uses the same foot anchor.
    elif image.get_masks()[3] and not path.startswith(
        ("characters/player/idle_", "characters/player/move_")
    ):
        threshold = 12 if path.startswith(("effects/", "pickups/", "weapons/")) else 32
        bounds = image.get_bounding_rect(min_alpha=threshold).inflate(8, 8)
        image = image.subsurface(bounds.clip(image.get_rect()))
    # Keep only screen-sized masters in memory. PNGs stay intact on disk.
    width, height = image.get_size()
    if max(width, height) > 512:
        scale = 512 / max(width, height)
        image = pygame.transform.smoothscale(image, (round(width * scale), round(height * scale)))
    if pygame.display.get_surface() is not None:
        return image.convert_alpha() if image.get_masks()[3] else image.convert()
    return image.copy()


def preload_art():
    """Decode PNGs before the first interactive frame."""
    for path in ASSET_ROOT.rglob("*.png"):
        load_art(path.relative_to(ASSET_ROOT).as_posix())


@lru_cache(maxsize=256)
def fit_size(path, box):
    width, height = load_art(path).get_size()
    scale = min(box[0] / width, box[1] / height)
    return max(1, round(width * scale)), max(1, round(height * scale))


@lru_cache(maxsize=512)
def _variant(path, size, angle, opacity):
    image = pygame.transform.smoothscale(load_art(path), size)
    if angle:
        image = pygame.transform.rotate(image, angle)
    if opacity != 255:
        image.set_alpha(opacity)
    return image


def stamp(surface, path, pos, size, *, anchor=(.5, .5), angle=0, opacity=1):
    """Place a sprite by a normalized anchor, including after rotation."""
    size = max(1, round(size[0])), max(1, round(size[1]))
    angle = (round(angle / 3) * 3) % 360
    alpha = max(0, min(15, round(opacity * 15))) * 17
    if not alpha:
        return
    image = _variant(path, size, angle, alpha)
    offset = pygame.Vector2((.5 - anchor[0]) * size[0], (.5 - anchor[1]) * size[1])
    if angle:
        offset.rotate_ip(-angle)
    surface.blit(image, image.get_rect(center=(round(pos[0] + offset.x), round(pos[1] + offset.y))))


@lru_cache(maxsize=32)
def button_art(state, size):
    """Stretch the plain bands while keeping the wings and central gem in proportion."""
    source = load_art(f"ui/buttons/{state}.png")
    width, height = size
    source_width, source_height = source.get_size()
    scale = height / source_height
    if width <= round(source_width * scale):
        return pygame.transform.smoothscale(source, size)

    left, gem_left, gem_right, right = [round(source_width * fraction) for fraction in (.24, .35, .65, .76)]
    edge_width = round(left * scale)
    gem_width = round((gem_right - gem_left) * scale)
    band, extra = divmod(width - 2 * edge_width - gem_width, 2)
    result = pygame.Surface(size, pygame.SRCALPHA)
    breaks = (0, left, gem_left, gem_right, right, source_width)
    widths = (edge_width, band, gem_width, band + extra, edge_width)
    x = 0
    for start, end, target_width in zip(breaks, breaks[1:], widths):
        piece = source.subsurface((start, 0, end - start, source_height))
        result.blit(pygame.transform.smoothscale(piece, (target_width, height)), (x, 0))
        x += target_width
    return result
