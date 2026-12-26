import sys,zipfile,gzip,stat,os
from pathlib import Path
from pack_helpers import verify_dfu,raw_rows
from recover import fdt_images,safe
z=zipfile.ZipFile(sys.argv[1]);root=Path(sys.argv[2]).resolve();root.mkdir(exist_ok=True)
for n,_,a,d,_ in raw_rows(gzip.decompress(fdt_images(verify_dfu(z.read(sys.argv[3] if len(sys.argv)>3 else 'pmw_area06_30_full_ram.dfu')))['ramdisk@1'])):
 if not n.startswith(('lib/','usr/lib/','usr/bin/python','opt/pmw/')) or n.startswith('lib/firmware/'):continue
 assert safe(n)==n;p=root/n;p.parent.mkdir(parents=True,exist_ok=True)
 if stat.S_ISDIR(a[1]):p.mkdir(exist_ok=True)
 elif stat.S_ISREG(a[1]):assert a[4]==1,n;p.write_bytes(d);p.chmod(stat.S_IMODE(a[1])&0o777)
 elif stat.S_ISLNK(a[1]):
  dest=d.decode();assert not dest.startswith('/') and '..' not in Path(dest).parts;assert not p.exists() and not p.is_symlink();p.symlink_to(dest)
