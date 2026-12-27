"""Copy bundled dependency notices without embedding the build environment."""
from importlib.metadata import distribution,PackageNotFoundError
from pathlib import Path
import sys,shutil
out=Path(sys.argv[1])
out.mkdir(parents=True,exist_ok=True)
for dep in ('yt-dlp','pywebview','pyinstaller','av','opencv-python','numpy','bottle','proxy_tools',
            'typing_extensions','pyobjc-core','pyobjc-framework-Cocoa','pyobjc-framework-WebKit',
            'pyobjc-framework-Quartz','pyobjc-framework-security','pyobjc-framework-UniformTypeIdentifiers',
            'pythonnet','clr_loader','cffi','pycparser'):
    try:
        pkg=distribution(dep)
    except PackageNotFoundError:
        continue
    dest=out/(dep+'-'+pkg.version)
    dest.mkdir(exist_ok=True)
    for f in pkg.files or []:
        if f.name.lower().startswith(('license','copying','notice','copyright')) and not f.suffix=='.py':
            src=Path(pkg.locate_file(f))
            if src.is_file():
                shutil.copyfile(src,dest/f.name)
    if not list(dest.iterdir()):
        (dest/'project.txt').write_text(str(pkg.metadata.get('License',''))+'\n'+
            str(pkg.metadata.get('Home-page','')),encoding='utf8')
for path in [Path(sys.base_prefix)/'LICENSE.txt',Path(sys.base_prefix)/'lib'/('python%d.%d'%sys.version_info[:2])/'LICENSE.txt']:
    if path.exists():
        shutil.copyfile(path,out/'Python-LICENSE.txt')
        break
