"""Real Tk UI + simulated collector process; no network. Run under xvfb-run on Linux."""
import json
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
import shift_corpus_gui as gui


def spin(app, condition, seconds=8):
    until=time.monotonic()+seconds
    while not condition() and time.monotonic()<until:
        app.update()
        time.sleep(.04)
    app.update()
    assert condition(), 'Timed out waiting for simulated run'


with tempfile.TemporaryDirectory() as tmp:
    base=Path(tmp)
    fake=base/'fake_engine.py'
    fake.write_text('''import sys, pathlib, json, time
out=pathlib.Path(sys.argv[sys.argv.index("--out")+1])
cp=out/"checkpoints"
cp.mkdir(exist_ok=True)
if "--resume" not in sys.argv:
    (cp/"settings.json").write_text("{}")
    (cp/"day1.json").write_text("saved")
    print("day saved", flush=True)
    time.sleep(60)
else:
    assert (cp/"day1.json").read_text()=="saved"
    (cp/"completed.json").write_text("{}")
    (out/"query.json").write_text("{}")
    print("resumed successfully", flush=True)
''')
    original=gui.make_command
    with patch.object(gui,'ENGINE',fake),patch.object(gui,'make_command',side_effect=lambda v:original(v,engine=fake)):
        app=gui.App(); app.update()
        app.vars['out'].set(str(base/'outputs'))
        app._start()
        folder=app.last_run_dir
        spin(app,lambda:(folder/'checkpoints'/'day1.json').is_file())
        app._stop()
        spin(app,lambda:app.proc is None)
        manifest=json.loads((folder/'run_manifest.json').read_text())
        assert manifest['status']=='paused',manifest
        app.destroy()
        # Fresh application, changed GUI fields, restore the ORIGINAL saved settings.
        app=gui.App(); app.update(); app.vars['seed'].set('99')
        with patch.object(gui.filedialog,'askdirectory',return_value=str(folder)),patch.object(gui.messagebox,'showerror',side_effect=AssertionError('resume error')):
            app._resume()
            spin(app,lambda:app.proc is None)
        assert app.last_run_dir==folder
        assert app.vars['seed'].get()=='1'
        assert (folder/'checkpoints'/'day1.json').read_text()=='saved'
        assert json.loads((folder/'run_manifest.json').read_text())['status']=='completed'
        assert '--resume' in json.loads((folder/'run_manifest.json').read_text())['resume_history'][0]['command']
        assert 'day saved' in (folder/'collection.log').read_text()
        assert 'resumed successfully' in (folder/'collection.log').read_text()
        app.destroy()
print('GUI pause -> close -> fresh GUI resume -> same folder and original settings: passed')
