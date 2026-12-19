"""Real Streamlit widget/rerun integration; external catalog replaced by fixture."""
import unittest
from pathlib import Path
from unittest.mock import patch
from streamlit.testing.v1 import AppTest


class StreamlitCycle2(unittest.TestCase):
    def test_main_navigation_and_training(self):
        fixture=[dict(id='fixture',name='Fixture',type='Pokémon',image='',set='Test')]
        with patch('catalog_online.fetch_catalog',return_value=fixture):
            app=AppTest.from_file(str(Path(__file__).resolve().parents[1]/'web_app.py'),default_timeout=30).run()
            self.assertFalse(app.exception, [x.message for x in app.exception])
            app.radio(key='main_view_v0933').set_value('Treinamento').run()
            self.assertFalse(app.exception,[x.message for x in app.exception])
            self.assertTrue(any('Laboratório de decisões' in h.value for h in app.header))

    def test_sequence_rerun_invalidates_cache(self):
        app=AppTest.from_string("""
import streamlit as st
from sequence_ui import render_sequence
from deck_memory import empty
from deck_pilot import planner_from_adaptive
from self_play import entry
from training_agent import Profile
from action_adaptive import fit_adaptive
from validation_cache import position_key
from position_value import FEATURES
base=entry('Adaptativa · memória importada',Profile().export(),fit_adaptive([]))
planner=planner_from_adaptive(base)
if 'action_memory' not in st.session_state:
    obs=[{'x':1}]
    st.session_state.action_memory={'situations':obs}
    st.session_state.position_report=(position_key(obs),dict(schema=1,features=list(FEATURES),target='left_win',weights=[.01]*len(FEATURES),brier=.1,baseline=.2))
if st.button('Mudar memória',key='mutate'):
    st.session_state.action_memory['situations'][0]['x']=2
cards={str(x):2 for x in range(10)}
render_sequence(archive=empty(),draft=cards,energy=['water'],focus=[],core=[],get_gameplay=lambda:[],policies={'Estratégica original':None,base['name']:base,planner['name']:planner},by_id={},priority=None,screen_rivals=[],get_preset=lambda k:None,objective='competitive',workers=1,stage_seconds=0)
""",default_timeout=30).run()
        self.assertFalse(app.exception,[x.message for x in app.exception])
        self.assertTrue(any('Erro de Brier' in c.value for c in app.caption))
        app.button(key='mutate').click().run()
        self.assertFalse(app.exception,[x.message for x in app.exception])
        self.assertFalse(any('Erro de Brier' in c.value for c in app.caption))

    def test_sequence_benchmark_real_engine_and_context_change(self):
        from test_evolution_v0919 import EvolutionTests
        get,core,base,opt,rivals=EvolutionTests().setup_data()
        with patch('sequence_benchmark._compiler',return_value=get):
            app=AppTest.from_string("""
import streamlit as st
from sequence_ui import render_sequence
from deck_memory import empty
from deck_pilot import planner_from_adaptive
from self_play import entry
from training_agent import Profile
from action_adaptive import fit_adaptive
from test_evolution_v0919 import EvolutionTests
get,core,cards,opt,rivals=EvolutionTests().setup_data()
base=entry('Adaptativa · memória importada',Profile().export(),fit_adaptive([]))
planner=planner_from_adaptive(base)
if 'builder_memory' not in st.session_state:st.session_state.builder_memory=empty()
if 'catalog_revision' not in st.session_state:st.session_state.catalog_revision=0
if st.button('Mudar catálogo',key='change_catalog'):st.session_state.catalog_revision+=1
gameplay=core+[{'id':'revision','name':str(st.session_state.catalog_revision)}]
render_sequence(archive=empty(),draft=cards,energy=['water'],focus=['focus'],core=core,get_gameplay=lambda:gameplay,policies={'Estratégica original':None,base['name']:base,planner['name']:planner},by_id={},priority='rival',screen_rivals=[],get_preset=lambda k:rivals[0],objective='competitive',workers=1,stage_seconds=0)
""",default_timeout=30).run()
            self.assertFalse(app.exception,[x.message for x in app.exception])
            app.select_slider(key='sequence_games').set_value(32)
            app.button(key='sequence_run').click().run()
            self.assertFalse(app.exception,[x.message for x in app.exception])
            self.assertFalse(app.error,[x.value for x in app.error])
            result=app.session_state['sequence_result'][1]
            self.assertEqual(result['new_games'],96)
            self.assertEqual(sum(p['new_games'] for p in result['performance']),96)
            self.assertTrue(any('Desempenho desta execução' in c.value for c in app.caption))
            self.assertTrue(all(p['games_per_second']>0 for p in result['performance']))
            self.assertTrue(all(not r['validation_gate']['accepted'] for r in result['rows'][1:]))
            self.assertTrue(all(r['validation_gate']['sufficient_samples']==False for r in result['rows'][1:]))
            self.assertTrue(any('evidência insuficiente' in c.value for c in app.caption))
            app.button(key='change_catalog').click().run()
            self.assertFalse(app.exception,[x.message for x in app.exception])
            self.assertFalse(any('evidência insuficiente' in c.value for c in app.caption))


if __name__=='__main__':unittest.main()
