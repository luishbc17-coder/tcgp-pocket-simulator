"""Explicit experiment UI; no remote catalog load before user requests it."""
import json
import streamlit as st
from deck_memory import finalists,digest,merge
from deck_pilot import versus,describe
from deck_synergy import propose,experiment
from deck_checkpoint import export_checkpoint,restore_checkpoint
from deck_search import SearchPaused


def render_synergy(*,archive,draft,energy,focus,core,get_gameplay,policies,by_id,presets,priority,screen_rivals,get_preset,objective,workers,stage_seconds):
    with st.expander('Laboratório de sinergias · substituições A/B',expanded=False):
        st.caption('Teste a lista base, uma troca A, uma troca B e ambas juntas. As taxas antigas orientam hipóteses, não substituem novas partidas.')
        pool=finalists(archive,draft,energy,focus)
        if not pool:
            st.info('Importe a memória e selecione rascunho, foco e zona compatíveis.');return
        by={digest(r['cards']):r for r in pool}
        def label(k):
            r=by[k];mons=', '.join(f'{q}× {by_id.get(cid,{}).get("name",cid)}' for cid,q in r['cards'].items() if by_id.get(cid,{}).get('type')=='Pokémon')
            return f'{mons or "Lista"} · {r["wins"]}/{r["games"]} histórico · {k[:6]}'
        # Prefer selected lists with the strongest comparable large sample.
        keys=sorted(by,key=lambda k:(by[k]['games']>=96,by[k]['wins']/by[k]['games'],by[k]['games']),reverse=True)
        base_key=st.selectbox('Lista base para testar trocas',keys,format_func=label,key='synergy_base_'+digest(sorted(keys))[:10]);base=by[base_key]['cards']
        l=st.selectbox('IA do nosso deck',list(policies),index=list(policies).index('Estratégica original'),key='synergy_left')
        r=st.selectbox('IA fixa dos adversários',list(policies),index=list(policies).index('Estratégica original'),key='synergy_right')
        pilot=policies[l] if l==r else versus(policies[l],policies[r])
        spec=digest([base,draft,list(energy),list(focus),describe(pilot)['id'],archive['records']])
        if st.button('Propor substituições com a memória',key='synergy_propose'):
            try:
                rows=propose(base,draft,energy,focus,core,get_gameplay(),archive,pilot)
                st.session_state['synergy_proposals']=(spec,rows)
            except Exception as exc:st.error(f'Não foi possível preparar as trocas: {exc}')
        old=st.session_state.get('synergy_proposals')
        if not old or old[0]!=spec:
            st.caption('Clique acima para gerar sugestões compatíveis.');return
        rows=old[1]
        if not rows:st.warning('Nenhuma troca legal encontrada.');return
        st.dataframe([{'Troca':x['name'],'Prior histórico (p.p.)':round(x['score']*100,2),'Blocos':x['blocks'],'Funções':', '.join(x['roles'])} for x in rows],hide_index=True,width='stretch')
        st.caption('Prior = contraste histórico regularizado. Zero blocos significa hipótese ainda não testada, não ausência de efeito.')
        choices=st.multiselect('Escolha uma ou duas trocas',list(range(len(rows))),format_func=lambda i:rows[i]['name'],default=[0],max_selections=2,key='synergy_choices_'+digest([base_key,rows])[:10])
        games=st.select_slider('Partidas por lista e rival',options=[32,64,128,256,512],value=64,key='synergy_games')
        seed=int(st.number_input('Semente nova do experimento',min_value=0,max_value=2_000_000_000,value=290000041,step=1,key='synergy_seed'))
        picked=tuple(dict.fromkeys(([priority] if priority else [])+screen_rivals))[:3]
        st.caption(f'Orçamento: {(4 if len(choices)==2 else 2)*games*len(picked) if choices else 0} partidas. As quatro listas são avaliadas sem eliminação antecipada.')
        changes=[rows[i]['change'] for i in choices]
        run_key=digest([base,changes,draft,list(energy),list(focus),describe(pilot)['id'],games,seed,picked,objective])
        upload=st.file_uploader('Restaurar checkpoint de sinergias (opcional)',type=['json'],key='synergy_upload')
        restore=st.button('Importar checkpoint de sinergias',disabled=not choices or upload is None,key='synergy_restore')
        start=st.button('Executar / continuar experimento de sinergias',disabled=not choices,key='synergy_run')
        if start or restore:
            try:
                gameplay=get_gameplay();opponents=[get_preset(k) for k in picked];full_key=digest([run_key,core,gameplay,opponents]);cache=st.session_state.get('synergy_cache')
                if restore:cache=(full_key,restore_checkpoint(upload.getvalue(),'synergy',full_key))
                if not cache or cache[0]!=full_key:cache=(full_key,{})
                st.session_state['synergy_cache']=cache
                bar=st.progress(0,text='Preparando experimento…')
                def progress(phase,done,total,new,reused):bar.progress(done/max(1,total),text=f'{phase} · {new} novas · {reused} blocos recuperados')
                report=experiment(base,changes,draft,energy,focus,core,gameplay,opponents,seed=seed,pilot=pilot,games=games,workers=workers,state=cache[1],seconds=stage_seconds or None,progress=progress,objective=objective)
                st.session_state['builder_memory']=merge(st.session_state['builder_memory'],report['records'])
                # Keep the current result visible when memory changes after completion.
                st.session_state['synergy_result']=(run_key,report);st.session_state.pop('synergy_paused',None)
                new_spec=digest([base,draft,list(energy),list(focus),describe(pilot)['id'],st.session_state['builder_memory']['records']])
                st.session_state['synergy_proposals']=(new_spec,rows)
                bar.progress(1.,text='Experimento concluído e incorporado à memória')
            except SearchPaused:
                st.session_state['synergy_paused']=run_key;st.info('Etapa pausada. Continue sem alterar parâmetros.')
            except Exception as exc:st.error(f'Experimento não concluído: {exc}')
        if st.session_state.get('synergy_paused')==run_key:
            c=st.session_state['synergy_cache'];st.download_button('Baixar checkpoint de sinergias',export_checkpoint('synergy',c[0],c[1]),'checkpoint_sinergias_v09242.json','application/json',key='synergy_ckpt',on_click='ignore')
        result=st.session_state.get('synergy_result')
        if result and result[0]==run_key:
            report=result[1]
            st.dataframe([{'Lista':x['arm'],'Vitórias':f'{x["screen"]["wins"]}/{x["screen"]["games"]}','Δ p.p.':round(100*x['comparison']['delta'],2) if x['comparison'] else 0,'Intervalo p.p.':f'{100*x["comparison"]["lower"]:.1f} a {100*x["comparison"]["upper"]:.1f}' if x['comparison'] else '—','Foco % ataques':round(100*(x['focus']['attack_share'] or 0),1),'Objetivo':x['eligible'],'Aprovada':x['approved']} for x in report['rows']],hide_index=True,width='stretch')
            if report['interaction'] is not None:st.metric('Contraste de interação exploratório',f'{100*report["interaction"]:+.2f} p.p.')
            st.caption(report['note'])
            st.download_button('Baixar relatório de sinergias',json.dumps(report,ensure_ascii=False),'sinergias_v09242.json','application/json',key='synergy_report',on_click='ignore')
            for x in report['rows']:
                st.download_button(f'Baixar lista {x["arm"]}',json.dumps(dict(name=x['arm'],cards=x['cards'],energy_types=list(energy)),ensure_ascii=False),f'sinergia_{x["arm"]}.json','application/json',key='synergy_deck_'+x['arm'],on_click='ignore')
