#!/usr/bin/env python3
"""Offline conversion of one *physically accepted*, exact PMW RAM ZIP to a stock-FRM-only flash kit.
No device access, no qualification inference, no legacy candidate promotion.
"""
import argparse,gzip,json,re,sys,zipfile
from pathlib import Path
from recover import fdt_images,sha
from pack_helpers import verify_dfu,raw_rows
from pack_auto_v2 import archive,j,payload
ROOT=Path(__file__).resolve().parents[2]
SOURCES=ROOT/'firmware/windows_ram_loader'
sys.path.insert(0,str(SOURCES))
from pluto_flash_tool import check_dfu,candidate,LIMIT


def inspect_ram(base):
    zsha=sha(base.read_bytes())
    with zipfile.ZipFile(base) as z:
        names=z.namelist()
        if z.testzip() is not None or len(names)!=len(set(names)) or 'FLASH_MANIFEST.json' in names:raise ValueError('not an intact RAM-only ZIP')
        matches=[n for n in names if re.fullmatch(r'pmw_area06_30_[a-z0-9_]+_ram\.dfu',n)]
        if len(matches)!=1:raise ValueError('expected exactly one Area06/30 RAM DFU')
        name=matches[0];dfu=z.read(name);man=json.loads(z.read('BUILD_MANIFEST.json'))
        files={n:z.read(n) for n in names if n.startswith('vendor/') or n in ('pluto_ram_loader.py','Start_PMW_Flash_Tool.cmd')}
    if not re.fullmatch(r'[0-9a-f]{40}',man.get('runtime_revision','')) or sha(dfu)!=man.get('dfu_sha256') or len(dfu)!=man.get('dfu_bytes'):raise ValueError('RAM manifest mismatch')
    fit=verify_dfu(dfu)
    if check_dfu(dfu)!=fit or len(fit)>LIMIT or len(fit)!=man.get('fit_bytes'):raise ValueError('FIT size/integrity mismatch')
    parts=fdt_images(fit)
    if payload(parts)!=man['payload']:raise ValueError('FIT payload manifest mismatch')
    rows=list(raw_rows(gzip.decompress(parts['ramdisk@1'])));by={r[0]:r for r in rows}
    if len(rows)!=len(by) or not all(sha(by[n][3])==v for n,v in man['runtime_files'].items()):raise ValueError('RAM runtime manifest mismatch')
    return dict(name=name,zip_sha256=zsha,dfu=dfu,fit=fit,manifest=man,files=files)


def qualification_for(info,q):
    man=info['manifest']
    if not isinstance(q,dict) or q.get('runtime_revision')!=man['runtime_revision'] or q.get('dfu_sha256')!=man['dfu_sha256'] or q.get('ram_zip_sha256')!=info['zip_sha256']:
        raise ValueError('qualification does not identify this exact RAM artifact')
    if q.get('operator_approved') is not True or q.get('physical_ram_checked') is not True:
        raise ValueError('explicit physical RAM test and operator approval required')
    # These are statements of observed checks, not synthetic tests. Known
    # issues may be explicitly accepted only after documenting the limitation.
    checks=q.get('checks')
    names=('boot','dma','voice_archive','ais','usb','plan_activation','arm_channel_toggle')
    if not isinstance(checks,dict) or set(checks)!=set(names) or any(checks[x] is not True for x in names):
        raise ValueError('missing physical acceptance checks')
    if type(q.get('duration_seconds')) is not int or q['duration_seconds']<600:
        raise ValueError('physical RAM test shorter than 10 minutes')
    if not isinstance(q.get('accepted_known_issues'),list) or not all(isinstance(x,str) and x.strip() for x in q['accepted_known_issues']):
        raise ValueError('known issues must be explicitly listed, or []')
    if not isinstance(q.get('evidence_note'),str) or not q['evidence_note'].strip():raise ValueError('physical evidence reference required')
    return q


def build(base,qualification,out):
    info=inspect_ram(base);q=qualification_for(info,json.loads(qualification.read_bytes()));man=info['manifest'];dfu=info['dfu'];fit=info['fit']
    name=info['name'] # exact RAM DFU is only an offline source for pluto.frm
    manifest=dict(schema=3,method='stock_frm_only',image=name,partition='firmware.dfu',source_commit=man['runtime_revision'],bytes=len(dfu),sha256=sha(dfu),fit_bytes=len(fit),fit_sha256=sha(fit),physical_qualification=True,qualification=q)
    tool=(SOURCES/'pluto_flash_tool.py').read_bytes();compile(tool,'pluto_flash_tool.py','exec')
    files=info['files']|{name:dfu,'pluto_flash_tool.py':tool,'FLASH_MANIFEST.json':j(manifest),'BUILD_MANIFEST.json':j(man),'README_RU.md':(ROOT/'installation/15_QUALIFIED_FLASH.md').read_bytes()}
    # The actual emitted flash payload must be bit-for-bit the RAM-tested one.
    result=archive(out,'pluto_'+name.removesuffix('_ram.dfu')+'_flash_frm',files)
    with zipfile.ZipFile(out/result['name']) as z:
        assert z.read(name)==dfu and sha(z.read(name))==q['dfu_sha256']
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--ram',type=Path,required=True);p.add_argument('--qualification',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();print(j(build(a.ram,a.qualification,a.out)).decode())
