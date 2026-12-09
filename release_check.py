"""Non-invasive release smoke check. Explicit JSON destination, no phone or user case."""
import argparse, json, sys
from pathlib import Path
import engine, local_selftest


def run(gui=False):
    # Explicitly avoid any installed executable or user case in this release check.
    import tempfile
    with tempfile.TemporaryDirectory(prefix='afs_release_') as temp:
        root=Path(temp)
        details={'SQLite':local_selftest.sqlite_test(root),'RAW dividido':local_selftest.pipeline_test(root)}
    if getattr(sys,'frozen',False):
        import pyewf, PIL.ImageTk
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        k=Ed25519PrivateKey.generate();k.public_key().verify(k.sign(b'AFS'),b'AFS')
        details['Runtime integrado']=['pyewf','Pillow','cryptography']
    if gui:
        from app import App
        from unittest.mock import patch
        # Do not use persisted tool paths or let scheduled ADB detection run.
        with patch('dependencies.effective_config',return_value={}):
            window=App()
            try:
                for _,mode in window.modes:
                    window.mode.set(mode);window.update_mode();window.update_idletasks()
                details['GUI']=len(window.modes)
            finally: window.destroy()
    return {'estado':'correcto','version':engine.VERSION,'congelado':bool(getattr(sys,'frozen',False)),'pruebas':details}


def main(args):
    p=argparse.ArgumentParser();p.add_argument('--release-check',type=Path,required=True);p.add_argument('--gui',action='store_true'); ns=p.parse_args(args)
    try: result=run(ns.gui); code=0
    except Exception as exc: result={'estado':'error','version':engine.VERSION,'error':str(exc)};code=1
    # Never overwrite existing report or user data.
    with ns.release_check.open('x',encoding='utf-8') as f: json.dump(result,f,ensure_ascii=False,indent=2)
    return code
