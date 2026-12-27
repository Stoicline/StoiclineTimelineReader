"""Produce a small build kit, independent of the developer's local data."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import sys

root = Path(__file__).resolve().parents[1]
files = ['online.py', 'desktop.py', 'review.py', 'revisions.py', 'feedback.py', 'pyproject.toml',
         'docs/beta1.md', 'ui/review.html', 'tests/__init__.py', 'tests/fixture.py', 'tests/player.cjs',
         'tests/rebound_samples.json']
for pattern in ('stoiclinetimelinereader/*.py', 'stoiclinetimelinereader/*.npz', 'configs/*.json', 'configs/*.csv',
                'tests/test_*.py', 'packaging/*.py', 'packaging/*.ps1', 'packaging/*.sh',
                'packaging/*.txt'):
    files.extend(p.relative_to(root).as_posix() for p in root.glob(pattern))
with ZipFile(sys.argv[1], 'x', ZIP_DEFLATED) as out:
    for name in sorted(files):
        out.write(root/name, 'StoiclineTimelineReader/'+name)
