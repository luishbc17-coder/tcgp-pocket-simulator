"""Release check with the real engine, two modes and the Streamlit widget."""
import json
from pathlib import Path
from time import perf_counter
from streamlit.testing.v1 import AppTest
from paired_comparison import compare
from gameplay_catalog import compile_deck
from tools.prospective68 import schedule


def compile_list(deck,catalog):
    cards,errors=compile_deck(deck["cards"],catalog)
    assert not errors
    return cards


def app():
    import streamlit as st
    import json
    from pathlib import Path
    from paired_comparison import render
    from tools.check_comparison import compile_list
    a,b=json.loads(Path("/tmp/pair.json").read_text())
    render(st,a,b,json.loads(Path("/tmp/cards.json").read_text()),771,compile_list)


def run():
    cards=json.loads(Path("/tmp/cards.json").read_text())
    a,b=schedule(cards)[0]
    Path("/tmp/pair.json").write_text(json.dumps([a,b]))
    for mode in ("strategic","planning"):
        def measure(n,prev=None):
            start=perf_counter()
            r=compare(a,b,cards,771,mode,n,compile_list,prev)
            return r,perf_counter()-start
        first,_=measure(64)
        more,t1=measure(128,first)
        full,t2=measure(128)
        again,t3=measure(128,more)
        assert first["reused"]==0 and more["reused"]==64 and again["reused"]==128
        assert more["pairs"]==full["pairs"]==again["pairs"]
        assert more["gained"]==full["gained"] and more["lost"]==full["lost"]
        assert compare(a,b,cards,772,mode,32,compile_list,full)["reused"]==0
        print("SPEED145",mode,t1,t2,t3,flush=True)
    ui=AppTest.from_function(app,default_timeout=120).run()
    assert not ui.exception
    ui.button(key="ab11_go").click().run()
    assert not ui.exception and not ui.error and len(ui.metric)==3
    ui.select_slider(key="ab11_n").set_value(128).run()
    assert not ui.metric
    ui.button(key="ab11_go").click().run()
    assert not ui.exception and ui.session_state["ab11_report"]["reused"]==64
    ui.radio(key="ab11_mode").set_value("planning").run()
    assert not ui.metric
    ui.button(key="ab11_go").click().run()
    assert not ui.exception and ui.session_state["ab11_report"]["reused"]==0


if __name__=="__main__":
    run()
