"""Private loopback archive-clear capability shared by the two PMW processes."""
import http.client
import json
import os
from pathlib import Path
import secrets
import stat

PATH=Path("/run/pmw-bench/archive-clear-token")

def _directory(path):
    fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    s=os.fstat(fd)
    if s.st_uid!=os.geteuid() or s.st_mode&0o077:
        os.close(fd);raise OSError("unsafe PMW control directory")
    return fd

def create_authority(path=PATH):
    path=Path(path);fd=_directory(path);temp=".clear-"+secrets.token_hex(16)
    token=secrets.token_hex(32)
    try:
        f=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
        with os.fdopen(f,"w") as stream:stream.write(token)
        os.replace(temp,path.name,src_dir_fd=fd,dst_dir_fd=fd)
        return token
    finally:
        try:os.unlink(temp,dir_fd=fd)
        except FileNotFoundError:pass
        os.close(fd)

def read_authority(path=PATH):
    path=Path(path);fd=_directory(path)
    try:
        f=os.open(path.name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
        with os.fdopen(f,"rb") as stream:
            s=os.fstat(stream.fileno())
            if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.geteuid() or s.st_mode&0o077 or s.st_nlink!=1 or s.st_size!=64:
                raise OSError("unsafe PMW archive-clear token")
            token=stream.read(65).decode("ascii")
        if len(token)!=64 or any(c not in "0123456789abcdef" for c in token):raise OSError("invalid PMW token")
        return token
    finally:os.close(fd)

def request_live_clear(boot_id):
    # Not a public network API. A private capability binds the request to the
    # specific current receiver, after explicit operator confirmation in admin.
    token=read_authority()
    c=http.client.HTTPConnection("127.0.0.1",8091,timeout=2.5)
    try:
        c.request("POST","/internal/archive-clear",body=b"",headers={
            "X-PMW-Internal":token,"X-PMW-Boot":boot_id})
        r=c.getresponse();data=r.read(2049)
        if len(data)>2048:raise OSError("archive clear response too large")
        result=json.loads(data)
        if not isinstance(result,dict):raise OSError("invalid clear result")
        return result
    finally:c.close()
