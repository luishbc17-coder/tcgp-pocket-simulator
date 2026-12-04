"""Optional 0.9.15 policy: prove deterministic finishing plays from public state.

Do not sample hidden cards or consume the real RNG. This deliberately does not
run Checkup or forecast the opponent's actions; a proof ends at attack KOs.
"""
from copy import copy
from dataclasses import dataclass

from battle_engine import ALL_BENCH_HIT, TYPED_SELF_DISCARD, Attack, Battle, InPlay, Player, RuleError
from planning_agent import PlanningAgentV0914


_TARGETED = frozenset({
    'water_snipe_130_discard', 'ice_blade', 'snipe_10_bench', 'snipe_20_bench', 'bench_only_30', 'bench_only_50',
})
# Conservative allowlist. Effects requiring hidden info, a flip, a random
# roll, or inference about a future turn are delegated to the old policy.
_SAFE = _TARGETED | frozenset({
    '', 'heal_self_30', 'bench_plus_30', 'recoil_10', 'recoil_20', 'recoil_50', 'head_smash_recoil', 'merciless_strike', 'frenzied_blade',
    'item_lock_next_turn', 'sleep_active', 'both_benches_times_20',
    'mega_burst', 'scorching_interruption', 'fire_extra_2_plus_60', 'lightning_each_plus_20', 'basic_plus_50',
    'discard_all_self_energy', 'cursed_jewel', 'discard_2_lightning', *TYPED_SELF_DISCARD,
    'lightning_board_4_plus_70', 'evolution_plus_80', 'poison_and_sleep',
    'trainer_lock_next_turn', 'stiffen', 'discard_fire_1_burn',
    'brick_break', 'stompy_jammer', 'severe_gas', 'fire_fang_incineroar', 'scar_charged_smash', 'brave_buddies', 'gold_breaker', 'feisty_flames', 'enhanced_blade', 'power_press_fighting', 'exciting_voltage',
    'burn_if_stadium', 'lock_retreat', 'discard_grass_1_poison',
    *ALL_BENCH_HIT, 'own_point_bonus_30', 'against_ex_plus_30',
    'extra_fighting_plus_50', 'teary_attack', 'psychic_board_plus_20', 'hexing_flight', 'both_active_energy_5', 'stadium_plus_40',
})


class _NonDeterministic(Exception):
    pass


class _NoRandom:
    def __getattr__(self, name):
        raise _NonDeterministic(name)


class _AttackPreview(Battle):
    """Battle with exactly the observed table and dummy hand/deck zones."""

    def __init__(self, real: Battle, player: int | None = None):
        turn = real.current if player is None else player
        self.players = []
        for index, p in enumerate(real.players):
            own = index == turn
            board = []
            for mon in p.all_in_play():
                cloned = copy(mon)
                cloned.energy = list(mon.energy)
                cloned.pre_evolutions = list(mon.pre_evolutions)
                board.append(cloned)
            self.players.append(Player(
                deck=[], energy_types=p.energy_types if own else (),
                active=board[0] if board else None, bench=board[1:], points=p.points,
                energy_used=p.energy_used if own else False, retreated=p.retreated if own else False,
                supporter_used=p.supporter_used if own else False,
                zone_energy=getattr(p,'zone_energy',None) if own else None,
                retreat_discount=p.retreat_discount if own else 0,
                eevee_attack_bonus=getattr(p,'eevee_attack_bonus',0) if own else 0,
                korrina_boost=getattr(p,'korrina_boost',False) if own else False,
                active_damage_supporter=p.active_damage_supporter if own else '',
                clemont_damage_bonus=getattr(p,'clemont_damage_bonus',0) if own else 0,
            ))
        self.current = turn
        self.turn = real.turn
        self.first = real.first
        self.stadium = real.stadium
        self.rng = _NoRandom()
        self.finished = False
        self.winner = None
        self.log = []
        self._in_turn = True

    def end_turn(self):
        # Damage, retaliation and all same-attack KOs have already resolved.
        self._in_turn = False


@dataclass(frozen=True)
class Proof:
    attack: Attack
    target_slot: int | None
    result: str
    own_points: int
    enemy_points: int

    def rank(self):
        return (
            {'win': 3, 'ongoing': 2, 'draw': 1, 'loss': 0}[self.result],
            self.own_points - self.enemy_points, self.own_points,
        )


def _one(real: Battle, attack: Attack, slot=None, *, retreat=None, attach=None, attack_supporter=None):
    if attack.effect not in _SAFE or real.finished:
        return None
    view = _AttackPreview(real)
    own, foe = view.players[view.current], view.players[1-view.current]
    p0, p1 = own.points, foe.points
    try:
        if attach is not None:
            view.attach(own.all_in_play()[attach])
        if retreat is not None:
            view.retreat(own.all_in_play()[retreat])
        if view.finished:
            # An ability triggered by attaching can itself end the game.
            # Fall back to the regular planner in that case.
            return None
        target = foe.all_in_play()[slot] if slot is not None else None
        if attack_supporter is not None:
            own.active_damage_supporter = attack_supporter
        view.attack(attack, target=target)
    except (RuleError, _NonDeterministic, IndexError):
        return None
    result = ('ongoing' if not view.finished else
              'draw' if view.winner is None else 'win' if view.winner == view.current else 'loss')
    return Proof(attack, slot, result, own.points-p0, foe.points-p1)


