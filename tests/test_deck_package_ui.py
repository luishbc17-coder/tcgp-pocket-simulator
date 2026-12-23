import unittest
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
import test_evolution_v0919 as fixture
from deck_evolution import optimize_deck


class PackageUI(unittest.TestCase):
    def test_run_and_archive_rerun(self):
        get,core,base,opt,rivals=fixture.EvolutionTests().setup_data()
        with patch('deck_evolution._compiler',return_value=get),patch('evolution_ui.optimize_deck',side_effect=lambda *a,**kw:optimize_deck(*a,**dict(kw,budget=320))):
            app=AppTest.from_string("""
import streamlit as st
from evolution_ui import render_evolution
from deck_memory import empty,merge
from test_evolution_v0919 import EvolutionTests
get,core,cards,opt,rivals=EvolutionTests().setup_data()
if 'builder_memory' not in st.session_state:st.session_state.builder_memory=empty()
def save(records):
    st.session_state.builder_memory=merge(st.session_state.builder_memory,records)
render_evolution(spec='fixture',options=[opt],draft=cards,energy=['water'],focus=['focus'],objective='competitive',allow_indirect=False,
    core=core,by_id={},get_gameplay=lambda:core,presets={'rival':rivals[0]},get_preset=lambda k:rivals[0],
    eligible=['rival'],priority='rival',screen_rivals=[],seed=42,draft_key='draft',archive=st.session_state.builder_memory,on_records=save)
""",default_timeout=120).run()
            self.assertFalse(app.exception,[x.message for x in app.exception])
            self.assertFalse(app.checkbox(key='evo_packages').value)
            app.checkbox(key='evo_packages').check().run()
            app.button(key='evo_run').click().run()
            self.assertFalse(app.exception,[x.message for x in app.exception])
            records=app.session_state['builder_memory']['records']
            self.assertGreater(len(records),0)
            self.assertTrue(app.session_state['evo_result'][1]['package_search'])
            app.run()
            self.assertEqual(len(app.session_state['builder_memory']['records']),len(records))
if __name__=='__main__':unittest.main()
