"""Conservative, read-only audit of missed immediate attack wins.

This module does not modify policy, replay hidden information, or use RNG.
Only deterministic proofs already supported by tactical_finish are compared.
"""
from tactical_finish import _choices, _one


def missed_immediate_win(battle, attack, target_slot=None):
    """Return a serializable error record, or None when not proven.

    The caller supplies the attack actually selected and its target slot.
    Unknown/non-deterministic actions are intentionally not classified.
    """
    if battle.finished:
        return None
    player = battle.players[battle.current]
    if player.active is None:
        return None
    legal = battle.available_attacks(player.active, player.all_in_play())
    if attack not in legal:
        return None
    selected = _one(battle, attack, target_slot)
    if selected is None or selected.result == 'win':
        return None
    winning = next((proof for proof in _choices(battle, legal)
                    if proof.result == 'win'), None)
    if winning is None:
        return None
    return {
        'kind': 'missed_immediate_win',
        'turn': battle.turn,
        'player': battle.current,
        'chosen_attack': attack.name,
        'chosen_target_slot': target_slot,
        'chosen_result': selected.result,
        'winning_attack': winning.attack.name,
        'winning_target_slot': winning.target_slot,
        'winning_result': winning.result,
        'confidence': 'deterministic_public_state',
    }
