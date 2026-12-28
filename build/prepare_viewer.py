"""Reproduce the standalone viewer from the locked fork, or use a local checkout."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import shutil
import tempfile

from distribute_animations import package

root = Path(__file__).resolve().parents[1]
lock_path = root / 'animations/rig-lock.json'
lock = json.loads(lock_path.read_text())
parser = argparse.ArgumentParser()
parser.add_argument('--rig', type=Path)
parser.add_argument('--pin', action='store_true', help='Record a clean tested local revision')
parser.add_argument('--smoke', action='store_true')
parser.add_argument('--out', type=Path, default=root/'artifacts')
args = parser.parse_args()
out = args.out.resolve()
rig = (args.rig or out/'rig').resolve()


def run(*cmd, cwd=rig):
    subprocess.run(cmd, cwd=cwd, check=True)


if not args.rig:
    out.mkdir(parents=True, exist_ok=True)
    if not rig.exists():
        run('git', 'clone', '--no-checkout', lock['fork_repo'], rig, cwd=root)
    if subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=rig, text=True).strip() != lock['fork_commit'] or not (rig/'package.json').exists():
        if (rig/'package.json').exists():
            sys.exit('Use a new --out directory for the new locked revision')
        run('git', 'checkout', '--detach', lock['fork_commit'])
    manager = json.loads((rig/'package.json').read_text())['packageManager']
    run('npx', '--yes', manager, 'install', '--frozen-lockfile')
    if not (rig/'dist').exists():
        run('node', 'tools/last-release.mjs', '--repo', lock['fork_repo'].split('github.com/')[-1],
            '--tag', lock['release_tag'], '--surface')
if not (rig/'tools/exercise-smoke.mjs').exists():
    sys.exit('Rig lacks the v2 viewer API. Use --rig with the current fork and pin after committing.')
run('node', 'tools/viewer-assets.mjs', '--publish')
run('node_modules/.bin/vite', 'build', cwd=rig/'viewer')
run(sys.executable, 'build/validate_animations.py', '--rig-dir', rig, cwd=root)
viewer = rig/'viewer/dist'
shutil.copyfile(rig/'LICENSE', viewer/'rig-license.txt')
if args.pin:
    if not args.rig or not args.smoke or subprocess.check_output(['git','status','--porcelain'],cwd=rig):
        sys.exit('--pin needs --smoke and a clean --rig checkout')
package(out,viewer)
if args.smoke:
    with tempfile.TemporaryDirectory() as temp:
        shutil.unpack_archive(out/'viewer.zip', temp)
        shutil.move(Path(temp)/'animations', Path(temp)/'3d/animations')
        run('node', 'tools/exercise-smoke.mjs', Path(temp)/'3d')
if args.pin:
    lock['fork_commit'] = subprocess.check_output(['git','rev-parse','HEAD'],cwd=rig,text=True).strip()
    lock_path.write_text(json.dumps(lock,ensure_ascii=False,indent=2)+'\n')
    package(out, viewer)
