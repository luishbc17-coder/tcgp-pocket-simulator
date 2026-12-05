"""v0.9.16: bounded observation of real audited action boundaries.
No RNG, no policy changes, no claim of causality. One observer per game.
"""
from collections import Counter
from battle_engine import Battle
from battle_metrics import ATTACK, DIVING

ISSUES = {
    'no_attack': ('Terminou sem ataque resolvido', 'Testar atacante barato, compra ou aceleração.'),
    'late_attack': ('Alcançou 2º turno próprio sem ataque resolvido até o fim dele', 'Testar custo de ataque, energização e escolha de ativo inicial.'),
    'energy_block': ('Encerrou turno sem tentar ataque: custo de Energia não atendido', 'Testar energizadores, transferências e ataques de menor custo.'),
    'status_block': ('Encerrou turno sem tentar ataque: sono ou paralisia', 'Testar cura de condições ou proteção.'),
    'payable_no_attempt': ('Encerrou turno sem tentar ataque apesar de custo atendido', 'Revisar decisões da IA e restrições adicionais; não implica erro de pilotagem.'),
    'focus_absent': ('Nenhum Pokémon em foco entrou em jogo', 'Testar busca, linha evolutiva e quantidade de cópias.'),
    'focus_late': ('Alcançou 3º turno próprio sem foco em jogo até o fim dele', 'Testar consistência e velocidade da evolução.'),
    'focus_no_attack': ('Foco entrou em jogo, mas não resolveu ataque', 'Testar energização, recuo, proteção ou atacante secundário.'),
    'empty_board': ('Partida terminou sem Pokémon no campo', 'Desfecho terminal; investigar os turnos anteriores, não tratar como causa.'),
    'unused_zone': ('Encerrou turno sem utilizar Energia disponível da Zona', 'Revisar alvos e decisões de anexação; pode ser intencional.'),
    'coin_block': ('Tentativa de ataque bloqueada por moeda de condição/restrição', 'Testar meios de contornar condições; verificar variância.'),
}

class MatchObserver:
    def __init__(self, battle, side, focus_ids=()):
        self.side = side
        self.focus = frozenset(focus_ids)
        self.seen, self.used, self.flags = set(), set(), set()
        self.turn_counts = Counter()
        self.first_attack = None
        self.focus_first = None
        self.focus_attack = False
        self.attempt_turns = set()
        self.attack_count = 0
        self.attacks_by_card = Counter()
        self.focus_in_hand = False
        self.focus_count = 0
        self.cards = {c.id:c.name for c in battle.players[side].starting_roster}
        self.trainers = {c.id for c in battle.players[side].starting_roster if c.kind != 'pokemon'}
        self.observe(battle)

    def observe(self, b):
        p = b.players[self.side]
        self.seen.update(c.id for c in p.hand)
        self.focus_in_hand = self.focus_in_hand or any(c.id in self.focus for c in p.hand)
        for mon in p.all_in_play():
            self.seen.add(mon.card.id)
            if mon.card.id in self.focus and self.focus_first is None:
                self.focus_first = p.turns_taken

    def before(self, b, action, args, kwargs):
        if b.current != self.side:
            return None
        p = b.players[self.side]
        if action == 'attack':
            return (p.turns_taken, p.active.card.id if p.active else None, len(b.log))
        if action == 'end_turn' and not b.finished:
            t = p.turns_taken
            self.turn_counts['observed_turn_ends'] += 1
            # Attack calls end_turn internally. Its attempt is marked before execution.
            if t not in self.attempt_turns and p.active:
                if not p.active.can_attack:
                    key = 'status_block'
                elif not any(Battle.can_pay_energy(p.active, a, b.players[1-self.side].active,
                              attack_supporter=p.active_damage_supporter)
                              for a in Battle.available_attacks(p.active,p.all_in_play())):
                    key = 'energy_block' if Battle.available_attacks(p.active,p.all_in_play()) else None
                else:
                    key = 'payable_no_attempt'
                if key:
                    self.flags.add(key); self.turn_counts[key] += 1
            if p.zone_energy is not None and not p.energy_used:
                self.flags.add('unused_zone'); self.turn_counts['unused_zone'] += 1
        if action in ('play_trainer','equip_tool','play_stadium','rare_candy'):
            card = args[0] if args else kwargs.get({'equip_tool':'tool','rare_candy':'candy'}.get(action,'card'))
            if card is not None:
                return card.id
        return None

    def after(self, b, action, token):
        if action == 'attack' and token is not None:
            turn, cid, cursor = token
            events = b.log[cursor:]
            resolved = any((m := ATTACK.match(e) or DIVING.match(e)) and int(m.group(1)) == self.side for e in events)
            if resolved:
                self.attack_count += 1
                self.attacks_by_card[cid] += 1
                if self.first_attack is None: self.first_attack = turn
                if cid in self.focus:
                    self.focus_attack = True; self.focus_count += 1
            elif any(e in (f'P{self.side} Confusion: tails',f'P{self.side} Mirror Shot restriction: tails') for e in events):
                self.flags.add('coin_block')
        elif action in ('play_trainer','equip_tool','play_stadium','rare_candy') and token is not None:
            self.used.add(token); self.seen.add(token)
        self.observe(b)

    def finish(self,b):
        p = b.players[self.side]
        if self.first_attack is None: self.flags.add('no_attack')
        if p.turns_taken >= 2 and (self.first_attack is None or self.first_attack > 2): self.flags.add('late_attack')
        if not p.all_in_play(): self.flags.add('empty_board')
        if self.focus:
            if self.focus_first is None: self.flags.add('focus_absent')
            if p.turns_taken >= 3 and (self.focus_first is None or self.focus_first > 3): self.flags.add('focus_late')
            if self.focus_first is not None and not self.focus_attack: self.flags.add('focus_no_attack')
        return self

