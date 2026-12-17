"""Balance values for the first release of 最后八分钟.

Distances use world pixels; timers use effective combat seconds.
"""

ARENA_WIDTH = 1920
ARENA_HEIGHT = 1080
CANVAS_WIDTH = 1280
CANVAS_HEIGHT = 720
PLAYER_RADIUS = 12
PLAYER_HEALTH = 100
PLAYER_SPEED = 190
PICKUP_RADIUS = 48
HIT_PROTECTION = 0.7
ROUND_DURATION = 480.0
BOSS_WARNING_TIME = 385.0
BOSS_SPAWN_TIME = 390.0
SPAWN_WARNING_TIME = 0.6
ENEMY_LIMIT = 90
ENDLESS_STAGE_DURATION = 60.0
ENDLESS_HEALTH_PER_STAGE = 0.12
ENDLESS_DAMAGE_PER_STAGE = 0.07
ENDLESS_SPEED_BONUS = 0.15
MIN_SPAWN_DISTANCE = 190
VISIBLE_SPAWN_DISTANCE = 410
OFFSCREEN_SPAWN_DISTANCE = 680
OFFSCREEN_SPAWN_CHANCE = 0.55
BOSS_MIN_SPAWN_DISTANCE = 310
BOSS_MAX_SPAWN_DISTANCE = 490
MAX_SIMULATION_STEP = 1 / 60

ENEMY_STATS = {
    "wanderer": {"hp": 12, "speed": 82, "damage": 13, "xp": 1, "radius": 14},
    "runner": {"hp": 22, "speed": 172, "damage": 12, "xp": 2, "radius": 10},
    "guard": {"hp": 100, "speed": 64, "damage": 22, "xp": 4, "radius": 20},
    "boss": {"hp": 1120, "speed": 84, "damage": 27, "xp": 0, "radius": 32},
}

HEART_DROP_CHANCE = {"runner": 0.08, "guard": 0.18}
HEART_HEALING = 15

# End time, interval, number per batch, wanderer / runner / guard weights.
WAVES = (
    (60.0, 0.9, 1, (100, 0, 0)),
    (180.0, 0.65, 1, (75, 25, 0)),
    (300.0, 0.95, 2, (60, 25, 15)),
    (390.0, 0.8, 2, (45, 35, 20)),
    (480.0, 0.8, 1, (65, 25, 10)),
)

BOSS_CHASE_TIME = 5.0
BOSS_TELEGRAPH_TIME = 0.9
BOSS_DASH_DISTANCE = 220
BOSS_DASH_SPEED = 600
BOSS_RECOVERY_TIME = 1.0


def wave_at(elapsed):
    for wave in WAVES:
        if elapsed < wave[0] - 1e-9:
            return wave
    return WAVES[-1]


def endless_wave(stage):
    """Spawn interval, batch size, and enemy weights for a zero-based stage."""
    interval = 0.6 + 1.2 / (stage + 4)
    count = 1 + stage // 2
    runner_weight = 35 * stage / (stage + 2)
    guard_weight = 55 * max(0, stage - 1) / (stage + 4)
    return interval, count, (100 - runner_weight - guard_weight, runner_weight, guard_weight)


def experience_needed(level):
    return 5 + 3 * (level - 1)


# Weapon data are cumulative at each level: damage, interval, extra statistic.
# The extra statistic is bullet target count, orbit blade count, or shock radius.
# Max-level pulse replaces its bullet with an unlimited-piercing laser.
WEAPON_MAX_LEVEL = 4
WEAPON_SLOTS = 2
THIRD_WEAPON_UNLOCK_LEVEL = 15
PULSE_LEVELS = (
    (12.0, 0.65, 1),
    (18.0, 0.65, 1),
    (18.0, 0.65, 2),
    (18.0, 0.42, 2),
)
ORBIT_LEVELS = (
    (10.0, 2.0, 1),
    (10.0, 2.0, 2),
    (16.0, 2.0, 2),
    (16.0, 1.4, 2),
)
SHOCK_LEVELS = (
    (12.0, 3.0, 85.0),
    (12.0, 3.0, 115.0),
    (12.0, 2.2, 115.0),
    (22.0, 2.2, 115.0),
)
BULLET_SPEED = 720.0
BULLET_LIFETIME = 1.5
PULSE_RANGE = 320.0
PULSE_LASER_DURATION = 0.3
PULSE_LASER_LENGTH = 640.0
PULSE_LASER_RADIUS = 7.0
ORBIT_RADIUS = 58.0
BLADE_RADIUS = 9.0
BLADE_HIT_COOLDOWN = 0.5
BLADE_ATTACK_RANGE = 180.0
BLADE_SPEED = 620.0
BLADE_RETURN_SPEED = 720.0
PASSIVE_SPEED_STEP = 15
PASSIVE_PICKUP_STEP = 20
PASSIVE_MAX_LEVEL = 2
POWER_STEP = 1
FORTIFY_HEALTH = 6


def pulse_stats(level):
    """Damage, seconds per shot, bullet targets (unused for max-level laser)."""
    return PULSE_LEVELS[level - 1]


def orbit_stats(level):
    """Damage, seconds per orbit, blade count."""
    return ORBIT_LEVELS[level - 1]


def shock_stats(level):
    """Damage, seconds per shock, radius."""
    return SHOCK_LEVELS[level - 1]
