"""Stage the exact reviewed runtime paths; does not compile or access a device."""
import argparse,hashlib,json,shutil
from pathlib import Path
HERE=Path(__file__).resolve().parent
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args()
 manifest=json.loads((HERE/'overlay_manifest.json').read_text())
 for n,h in manifest.items():
  assert n.startswith('opt/pmw/pmw/')
  source=HERE.parents[1]/n.removeprefix('opt/pmw/')
  assert hashlib.sha256(source.read_bytes()).hexdigest()==h,n
  target=a.out/n;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
 print(len(manifest),'exact verified paths')
if __name__=='__main__':main()