class MatchDiagnostics:
    def __init__(self, focus_ids=()):
        self.focus = tuple(sorted(set(focus_ids)))
        self.groups = {k:Counter() for k in ('win','loss','draw')}
        self.cards = {}
        self.first_attacks = {k:Counter() for k in self.groups}
        self.pokemon_attacks = {k:Counter() for k in self.groups}
        self.turns = {k:Counter() for k in self.groups}

    def record(self, observer, outcome):
        k = {'left':'win','right':'loss','draw':'draw'}[outcome]
        g = self.groups[k]; g['games'] += 1; g.update(observer.flags)
        g['attacks'] += observer.attack_count; g['focus_attacks'] += observer.focus_count
        self.turns[k].update(observer.turn_counts)
        self.first_attacks[k][str(observer.first_attack) if observer.first_attack is not None else 'none'] += 1
        self.pokemon_attacks[k].update(observer.attacks_by_card)
        if self.focus and observer.focus_in_hand:
            g['focus_seen_in_hand'] += 1
        for cid in observer.trainers:
            c = self.cards.setdefault(cid, {'name':observer.cards[cid], 'groups':{x:Counter() for x in self.groups}})['groups'][k]
            c['games'] += 1
            c['seen'] += cid in observer.seen
            c['used'] += cid in observer.used
            c['seen_unused'] += cid in observer.seen and cid not in observer.used

    def report(self):
        issues = []
        wins, losses = self.groups['win']['games'], self.groups['loss']['games']
        for key,(label,suggestion) in ISSUES.items():
            if key.startswith('focus_') and not self.focus: continue
            a,b = self.groups['loss'][key],self.groups['win'][key]
            if not a and not b and not self.groups['draw'][key]: continue
            lr,wr = a/losses if losses else None,b/wins if wins else None
            delta = lr-wr if lr is not None and wr is not None else None
            issues.append(dict(key=key,label=label,loss_games=a,win_games=b,draw_games=self.groups['draw'][key],
                loss_rate=lr,win_rate=wr,excess_loss_rate=delta,hypothesis=suggestion,
                exploratory=True, terminal=(key=='empty_board'), sufficient_groups=wins>=20 and losses>=20))
        issues.sort(key=lambda r:(r['key']=='empty_board',-(r['excess_loss_rate'] if r['excess_loss_rate'] is not None else -2),-r['loss_games'],r['key']))
        return {'schema':1,'focus_ids':list(self.focus),'groups':{k:dict(v) for k,v in self.groups.items()},
                'turn_counts':{k:dict(v) for k,v in self.turns.items()},'issues':issues,
                'first_attack_own_turn':{k:dict(v) for k,v in self.first_attacks.items()},
                'attacks_by_card_id':{k:dict(v) for k,v in self.pokemon_attacks.items()},
                'trainers':{cid:{'name':c['name'],'groups':{k:dict(v) for k,v in c['groups'].items()}} for cid,c in sorted(self.cards.items())},
                'note':'Indicadores observacionais em partidas válidas; podem coexistir. Taxas por grupo de resultado (todos os jogos do grupo). Mão observada nas fronteiras de ações; não registra compras transitórias. Uso não prova contribuição causal. Ataque resolvido exige log reconhecido; sem ataque pode incluir efeitos não registrados.'}
