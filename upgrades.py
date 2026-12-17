"""Legal, distinct upgrade offers and their cumulative player effects."""

from __future__ import annotations

from dataclasses import dataclass
from random import Random
from typing import TYPE_CHECKING

from config import (
    BLADE_ATTACK_RANGE, FORTIFY_HEALTH, PASSIVE_MAX_LEVEL, PASSIVE_PICKUP_STEP,
    PASSIVE_SPEED_STEP, PICKUP_RADIUS, PLAYER_SPEED, POWER_STEP, PULSE_RANGE,
    PULSE_LASER_DURATION,
    WEAPON_MAX_LEVEL, WEAPON_SLOTS, orbit_stats, pulse_stats, shock_stats,
)
from weapons import WEAPON_NAMES

if TYPE_CHECKING:
    from entities import Player


PASSIVE_NAMES = {"stride": "轻步", "magnet": "磁吸"}


@dataclass(frozen=True)
class UpgradeCard:
    key: str
    title: str
    description: str
    category: str


def _weapon_delta(weapon_id: str, level: int) -> str:
    """Generate exact change text from the same balance values as combat."""
    damage, interval, extra = {"pulse": pulse_stats, "orbit": orbit_stats,
                               "shock": shock_stats}[weapon_id](level)
    if level == 1:
        if weapon_id == "pulse":
            return f"每 {interval:g} 秒自动瞄准 {PULSE_RANGE:g} 范围内最近目标，造成 {damage:g} 伤害。"
        if weapon_id == "orbit":
            return f"{extra} 枚刀刃绕身旋转，自动出击 {BLADE_ATTACK_RANGE:g} 范围内敌人，命中造成 {damage:g} 伤害后归位。"
        return f"每 {interval:g} 秒震荡周围 {extra:g} 范围，对所有敌人造成 {damage:g} 伤害。"
    previous_damage, previous_interval, previous_extra = {"pulse": pulse_stats, "orbit": orbit_stats,
                                                         "shock": shock_stats}[weapon_id](level - 1)
    if weapon_id == "pulse":
        if level == 2:
            return f"每发伤害 {previous_damage:g} → {damage:g}。"
        if level == 3:
            return f"可多贯穿 {extra - previous_extra} 个目标，每发最多命中 {extra} 个敌人。"
        return (f"进化为激光，贯穿沿途所有敌人。\n"
                f"每束持续 {PULSE_LASER_DURATION:g} 秒，造成 {damage:g} 伤害。\n"
                f"发射间隔 {interval:g} 秒。")
    if weapon_id == "orbit":
        if level == 2:
            return f"刀刃 {previous_extra} → {extra} 枚，共同环绕护身，自动追击附近敌人。"
        if level == 3:
            return f"刀刃每次命中伤害 {previous_damage:g} → {damage:g}。"
        return f"旋转周期 {previous_interval:g} → {interval:g} 秒。"
    if level == 2:
        return f"震荡半径 {previous_extra:g} → {extra:g}。"
    if level == 3:
        return f"震荡间隔 {previous_interval:g} → {interval:g} 秒。"
    return f"每次震荡伤害 {previous_damage:g} → {damage:g}。"


def _weapon_card(weapon_id: str, current_level: int) -> UpgradeCard:
    new_level = current_level + 1
    progress = f"Lv{current_level} → Lv{new_level}" if current_level else "装配 Lv1"
    return UpgradeCard(key=weapon_id, title=f"{WEAPON_NAMES[weapon_id]} {progress}",
                       description=_weapon_delta(weapon_id, new_level), category="weapon")


