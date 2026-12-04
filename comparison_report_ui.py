"""Shared compact result views for battle batches and long series."""
import streamlit as st


def _split_row(data, key, label):
    counts=data.get(key) or {}
    wins,losses,draws=(counts.get(k,0) for k in ('left','right','draw'))
    size=wins+losses+draws
    return {'Cenário':label, 'Partidas':size,'Vitórias':wins,'Derrotas':losses,
            'Empates':draws,'Vitórias (%)':round(100*wins/size,2) if size else None}


def render_comparison_metrics(report, *, heading='Como as partidas aconteceram', expanded=False):
    explicit=report.get('comparison_metrics') or {}
    splits=report.get('first_player_splits') or {}
    if not explicit and not splits:
        return
    with st.expander(heading,expanded=expanded):
        c1,c2,c3=st.columns(3)
        n=report.get('completed',explicit.get('completed_games',0))
        c1.metric('Partidas válidas', n)
        c2.metric('Duração mediana (meios-turnos)',
                  (explicit.get('duration') or {}).get('median_half_turns') if explicit else '—')
        c3.metric('Ações verificadas', report.get('checked_actions', '—'))
        if splits:
            st.dataframe([_split_row(splits,'left_first','Meu deck começou'),
                          _split_row(splits,'right_first','Meu deck jogou em segundo')],
                         width='stretch',hide_index=True)
        first=explicit.get('first_attack') or {}
        presence=explicit.get('attack_presence') or {}
        if first and n:
            st.caption(f'Primeiro ataque: meu deck em {first.get("left",0)} partidas, '
                       f'rival em {first.get("right",0)}, sem ataque em {first.get("none",0)}. '
                       f'Meu deck terminou sem atacar em {(presence.get("left") or {}).get("games_without_attack",0)}.')
        buckets=(explicit.get('duration') or {}).get('buckets') or {}
        if buckets:
            st.dataframe([{'Duração (meios-turnos)':key,'Partidas':value}
                          for key,value in buckets.items()],width='stretch',hide_index=True)
        cards=[]
        for key,category in [('attack_counts','Ataque'),('trainer_counts','Treinador')]:
            stats=explicit.get(key) or {}
            for side,label in [('left','Meu deck'),('right','Rivais')]:
                cards.extend({'Lado':label,'Tipo':category,'Carta ou ação':name,'Usos':qty}
                             for name,qty in sorted((stats.get(side) or {}).items(),
                                                    key=lambda row:(-row[1],row[0]))[:6])
        if cards:
            st.markdown('**Ataques e Treinadores mais observados**')
            st.dataframe(cards,width='stretch',hide_index=True)
        st.caption('Só conta partidas concluídas. Meio-turno é a vez de um jogador; '
                   'as frequências refletem as decisões da IA, não desempenho no ranqueado.')


def series_rows(report):
    output=[]
    for row in report['results']:
        o=row.get('outcomes') or {}
        c=row.get('comparison_metrics') or {}
        first=row.get('first_player_splits') or {}
        started=_split_row(first,'left_first','')
        second=_split_row(first,'right_first','')
        output.append({
            'Adversário':row['name'],'Estado':{
                'completed':'✅ Concluído','partial':'⚠️ Parcial','blocked':'🛠️ Bloqueado',
                'mirror':'🔁 Espelhado','error':'❌ Erro'}.get(row['status'],row['status']),
            'Concluídas':row['completed'],
            'Previstas':row.get('planned',report.get('games_per_opponent') if o else 0),
            'Vitórias':o.get('left'),'Derrotas':o.get('right'),'Empates':o.get('draw'),
            'Vitórias (%)':row.get('win_rate'),
            'Começando (%)':started['Vitórias (%)'],'Jogando em segundo (%)':second['Vitórias (%)'],
            'Duração mediana':(c.get('duration') or {}).get('median_half_turns'),
            'Sem atacar (meu deck)':((c.get('attack_presence') or {}).get('left') or {}).get('games_without_attack'),
            'Falhas':row.get('failed',0),
        })
    return output
