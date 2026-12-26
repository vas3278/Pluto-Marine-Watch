"""Stage the exact reviewed runtime paths; does not compile or access a device."""
import argparse,hashlib,json,shutil
from pathlib import Path
HERE=Path(__file__).resolve().parent
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);p.add_argument('--manifest',type=Path,default=HERE/'overlay_manifest.json');a=p.parse_args()
 manifest=json.loads(a.manifest.read_text())
 for n,h in manifest.items():
  if n.startswith('opt/pmw/pmw/'):
   source=HERE.parents[1]/n.removeprefix('opt/pmw/')
  elif n=='opt/pmw/tools/pluto_runtime.py':
   source=HERE.parents[1]/'tools/pluto_runtime.py'
  elif n=='usr/libexec/pmw-bench-launch':
   source=HERE.parents[1]/'firmware/runtime-overlay/usr/libexec/pmw-bench-launch'
  else:raise ValueError('unapproved source overlay path '+n)
  assert hashlib.sha256(source.read_bytes()).hexdigest()==h,n
  target=a.out/n;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
  if n=='usr/libexec/pmw-bench-launch':target.chmod(0o755)
 print(len(manifest),'exact verified paths')
if __name__=='__main__':main()
