"""Run from an isolated environment on the actual target platform."""
from pathlib import Path
import sys,platform,os,subprocess
root=Path(__file__).resolve().parents[1]
os.chdir(root)
os.environ["PYTHONPATH"]=os.pathsep.join(filter(None,[str(root),os.environ.get("PYTHONPATH")]))
out=Path(os.environ.get('STOIC_DIST',root.parent/'beta')).resolve()
work=out/'build'
os.environ['PYINSTALLER_CONFIG_DIR']=str(work/'cache')
mac=sys.platform=='darwin'
assert (mac and platform.machine()=='arm64') or (sys.platform=='win32' and platform.machine().lower() in ('amd64','x86_64'))
args=['--name','StoiclineTimelineReader','--onedir',
      '--windowed',
      '--noconfirm','--noupx',
      '--distpath',str(out/'dist'),'--workpath',str(work/'obj'),'--specpath',str(work),
      '--add-data',str(root/'ui/review.html')+':ui','--collect-submodules','stoiclinetimelinereader',
      '--collect-all','yt_dlp','--collect-submodules','av','--collect-data','stoiclinetimelinereader',
      '--exclude-module','tkinter','--exclude-module','pytest','--exclude-module','setuptools',
      '--exclude-module','IPython','--exclude-module','matplotlib']
for tpl in root.glob('stoiclinetimelinereader/*.npz'):
    args+=['--add-data',str(tpl)+':stoiclinetimelinereader']
if mac:
    args+=['--target-arch','arm64','--osx-bundle-identifier','local.stoiclinetimelinereader.review',
           '--hidden-import','webview.platforms.cocoa']
else:
    args+=['--hidden-import','webview.platforms.edgechromium','--hidden-import','webview.platforms.winforms']
subprocess.run([sys.executable,'-m','PyInstaller',*args,str(root/'desktop.py')],check=True)
if mac:
    import plistlib
    app=out/'dist/StoiclineTimelineReader.app'
    path=app/'Contents/Info.plist'
    info=plistlib.loads(path.read_bytes())
    info.update(CFBundleShortVersionString='1.6.0',CFBundleVersion='1601',
                CFBundleName='Stoic TLReader',CFBundleDisplayName='Stoic TLReader V1.6 Beta 1',
                NSHighResolutionCapable=True)
    path.write_bytes(plistlib.dumps(info))
    subprocess.run(['codesign','--force','--deep','--sign','-',str(app)],check=True)
    subprocess.run(['codesign','--verify','--deep','--strict',str(app)],check=True)