def _choices(battle, available, *, retreat=None, attach=None, include_default=False):
    foe = battle.players[1-battle.current]
    for attack in available:
        if attack.effect in ('water_snipe_130_discard', 'ice_blade'):
            slots = list(range(len(foe.all_in_play())))
        elif attack.effect in _TARGETED:
            slots = list(range(1,len(foe.all_in_play())))
        else:
            slots = []
        if not slots or include_default:
            slots.append(None)
        for slot in slots:
            result = _one(battle,attack,slot,retreat=retreat,attach=attach)
            if result is not None:
                yield result


class TacticalFinishAgent(PlanningAgentV0914):
    """v0.9.15: keep the baseline, then verify deterministic KO opportunities."""

    policy_name = 'planning_v0915'

    @staticmethod
    def _has_win(battle, *, retreat=None, attach=None):
        player = battle.players[battle.current]
        mon = player.active if retreat is None else player.all_in_play()[retreat]
        if mon is None:
            return False
        return any(p.result=='win' for p in _choices(
            battle,battle.available_attacks(mon, player.all_in_play()),retreat=retreat,attach=attach))

    def select_energy_target(self, player):
        b = self._context_battle
        if (b is not None and not player.energy_used and (b.turn!=0 or b.current!=b.first)
                and player.active and player.points >= 1
                and not self._has_win(b)):
            # Audit an immediate legal attachment, no hypothetical new cards.
            for slot, mon in enumerate(player.all_in_play()):
                if slot==0 and self._has_win(b,attach=0):
                    self._note('tactical_finish','carregar '+mon.card.name,[],
                               'Energia do turno libera ataque com vitória imediata verificada.')
                    return mon
                if slot>0 and not player.retreated and self._has_win(b,attach=slot,retreat=slot):
                    self._note('tactical_finish','carregar '+mon.card.name,[],
                               'Energia e recuo legal liberam ataque com vitória imediata verificada.')
                    return mon
        return super().select_energy_target(player)

    def _retreat_option(self,battle):
        p = battle.players[battle.current]
        if p.active and p.bench and not p.retreated and p.active.can_retreat:
            if self._has_win(battle):
                return None
            for slot in range(1,len(p.all_in_play())):
                if self._has_win(battle,retreat=slot):
                    return p.all_in_play()[slot]
        return super()._retreat_option(battle)

    def _execute_attack(self,battle,viable):
        proofs=list(_choices(battle,viable))
        win=next((x for x in proofs if x.result=='win'),None)
        if win:
            return self._play_proof(battle, win)
        lorelei = self._lorelei_target_ko(battle, viable)
        if lorelei:
            attack, supporter, target = lorelei
            foes = battle.players[1-battle.current].all_in_play()
            slot = next((j for j, mon in enumerate(foes) if mon is target), None)
            boosted_proof = _one(battle, attack, slot, attack_supporter=supporter.effect)
            if boosted_proof is not None and boosted_proof.own_points > 0 and boosted_proof.result != 'loss' and (
                    not proofs or boosted_proof.rank() > max(proof.rank() for proof in proofs)):
                battle.play_trainer(supporter)
                return self._play_proof(battle, boosted_proof)
        boosted = self._damage_supporter_ko(battle, viable, allow_tempo=True)
        if boosted:
            attack, supporter = boosted
            battle.play_trainer(supporter)
            return self._execute_selected(battle, attack)
        fallback=self._choose_attack(battle,viable)
        default=_one(battle,fallback)
        if default is not None:
            candidates = [x for x in proofs if x.attack==fallback or default.result=='loss']
            if candidates:
                best=max(candidates,key=lambda x:x.rank())
                if best.rank()>default.rank():
                    return self._play_proof(battle,best)
        self._execute_selected(battle,fallback)

    def _play_proof(self,battle,proof):
        foe=battle.players[1-battle.current]
        target=foe.all_in_play()[proof.target_slot] if proof.target_slot is not None else None
        detail='vitória imediata no tabuleiro aberto' if proof.result=='win' else 'melhor troca de pontos no tabuleiro aberto'
        where=f' em {target.card.name}' if target else ''
        battle.log.append(f'P{battle.current} IA tática: {proof.attack.name}{where}; {detail}')
        self._note('tactical_finish',proof.attack.name+where,[],detail)
        self._iris_drayden_when_useful(battle, proof.attack)
        battle.attack(proof.attack,target=target)
