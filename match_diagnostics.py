"""v0.9.16: bounded observation of real audited action boundaries.
No RNG, no policy changes, no claim of causality. One observer per game.
"""
from collections import Counter, defaultdict
import re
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
        self.contributions = defaultdict(Counter)
        self.retreat_opportunities = set()
        self.retreat_unlocks = set()
        self.mobility = Counter()
        self.retreat_turns = {}
        self.resolved_attack_turns = set()
        self.pending_retreats = []
        self.roster_cards = {c.id:c for c in battle.players[side].starting_roster}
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
        # Observable preconditions for two specific mobility cards. Never call
        # a mutating action or assume the retreat is strategically desirable.
        if b.current==self.side and b._in_turn and not b.finished and not p.trainer_locked and not p.retreated and p.active and p.active.can_retreat and p.bench:
            old=Battle.retreat_cost(p.active,p.bench,p.retreat_discount,b.stadium)
            if old>0:
                for card in p.hand:
                    if card.effect not in ('leaf','x_speed'): continue
                    if card.kind=='supporter' and p.supporter_used or card.kind=='item' and p.item_locked: continue
                    new=Battle.retreat_cost(p.active,p.bench,p.retreat_discount+(2 if card.effect=='leaf' else 1),b.stadium)
                    if new<old and len(p.active.energy)>=new:
                        self.retreat_opportunities.add(card.id)
                        if len(p.active.energy)<old: self.retreat_unlocks.add(card.id)
        for mon in p.all_in_play():
            self.seen.add(mon.card.id)
            if mon.card.id in self.focus and self.focus_first is None:
                self.focus_first = p.turns_taken

    def before(self, b, action, args, kwargs):
        if b.current != self.side:
            return None
        p = b.players[self.side]
        if action == 'retreat' and p.active:
            old = p.active
            full = Battle.retreat_cost(old,p.bench,0,b.stadium)
            payable = old.can_attack and any(Battle.can_pay_energy(old,a,b.players[1-self.side].active,attack_supporter=p.active_damage_supporter) and b.has_attack_resources(p,a) and (a.effect!='hexing_flight' or old.entered_active_at==b.turn) for a in Battle.available_attacks(old,p.all_in_play()))
            return (old,len(old.energy),full,p.turns_taken,payable)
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
        if action in ('play_trainer','equip_tool','play_stadium','rare_candy','use_ability'):
            if action=='use_ability':
                mon=args[0] if args else kwargs.get('pokemon'); card=mon.card if mon is not None else None
            else:
                card = args[0] if args else kwargs.get({'equip_tool':'tool','rare_candy':'candy'}.get(action,'card'))
            if card is not None:
                return (card.id, b.turn, [(m,m.damage,len(m.energy),m.max_hp) for m in p.all_in_play()],len(b.log))
        return None

    def after(self, b, action, token):
        if action == 'retreat' and token is not None:
            old,energy,full,turn,payable=token
            paid=energy-len(old.energy)
            self.mobility['retreats']+=1
            self.mobility['energy_paid']+=paid
            self.mobility['temporary_discount_energy_saved']+=max(0,full-paid)
            self.retreat_turns[turn]=bool(payable)
            self.pending_retreats.append((old,turn))
        if action == 'begin_turn' and b.current==self.side and not b.finished:
            p=b.players[self.side]
            for old,turn in self.pending_retreats:
                if p.turns_taken>turn:
                    self.mobility['retreats_with_next_own_turn']+=1
                    self.mobility['former_active_survived_to_next_own_turn']+=any(old is m for m in p.all_in_play())
            self.pending_retreats=[(old,turn) for old,turn in self.pending_retreats if p.turns_taken<=turn]
        if action == 'attack' and token is not None:
            turn, cid, cursor = token
            events = b.log[cursor:]
            resolved = any((m := ATTACK.match(e) or DIVING.match(e)) and int(m.group(1)) == self.side for e in events)
            for e in events:
                m=ATTACK.match(e)
                if m and int(m.group(1))==self.side and cid is not None:
                    self.contributions[cid]["reported_attack_damage"]+=int(m.group(4))
            if resolved:
                self.resolved_attack_turns.add(turn)
                self.attack_count += 1
                self.attacks_by_card[cid] += 1
                if self.first_attack is None: self.first_attack = turn
                if cid in self.focus:
                    self.focus_attack = True; self.focus_count += 1
            elif any(e in (f'P{self.side} Confusion: tails',f'P{self.side} Mirror Shot restriction: tails') for e in events):
                self.flags.add('coin_block')
        elif action in ('play_trainer','equip_tool','play_stadium','rare_candy','use_ability') and token is not None:
            cid,turn,previous,cursor=token
            if action!='use_ability': self.used.add(cid); self.seen.add(cid)
            c=self.contributions[cid]; c['actions']+=1
            # Immediate state differences only on the same surviving instances;
            # exclude automatic checkup and changes caused by a turn transition.
            if b.turn==turn and b.current==self.side:
                own={id(m):m for m in b.players[self.side].all_in_play()}
                for m,damage,energy,hp in previous:
                    if id(m) not in own: continue
                    c['immediate_heal_hp']+=max(0,damage-m.damage)
                    c['immediate_energy_gain_on_targets']+=max(0,len(m.energy)-energy)
                    c['immediate_energy_loss_on_targets']+=max(0,energy-len(m.energy))
                    c['immediate_hp_capacity_gain']+=max(0,m.max_hp-hp)
                if any(m for m,_,_,_ in previous if id(m) not in own): c['actions_with_departures']+=1
            else: c['actions_crossing_turn']+=1
        self.observe(b)

    def finish(self,b):
        p = b.players[self.side]
        self.mobility['retreats_without_resolved_attack_same_turn']=sum(t not in self.resolved_attack_turns for t in self.retreat_turns)
        self.mobility['retreats_from_payable_attack_without_resolved_attack']=sum(payable and t not in self.resolved_attack_turns for t,payable in self.retreat_turns.items())
        self.mobility['retreats_without_next_own_turn']=len(self.pending_retreats)
        # Protection from logs explicitly naming an owned tool; no attribution
        # of unlogged reductions or damage that would have been overkill.
        tool_ids=defaultdict(set)
        for c in self.roster_cards.values():
            if c.kind=='tool': tool_ids[c.name].add(c.id)
        tool_names={name:next(iter(ids)) for name,ids in tool_ids.items() if len(ids)==1}
        for event in b.log:
            m=re.match(r'^P'+str(self.side)+r' (.+?): prevents (\d+) (?:attack |Ability )?damage(?: |$)',event)
            if m and m.group(1) in tool_names:
                self.contributions[tool_names[m.group(1)]]['logged_prevention_hp']+=int(m.group(2))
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
        self.mobility = {k:Counter() for k in self.groups}
        self.contributions = {}

    def record(self, observer, outcome):
        k = {'left':'win','right':'loss','draw':'draw'}[outcome]
        g = self.groups[k]; g['games'] += 1; g.update(observer.flags)
        g['attacks'] += observer.attack_count; g['focus_attacks'] += observer.focus_count
        self.turns[k].update(observer.turn_counts)
        self.mobility[k].update(observer.mobility)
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
            if observer.roster_cards[cid].effect in ('leaf','x_speed'):
                c['retreat_opportunity_games'] += cid in observer.retreat_opportunities
                c['retreat_unlock_games'] += cid in observer.retreat_unlocks
                c['retreat_opportunity_unused_games'] += cid in observer.retreat_opportunities and cid not in observer.used
        for cid,values in observer.contributions.items():
            if cid not in observer.cards: continue
            self.contributions.setdefault(cid,{'name':observer.cards[cid],'groups':{x:Counter() for x in self.groups}})['groups'][k].update(values)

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
        return {'schema':3,'focus_ids':list(self.focus),'groups':{k:dict(v) for k,v in self.groups.items()},
                'turn_counts':{k:dict(v) for k,v in self.turns.items()},'issues':issues,
                'mobility':{k:dict(v) for k,v in self.mobility.items()},
                'mobility_note':'Recuos manuais auditados. Economia = custo sem desconto temporário menos energia realmente paga; ferramentas e habilidades passivas permanecem no custo base. Sobrevivência observada do antigo Ativo até o próximo turno próprio, não nocaute causalmente evitado. Ataque pagável antes do recuo não implica que atacar era ótimo.',
                'first_attack_own_turn':{k:dict(v) for k,v in self.first_attacks.items()},
                'attacks_by_card_id':{k:dict(v) for k,v in self.pokemon_attacks.items()},
                'trainers':{cid:{'name':c['name'],'groups':{k:dict(v) for k,v in c['groups'].items()}} for cid,c in sorted(self.cards.items())},
                'contributions':{cid:{'name':c['name'],'groups':{k:dict(v) for k,v in c['groups'].items()}} for cid,c in sorted(self.contributions.items())},
                'contribution_note':'Dano de ataque registrado, não efetivo; cura/energia/HP são diferenças imediatas nos mesmos Pokémon em ações sem troca de turno; ganhos de energia incluem transferências, não apenas geração. Proteção só quando explicitamente registrada para ferramenta. Oportunidade de recuo: condições observadas de Leaf/X Speed e desconto útil, não decisão ótima. Ausência de registro não prova efeito zero.',
                'note':'Indicadores observacionais em partidas válidas; podem coexistir. Taxas por grupo de resultado (todos os jogos do grupo). Mão observada nas fronteiras de ações; não registra compras transitórias. Uso não prova contribuição causal. Ataque resolvido exige log reconhecido; sem ataque pode incluir efeitos não registrados.'}
