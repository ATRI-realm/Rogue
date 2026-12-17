"""Small simulation data objects. All positions remain floating point."""

from dataclasses import dataclass, field

from pygame.math import Vector2

from config import (
    ARENA_HEIGHT, ARENA_WIDTH, BOSS_CHASE_TIME, ENEMY_STATS, PICKUP_RADIUS,
    PLAYER_HEALTH, PLAYER_RADIUS, PLAYER_SPEED, SPAWN_WARNING_TIME,
    PASSIVE_SPEED_STEP, PASSIVE_PICKUP_STEP,
)


@dataclass
class Player:
    pos: Vector2 = field(default_factory=lambda: Vector2(ARENA_WIDTH / 2, ARENA_HEIGHT / 2))
    radius: float = PLAYER_RADIUS
    hp: float = PLAYER_HEALTH
    max_hp: float = PLAYER_HEALTH
    invulnerable: float = 0.0
    weapons: dict = field(default_factory=lambda: {"pulse": 1})
    passives: dict = field(default_factory=lambda: {"stride": 0, "magnet": 0})
    power: int = 0
    shields: int = 0
    facing: str = "down"
    move_time: float | None = None

    @property
    def speed(self):
        return PLAYER_SPEED + PASSIVE_SPEED_STEP * self.passives.get("stride", 0)

    @property
    def pickup_radius(self):
        return PICKUP_RADIUS + PASSIVE_PICKUP_STEP * self.passives.get("magnet", 0)


@dataclass
class Enemy:
    uid: int
    kind: str
    pos: Vector2
    hp: float = 0
    max_hp: float = 0
    radius: float = 0
    speed: float = 0
    damage: float = 0
    xp: int = 0
    alive: bool = True
    blade_cooldown: float = 0
    phase: str = "chase"
    phase_timer: float = BOSS_CHASE_TIME
    dash_direction: Vector2 = field(default_factory=lambda: Vector2(0, 1))
    dash_origin: Vector2 = field(default_factory=Vector2)

    def __post_init__(self):
        self.pos = Vector2(self.pos)
        stats = ENEMY_STATS[self.kind]
        self.hp = self.max_hp = stats["hp"]
        self.radius = stats["radius"]
        self.speed = stats["speed"]
        self.damage = stats["damage"]
        self.xp = stats["xp"]
        self.dash_origin = self.pos.copy()


@dataclass
class Bullet:
    pos: Vector2
    velocity: Vector2
    damage: float
    remaining_hits: int
    radius: float = 4
    ttl: float = 1.5
    hit_ids: set = field(default_factory=set)


@dataclass
class LaserBeam:
    pos: Vector2
    direction: Vector2
    damage: float
    length: float
    radius: float
    duration: float
    max_duration: float
    hit_ids: set[int] = field(default_factory=set)


@dataclass
class Blade:
    pos: Vector2
    velocity: Vector2 = field(default_factory=Vector2)
    phase: str = "orbit"
    target_id: int | None = None


@dataclass
class Gem:
    pos: Vector2
    value: int
    attracted: bool = False
    radius: float = 4


@dataclass
class Heart:
    pos: Vector2
    attracted: bool = False


@dataclass
class SpawnWarning:
    pos: Vector2
    kind: str
    remaining: float = SPAWN_WARNING_TIME
    total: float = SPAWN_WARNING_TIME


@dataclass
class Effect:
    kind: str
    pos: Vector2
    duration: float
    max_duration: float
    radius: float = 0
    text: str = ""