def _passive_card(passive_id: str, current_level: int) -> UpgradeCard:
    new_level = current_level + 1
    if passive_id == "stride":
        description = f"移速 {PLAYER_SPEED + current_level * PASSIVE_SPEED_STEP} → {PLAYER_SPEED + new_level * PASSIVE_SPEED_STEP} 像素/秒。"
    else:
        description = f"晶体吸取半径 {PICKUP_RADIUS + current_level * PASSIVE_PICKUP_STEP} → {PICKUP_RADIUS + new_level * PASSIVE_PICKUP_STEP}。"
    return UpgradeCard(key=passive_id,
                       title=f"{PASSIVE_NAMES[passive_id]} Lv{current_level} → Lv{new_level}",
                       description=description, category="passive")


def _supplies(player: Player) -> list[UpgradeCard]:
    return [
        UpgradeCard("power", "强击", f"所有武器每次命中伤害 +{POWER_STEP}。当前加成 +{player.power}。", "supply"),
        UpgradeCard("fortify", "加固", f"当前生命与最大生命各 +{FORTIFY_HEALTH}。最大生命 {player.max_hp:g} → {player.max_hp + FORTIFY_HEALTH:g}。", "supply"),
        UpgradeCard("shield", "护盾", f"增加 1 层护盾，抵消下一次受击。当前 {player.shields} 层。", "supply"),
    ]


def draw_choices(player: Player, rng: Random, *, weapon_slots: int = WEAPON_SLOTS) -> list[UpgradeCard]:
    """Draw three legal unique cards, guaranteeing a weapon when one is legal.

    Supplies only fill a shortage in the finite weapon/passive pool. They are
    deliberately unbounded so every future level remains useful.
    """
    can_equip_weapon = len(player.weapons) < weapon_slots
    weapon_cards = []
    for weapon_id in WEAPON_NAMES:
        current_level = player.weapons.get(weapon_id, 0)
        if 0 < current_level < WEAPON_MAX_LEVEL or (current_level == 0 and can_equip_weapon):
            weapon_cards.append(_weapon_card(weapon_id, current_level))
    pool = list(weapon_cards)
    pool.extend(_passive_card(passive_id, player.passives.get(passive_id, 0))
                for passive_id in PASSIVE_NAMES if player.passives.get(passive_id, 0) < PASSIVE_MAX_LEVEL)
    choices = []
    if weapon_cards:
        preferred = weapon_cards
        if can_equip_weapon and len(player.weapons) == WEAPON_SLOTS:
            preferred = [card for card in weapon_cards if card.key not in player.weapons]
        guaranteed = rng.choice(preferred or weapon_cards)
        choices.append(guaranteed)
        pool.remove(guaranteed)
    count = min(3 - len(choices), len(pool))
    choices.extend(rng.sample(pool, count))
    if len(choices) < 3:
        choices.extend(rng.sample(_supplies(player), 3 - len(choices)))
    rng.shuffle(choices)
    return choices


def apply_upgrade(player: Player, card: UpgradeCard, *, weapon_slots: int = WEAPON_SLOTS) -> None:
    """Apply one offer; reject stale/illegal cards rather than overfill slots."""
    key = card.key
    if card.category == "weapon":
        if key not in WEAPON_NAMES:
            raise ValueError(f"Unknown weapon: {key}")
        level = player.weapons.get(key, 0)
        if level >= WEAPON_MAX_LEVEL or (level == 0 and len(player.weapons) >= weapon_slots):
            raise ValueError(f"Weapon offer is no longer legal: {key}")
        player.weapons[key] = level + 1
    elif card.category == "passive":
        if key not in PASSIVE_NAMES or player.passives.get(key, 0) >= PASSIVE_MAX_LEVEL:
            raise ValueError(f"Passive offer is no longer legal: {key}")
        player.passives[key] = player.passives.get(key, 0) + 1
    elif card.category == "supply":
        if key == "power":
            player.power += POWER_STEP
        elif key == "fortify":
            player.max_hp += FORTIFY_HEALTH
            player.hp += FORTIFY_HEALTH
        elif key == "shield":
            player.shields += 1
        else:
            raise ValueError(f"Unknown supply: {key}")
    else:
        raise ValueError(f"Unknown upgrade category: {card.category}")
