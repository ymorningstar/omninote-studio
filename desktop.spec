# PyInstaller spec for the Windows desktop launcher.
a = Analysis(['desktop.py'], pathex=['src'], datas=[('ui/dist', 'ui')], hiddenimports=['uvicorn', 'uvicorn.logging', 'uvicorn.loops.auto', 'uvicorn.protocols.http.auto', 'uvicorn.protocols.websockets.auto', 'uvicorn.lifespan.on', 'fastapi', 'multipart', 'duckdb', 'onnxruntime'], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, name='OmniNoteStudio', console=False, upx=False)
