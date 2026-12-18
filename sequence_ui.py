"""Independent fixed-deck comparison in Montador."""
import json
import streamlit as st
from deck_memory import finalists,digest,merge
from deck_pilot import describe
from deck_search import SearchPaused
from deck_checkpoint import export_checkpoint,restore_checkpoint
from sequence_benchmark import benchmark


def render_sequence(*,archive,draft,energy,focus,core,get_gameplay,policies,by_id,priority,screen_rivals,get_preset,objective,workers,stage_seconds):
    with st.expander('Planejamento · comparar pilotagens no mesmo deck',expanded=False):
        st.caption('Teste a Planejadora sem confundir mudanças no deck ou na IA adversária. Nenhuma política é promovida automaticamente.')
        if 'Planejadora · memória importada' not in policies:
            st.info('Importe e prepare a memória de pilotagem.');return
        pool=finalists(archive,draft,energy,focus)
        if sum(draft.values())==20:
            pool=[r for r in pool if r['cards']!=draft]+[dict(cards=dict(draft),selected=True,games=0,wins=0)]
        if not pool:
            st.info('Importe a memória do Montador e confira rascunho, foco e energia.');return
        by={digest(r['cards']):r for r in pool}
        keys=sorted(by,key=lambda k:(by[k]['selected'],by[k]['games']>=96,by[k]['wins']/max(1,by[k]['games']),by[k]['games']),reverse=True)
        def label(k):
            r=by[k];mons=', '.join(f'{q}× {by_id.get(cid,{}).get("name",cid)}' for cid,q in r['cards'].items() if by_id.get(cid,{}).get('type')=='Pokémon')
            if not r['games']:return f'Rascunho atual · {mons} · {k[:6]}'
            return f'{mons or "Lista"} · {r["wins"]}/{r["games"]} histórico · {k[:6]}'
        chosen=st.selectbox('Deck fixo para comparação de pilotagem',keys,format_func=label,key='sequence_base_'+digest(sorted(keys))[:10]);cards=by[chosen]['cards']
        defaults=['Estratégica original','Adaptativa · memória importada','Planejadora · memória importada']
        selected=st.multiselect('Pilotagens do nosso deck (primeira = referência)',list(policies),default=defaults,max_selections=4,key='sequence_policies')
        rival=st.selectbox('IA fixa dos rivais na comparação',list(policies),index=list(policies).index('Estratégica original'),key='sequence_rival')
        games=st.select_slider('Partidas por política e rival',options=[32,64,128,256,512],value=64,key='sequence_games')
        seed=int(st.number_input('Semente da comparação de pilotagem',min_value=0,max_value=2_000_000_000,value=310000041,step=1,key='sequence_seed'))
        picked=tuple(dict.fromkeys(([priority] if priority else [])+screen_rivals))[:3]
        st.caption(f'Orçamento: {len(selected)*games*len(picked)} partidas. Pausas entre séries completas; duração aproximada.')
        spec=digest([cards,draft,list(energy),list(focus),[describe(policies[k])['id'] for k in selected],describe(policies[rival])['id'],games,seed,picked,objective])
        upload=st.file_uploader('Restaurar checkpoint de pilotagem (opcional)',type=['json'],key='sequence_upload')
        restore=st.button('Importar checkpoint de pilotagem',disabled=len(selected)<2 or upload is None,key='sequence_restore')
        run=st.button('Executar / continuar comparação de pilotagem',disabled=len(selected)<2,key='sequence_run')
        if run or restore:
            try:
                gameplay=get_gameplay();opponents=[get_preset(k) for k in picked];full=digest([spec,core,gameplay,opponents]);cache=st.session_state.get('sequence_cache')
                if restore:cache=(full,restore_checkpoint(upload.getvalue(),'sequence',full))
                if not cache or cache[0]!=full:cache=(full,{})
                st.session_state['sequence_cache']=cache;bar=st.progress(0,text='Preparando comparação…')
                def progress(done,total,new,reused):bar.progress(done/max(1,total),text=f'{done}/{total} políticas · {new} partidas novas · {reused} séries recuperadas')
                report=benchmark(cards,draft,energy,focus,core,gameplay,opponents,policies=[policies[k] for k in selected],rival_policy=policies[rival],seed=seed,games=games,workers=workers,state=cache[1],seconds=stage_seconds or None,progress=progress,objective=objective)
                st.session_state['sequence_result']=(spec,report);st.session_state.pop('sequence_paused',None)
                st.session_state['builder_memory']=merge(st.session_state['builder_memory'],report['records'])
                bar.progress(1.,text='Comparação concluída e incorporada à memória')
            except SearchPaused:st.session_state['sequence_paused']=spec;st.info('Etapa pausada. Continue sem alterar parâmetros.')
            except Exception as exc:st.error(f'Comparação não concluída: {exc}')
        if st.session_state.get('sequence_paused')==spec:
            c=st.session_state['sequence_cache'];st.download_button('Baixar checkpoint da comparação',export_checkpoint('sequence',c[0],c[1]),'checkpoint_pilotagem_v09244.json','application/json',key='sequence_ckpt',on_click='ignore')
        result=st.session_state.get('sequence_result')
        if result and result[0]==spec:
            report=result[1]
            def count(row,key):return sum(r['pilot_counts']['left'].get(key,0) for r in row['screen']['rivals'])
            st.dataframe([{'IA':x['policy']['name'],'Vitórias':f'{x["screen"]["wins"]}/{x["screen"]["games"]}','Δ p.p.':round(x['comparison']['delta']*100,2) if x['comparison'] else 0,'IC p.p.':f'{x["comparison"]["lower"]*100:.1f} a {x["comparison"]["upper"]*100:.1f}' if x['comparison'] else '—','Foco % ataques':round((x['focus']['attack_share'] or 0)*100,1),'Objetivo':x['eligible'],'Sequências executadas':count(x,'sequence_committed'),'Candidatos avaliados':count(x,'sequence_candidates'),**{r['name']:f'{r["wins"]}/{r["played"]}' for r in x['screen']['rivals']}} for x in report['rows']],hide_index=True,width='stretch')
            changes=[{'IA':r['policy']['name'],'Vitórias ganhas':r['comparison']['improved_pairs'],'Vitórias perdidas':r['comparison']['worsened_pairs']} for r in report['rows'][1:] if r['comparison']['paired']]
            if changes:
                st.caption('Mudanças de resultado em relação à primeira IA, com as mesmas sementes.')
                st.dataframe(changes,hide_index=True)
            st.caption('Cada busca de recuo ou cura avalia várias opções e executa no máximo uma. Finalizações por habilidade são contadas separadamente.')
            for row in report['rows']:
                if row['policy'].get('planner'):
                    labels={'sequence_searches':'Buscas','sequence_committed':'Executadas','sequence_skip_stay':'Manter ativo','sequence_skip_guard':'Proteção','sequence_skip_margin':'Ganho insuficiente','sequence_skip_empty':'Sem opções','sequence_skip_no_reference':'Sem referência','sequence_skip_invalid':'Prévia inválida','ability_finishes':'Vitórias por habilidade planejada'}
                    st.dataframe([{'Decisão':label,'Total':count(row,key)} for key,label in labels.items()],hide_index=True)
            st.caption(report['note']);st.download_button('Baixar relatório de pilotagem',json.dumps(report,ensure_ascii=False),'comparacao_pilotagem_v09244.json','application/json',key='sequence_report',on_click='ignore')
