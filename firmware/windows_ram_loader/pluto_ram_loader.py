"""Area06/30 ADALM-Pluto RAM-only loader. No flash or driver commands. Explicit SSH RAM transition only."""
from dataclasses import dataclass
import argparse
import base64
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import queue
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time

NAME = 'pmw_area06_30_full_ram.dfu'
SIZE = 23779247
SHA = '0cc0375b1c64d6f4ba698c9477be0329d7a12852efed92ec7042723c97430b66'
USB = {"0456:b674"}
PAIR = {(0, "dummy.dfu"), (1, "firmware.dfu")}
KEYS = {"devnum", "cfg", "intf", "path", "alt", "name", "serial"}

class Refused(RuntimeError):
    pass

@dataclass(frozen=True)
class Device:
    vidpid: str
    path: str
    serial: str
    devnum: int
    cfg: int
    intf: int

def ram_device(output):
    """None means no DFU rows. Malformed, mixed and extra rows never mean idle."""
    modes = []
    devices = []
    targets = []
    for line in output.splitlines():
        if not line.lstrip().startswith("Found "):
            continue
        match = re.fullmatch(r'\s*Found (DFU|Runtime): \[([0-9a-fA-F]{4}:[0-9a-fA-F]{4})\]\s*(.*)', line)
        if not match:
            raise Refused("Не удалось однозначно разобрать список USB DFU.")
        mode, vidpid, tail = match.groups()
        modes.append(mode)
        if mode != "DFU":
            if vidpid.lower() != "0456:b673":
                raise Refused("В перечне dfu-util есть постороннее USB устройство.")
            continue
        if vidpid.lower() not in USB:
            raise Refused("Обнаружен посторонний DFU-прибор. Оставьте только один Pluto.")
        fields = {}
        for field in tail.split(","):
            item = re.fullmatch(r'\s*([a-z]+)=(?:"([^"\r\n]*)"|([0-9A-Fa-f.]+))\s*', field)
            if not item or item[1] in fields:
                raise Refused("Неоднозначные поля в списке DFU.")
            fields[item[1]] = item[2] if item[2] is not None else item[3]
        if not KEYS <= fields.keys() or not all(fields[k].isdigit() for k in ("devnum","cfg","intf","alt")):
            raise Refused("Не хватает точных идентификаторов DFU.")
        if not re.fullmatch(r"[0-9]+-[0-9]+(?:\.[0-9]+)*", fields["path"]):
            raise Refused("Неизвестный физический USB-путь.")
        if not re.fullmatch(r"[A-Za-z0-9._:-]+", fields["serial"]):
            raise Refused("Неподдерживаемый формат USB-серийного номера.")
        if not 1<=int(fields["devnum"])<=127 or fields["cfg"]!="1" or fields["intf"]!="0":
            raise Refused("USB адрес или интерфейс Pluto не подтверждён.")
        devices.append(Device(vidpid.lower(), fields["path"], fields["serial"],
                              int(fields["devnum"]), int(fields["cfg"]), int(fields["intf"])))
        targets.append((int(fields["alt"]), fields["name"]))
    if not devices:
        if len(modes)>1:
            raise Refused("dfu-util обнаружил несколько USB интерфейсов в рабочем режиме.")
        return None
    if len(modes) != 2 or set(modes) != {"DFU"} or len(devices) != 2 or len(set(devices)) != 1 or set(targets) != PAIR:
        raise Refused("Режим не подтверждён как RAM. Ожидались только dummy.dfu/0 и firmware.dfu/1 одного Pluto. Ничего не отправлено на этом шаге.")
    return devices[0]

def snapshot_image(path):
    if path.name != NAME or path.stat().st_size != SIZE:
        raise Refused("Нужен оригинальный файл " + NAME + " из пакета Area06/30.")
    content = path.read_bytes()
    if len(content) != SIZE or hashlib.sha256(content).hexdigest() != SHA:
        raise Refused("SHA-256 не совпадает. Загрузка заблокирована.")
    return content

def find_dfu():
    candidates = [Path(__file__).resolve().parent/"vendor"/"win64"/"dfu-util.exe", shutil.which("dfu-util.exe"), shutil.which("dfu-util")]
    for env in ("ProgramFiles", "ProgramFiles(x86)"):
        if os.environ.get(env):
            base = Path(os.environ[env])
            candidates += [base/"Analog Devices"/d/"dfu-util.exe" for d in ("PlutoSDR-M2K","PlutoSDR","ADALM-Pluto")]
    return next((str(Path(p).resolve()) for p in candidates if p and Path(p).is_file()), None)

def hidden_run(args, timeout):
    return subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, errors="replace", timeout=timeout,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

ACM_QUERY = r"""
$ErrorActionPreference='Stop'
@(Get-PnpDevice -PresentOnly | Where-Object {
  $_.InstanceId -match '^USB\\VID_0456&PID_B673(?:&|\\)' -and $_.Status -eq 'OK'
} | ForEach-Object {
  $key='Registry::HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Enum\' + $_.InstanceId + '\Device Parameters'
  $port=(Get-ItemProperty -LiteralPath $key -Name PortName -ErrorAction SilentlyContinue).PortName
  if ($port -match '^COM[1-9][0-9]*$') { [PSCustomObject]@{ port=$port; id=$_.InstanceId } }
}) | ConvertTo-Json -Compress
"""
PNP_QUERY = r"""
$ErrorActionPreference='Stop'
@(Get-PnpDevice -PresentOnly | Where-Object {
  $_.InstanceId -match '^USB\\VID_0456&PID_B67[34](?:&|\\)'
} | ForEach-Object {
  $parent=(Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName 'DEVPKEY_Device_Parent' -ErrorAction SilentlyContinue).Data
  $container=(Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName 'DEVPKEY_Device_ContainerId' -ErrorAction SilentlyContinue).Data
  [PSCustomObject]@{ id=($_.InstanceId -split '\\')[1]; instance=$_.InstanceId; parent=[string]$parent; container=[string]$container; status=$_.Status; class=$_.Class }
}) | ConvertTo-Json -Compress
"""
NET_QUERY = r"""
$ErrorActionPreference='Stop'
$selected=@(Get-CimInstance Win32_NetworkAdapter | Where-Object {
  $_.PNPDeviceID -match '^USB\\VID_0456&PID_B673(?:&|\\)' -and $_.NetEnabled
})
$adapters=@(Get-NetAdapter)
@(foreach($candidate in $selected) {
  $n=@($adapters | Where-Object { $_.InterfaceIndex -eq $candidate.InterfaceIndex -and $_.Status -eq 'Up' })
  foreach($a in $n) {
    $ips=@(Get-NetIPAddress -InterfaceIndex $a.InterfaceIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue |
      Where-Object { $_.AddressState -eq 'Preferred' })
    $cfg=@(Get-CimInstance Win32_NetworkAdapterConfiguration -Filter ("InterfaceIndex=" + $a.InterfaceIndex) |
        Where-Object { $_.DHCPEnabled -and $_.IPEnabled })
    $dhcp = if ($cfg.Count -eq 1) { $cfg[0].DHCPServer } else { $null }
    foreach($ip in $ips) { [PSCustomObject]@{ src=$ip.IPAddress; plen=$ip.PrefixLength; idx=$a.InterfaceIndex; dhcp=$dhcp; pnp=$candidate.PNPDeviceID } }
  }
}) | ConvertTo-Json -Compress
"""
def pluto_iio_uris(output):
    return sorted({uri for line in output.splitlines()
                   if re.search(r'(?i)\bPluto(?:SDR)?\b|0456:b673',line)
                   for uri in re.findall(r'(?i)usb:[0-9]+(?:\.[0-9]+){1,2}',line)})

def normal_identity(rows,uris,interfaces,serials=()):
    """Count physical composite parents, never COM functions."""
    normal=[r for r in rows if "PID_B673" in r["id"].upper()]
    parents=[r for r in normal if r["id"].upper()=="VID_0456&PID_B673"]
    if len(parents)!=1 or parents[0].get("status")!="OK" or any("PID_B674" in r["id"].upper() for r in rows):
        raise Refused("Нужен ровно один рабочий физический Pluto по USB PnP.")
    root=parents[0]
    instance=root.get("instance","")
    parts=instance.split("\\")
    if len(parts)!=3 or parts[0].upper()!="USB" or parts[1].upper()!="VID_0456&PID_B673":
        raise Refused("Не подтверждён полный идентификатор USB Pluto.")
    serial=parts[2]
    if not re.fullmatch(r"[A-Za-z0-9._:-]{8,128}",serial):
        raise Refused("Не подтверждён серийный номер физического Pluto.")
    container=root.get("container","").lower()
    for r in normal:
        if r is root:continue
        parent=r.get("parent","")
        same_container=bool(container and container!="{00000000-0000-0000-0000-000000000000}" and r.get("container","").lower()==container)
        if parent.upper()!=instance.upper() and not same_container:
            raise Refused("USB-функция не связана с единственным родителем Pluto.")
    if len(uris)>1 or len(serials)>1:
        raise Refused("IIO сообщает несколько физических контекстов Pluto.")
    if serials and serials[0].lower()!=serial.lower():
        raise Refused("USB PnP и IIO сообщают разные серийные номера.")
    ids={r.get("instance","").upper() for r in normal}
    if interfaces and (len({i["idx"] for i in interfaces})!=1 or any(i.get("pnp","").upper() not in ids for i in interfaces)):
        raise Refused("Сетевой адаптер не связан с единственным USB Pluto.")
    return serial

def find_ssh_client():
    base=Path(os.environ.get("SystemRoot",r"C:\Windows"))
    here=Path(__file__).resolve().parent
    openssh=[base/"System32"/"OpenSSH"/"ssh.exe",base/"Sysnative"/"OpenSSH"/"ssh.exe",shutil.which("ssh.exe")]
    putty=[here/"plink.exe",shutil.which("plink.exe"),shutil.which("plink")]
    for env in ("ProgramFiles","ProgramFiles(x86)","ProgramW6432"):
        if os.environ.get(env):putty.append(Path(os.environ[env])/"PuTTY"/"plink.exe")
    for kind,paths in (("openssh",openssh),("plink",putty)):
        for path in paths:
            if path and Path(path).is_file():return kind,str(Path(path).resolve())
    raise Refused("Не найден ни Windows OpenSSH, ни PuTTY plink.exe. Ничего не менялось.")

def check_putty_defaults(dst):
    """Do not accept a saved proxy/forward or target-named PuTTY session."""
    import winreg
    base=r"Software\SimonTatham\PuTTY\Sessions"
    for name in ("Default%20Settings",dst):
        try:
            key=winreg.OpenKey(winreg.HKEY_CURRENT_USER,base+"\\"+name)
        except FileNotFoundError:continue
        with key:
            checks=[("ProxyMethod",0),("PortForwardings",""),("LogicalHostName",""),("ConnectionSharing",0)]
            if name==dst:checks.extend((("HostName",dst),("Protocol","ssh"),("PortNumber",22)))
            for setting,default in checks:
                try:value=winreg.QueryValueEx(key,setting)[0]
                except FileNotFoundError:value=default
                if value!=default:raise Refused("Нестандартные настройки PuTTY ("+setting+"); безопасный прямой SSH не подтверждён.")


def ssh_reboot_for_serial(serial):
    if not re.fullmatch(r"[A-Za-z0-9._:-]{8,128}",serial):raise Refused("Неверный USB serial.")
    # Compare shell serial before any reboot, case-insensitive. No remote writes.
    serial_check=" && serial=$(tr -d '\\000\\r\\n' </etc/serial | tr '[:upper:]' '[:lower:]') && [ \"$serial\" = '"+serial.lower()+"' ]"
    return SSH_REBOOT.replace("command -v device_reboot",":"+serial_check+" && command -v device_reboot",1)

def verified_usb_source(dst, interfaces, routes):
    ip=ipaddress.IPv4Address(dst)
    if ip.is_multicast or ip.is_unspecified or ip.is_loopback or ip.is_reserved:
        raise Refused("Нужен обычный IPv4-адрес Pluto.")
    if len({item["idx"] for item in interfaces}) != 1:
        raise Refused("Нужен один активный USB-сетевой адаптер Pluto (0456:B673).")
    candidates=[]
    for item in interfaces:
        address=ipaddress.IPv4Interface(f'{item["src"]}/{item["plen"]}')
        if ip in address.network and ip not in (address.ip,address.network.network_address,address.network.broadcast_address):
            candidates.append((item["idx"],str(address.ip)))
    if len(candidates)!=1 or routes!=[dict(idx=candidates[0][0],src=candidates[0][1], hop="0.0.0.0")]:
        raise Refused("Адрес не имеет прямого маршрута через USB Pluto. SSH по обычной сети не запускаю.")
    return candidates[0][1]

def discover_usb_target(interfaces, verify):
    """DHCP on exact USB adapter first; optional documented stock subnet only."""
    indices={d["idx"] for d in interfaces}
    if not indices:
        return None,"Не найден активный USB-сетевой адаптер Pluto с IPv4."
    if len(indices)!=1:
        return None,"Найдено несколько USB-сетевых адаптеров Pluto."
    locals_={str(ipaddress.IPv4Address(d["src"])) for d in interfaces}
    offers=set()
    for d in interfaces:
        if d.get("dhcp"):
            try:
                offers.add(str(ipaddress.IPv4Address(d["dhcp"])))
            except ValueError:
                continue
    if len(offers)>1:
        return None,"USB сообщает несколько разных DHCP-серверов; IP Pluto не выбран."
    if offers:
        target=next(iter(offers))
        if target in locals_:
            return None,"DHCP сообщил собственный адрес Windows; IP Pluto не выбран."
        try:
            verify(target)
        except (OSError,ValueError,RuntimeError) as e:
            return None,"Адрес DHCP USB не подтверждён: "+str(e)
        return target,"IP Pluto по DHCP на USB; проверен прямой маршрут."
    if not any(d["src"]=="192.168.2.10" and d["plen"]==24 for d in interfaces):
        return None,"DHCP не сообщил адрес; USB не в стандартной подсети Pluto."
    if "192.168.2.1" in locals_:
        return None,"Стандартный адрес занят Windows; IP Pluto не выбран."
    try:
        verify("192.168.2.1")
    except (OSError,ValueError,RuntimeError) as e:
        return None,"Стандартный IP не имеет проверенного маршрута USB: "+str(e)
    return "192.168.2.1","Кандидат: стандартный IP Pluto, прямой USB-маршрут подтверждён."

SSH_REBOOT = (
    "if [ \"$(id -u)\" = 0 ] && m=$(tr -d '\\000' </proc/device-tree/model) && "
    "case \"$m\" in *Pluto*|*pluto*) true;; *) false;; esac && "
    "command -v device_reboot >/dev/null 2>&1; then device_reboot ram; "
    "else echo 'Not a verified root Pluto shell; stopped' >&2; exit 42; fi"
)
def serial_cmd(port, verify, action="", allow_login=True):
    """Verify an existing root shell or try the stock login once over identified USB ACM."""
    if not re.fullmatch(r"COM[1-9][0-9]*",port):
        raise Refused("Неверный COM-порт.")
    # Commands are generated constants; embedded payload contains no user text.
    if not re.fullmatch(r"[A-Z0-9_-]+",verify):
        raise ValueError("invalid serial challenge")
    if action not in ("","device_reboot ram","boot_status"):
        raise ValueError("invalid operation")
    first = ("if [ \"$(id -u)\" = 0 ] && m=$(tr -d '\\000' </proc/device-tree/model) && "
             "case \"$m\" in *Pluto*|*pluto*) true;; *) false;; esac && "
             "command -v device_reboot >/dev/null 2>&1; then printf '%s%s\\n' PMW_ " + verify + "; fi")
    if action=="boot_status":
        first=("if m=$(tr -d '\\000' </proc/device-tree/model) && "
               "case \"$m\" in *Pluto*|*pluto*) true;; *) false;; esac; then "
               "if [ -e /sys/firmware/devicetree/base/pmw,pluto-rx-only-pl ] && "
               "[ \"$(cat /sys/class/misc/pmw-rx-ring-bench/route_capacity 2>/dev/null)\" = 30 ]; then "
               "printf '%s%s\\n' PMW_BOOT_ " + verify + "; fi; "
               "ip -4 addr show usb0 2>/dev/null | while read -r key value rest; do "
               "[ \"$key\" = inet ] && printf '%s%s\\n' PMW_IP_ \"${value%/*}\"; done; "
               "printf '%s%s\\n' PMW_ " + verify + "; fi")
    send = action if action=="device_reboot ram" else ""
    login_allowed = "$true" if allow_login else "$false"
    return rf"""
$ErrorActionPreference='Stop'
$s=New-Object System.IO.Ports.SerialPort('{port}',115200,'None',8,'One')
$s.DtrEnable=$true
$s.ReadTimeout=200
function Read-Until([string]$pattern,[int]$milliseconds) {{
  $until=[DateTime]::UtcNow.AddMilliseconds($milliseconds)
  $text=''
  while ([DateTime]::UtcNow -lt $until) {{
    $text += $s.ReadExisting()
    if ($text -match $pattern) {{ return $text }}
    Start-Sleep -Milliseconds 80
  }}
  return $text
}}
try {{
  $s.Open()
  Start-Sleep -Milliseconds 250
  $s.DiscardInBuffer()
  $s.Write("`r")
  $prompt=Read-Until '(?mi)(?:^[^\r\n]*# *\r?$|^(?:[A-Za-z0-9._-]+ )?login: *\r?$)' 1200
  if ({login_allowed} -and $prompt -notmatch '(?m)^[^\r\n]*# *\r?$' -and $prompt -match '(?mi)^(?:[A-Za-z0-9._-]+ )?login: *\r?$') {{
    $s.Write("root`r")
    $prompt=Read-Until '(?mi)^Password: *\r?$' 2000
    if ($prompt -notmatch '(?mi)^Password: *\r?$') {{ exit 5 }}
    $s.Write("analog`r")
    $prompt=Read-Until '(?mi)(?:^[^\r\n]*# *\r?$|^(?:[A-Za-z0-9._-]+ )?login: *\r?$)' 3000
  }}
  if ($prompt -notmatch '(?m)^[^\r\n]*# *\r?$') {{ exit 5 }}
  $s.Write('{first.replace("'", "''")}' + [char]13)
  $until=[DateTime]::UtcNow.AddSeconds(5)
  $text=''
  $ok=$false
  while ([DateTime]::UtcNow -lt $until) {{
    $text += $s.ReadExisting()
    if ($text -match '(?m)^PMW_{verify}\r?$') {{ $ok=$true;break }}
    Start-Sleep -Milliseconds 100
  }}
  if (-not $ok) {{ exit 5 }}
  if ($text -match '(?m)^PMW_BOOT_{verify}\r?$') {{ Write-Output 'PMW_BOOT_OK' }}
  if ($text -match '(?m)^PMW_IP_([0-9.]+)\r?$') {{ Write-Output ('PMW_IP_' + $Matches[1]) }}
  if ('{send}') {{
    $s.Write('{send}' + [char]13)
    Start-Sleep -Milliseconds 350
  }}
  Write-Output 'PMW_ACM_OK'
}} finally {{ if ($s.IsOpen) {{ $s.Close() }}; $s.Dispose() }}
"""

class USBBackend:
    def __init__(self, exe, log, run=hidden_run):
        self.exe,self.log,self.run=exe,log,run
        self.iio_serials=[]
    def _invoke(self, argv, timeout):
        try:
            result = self.run(argv, timeout)
        except subprocess.TimeoutExpired as e:
            raise Refused("Утилита зависла и её процесс остановлен. Никаких следующих USB-команд не отправлено.") from e
        return result
    def dfu(self, *args, timeout=10):
        self.log("dfu-util " + " ".join(args))
        result = self._invoke([self.exe, *args], timeout)
        output = result.stdout + "\n" + result.stderr
        self.log(output.strip())
        if re.search(r"(?i)file ID .*does not match device",output):
            raise Refused("DFU-идентификатор образа не совпал с ожидаемой парой 0456:B673/B674. Передача не началась; это не ошибка драйвера.")
        if result.returncode or re.search(r"(?im)cannot open|cannot claim|cannot read|LIBUSB_ERROR|no DFU capable", output):
            # A normal empty -l has status 0 and no error; never hide access errors.
            raise Refused("dfu-util завершился ошибкой. Проверьте драйвер ADI и закройте другие программы.")
        return output
    def verify_options(self):
        helptext = self.dfu("--help")
        if "--path" not in helptext or "--devnum" not in helptext:
            raise Refused("Эта версия dfu-util не умеет привязку к USB-пути и номеру устройства. Для строгого RAM-режима нужен совместимый dfu-util.")
    def list_ram(self):
        return ram_device(self.dfu("-l"))
    def powershell(self, code, timeout=10):
        path=Path(os.environ.get("SystemRoot",r"C:\Windows"))/"System32"/"WindowsPowerShell"/"v1.0"/"powershell.exe"
        encoded=base64.b64encode(code.encode("utf-16le")).decode("ascii")
        return self._invoke([str(path),"-NoProfile","-NonInteractive","-EncodedCommand",encoded],timeout)
    def ports(self):
        result = self.powershell(ACM_QUERY)
        if result.returncode:
            raise Refused("Не удалось опросить USB COM средствами Windows.")
        try:
            data=json.loads(result.stdout) if result.stdout.strip() else []
            if isinstance(data,dict):
                data=[data]
            return [(d["port"],d["id"]) for d in data
                    if re.fullmatch(r"COM[1-9][0-9]*", d["port"]) and
                    re.match(r"^USB\\VID_0456&PID_B673(?:&|\\)",d["id"],re.I)]
        except (ValueError,TypeError,KeyError) as e:
            raise Refused("Windows вернула непонятный список USB COM.") from e
    def _json_ps(self, code, timeout=16):
        r=self.powershell(code,timeout)
        if r.returncode:
            raise Refused("Не удалось прочитать данные обнаружения Windows.")
        obj=json.loads(r.stdout) if r.stdout.strip() else []
        return [obj] if isinstance(obj,dict) else obj
    def discover(self):
        facts={}
        probes=(
            ("USB PnP", lambda:self._json_ps(PNP_QUERY)),
            ("USB COM", lambda:[p[0] for p in self.ports()]),
            ("USB-сеть: локальный IPv4 Windows", lambda:self._json_ps(NET_QUERY)),
            ("USB IIO", self.iio),
        )
        for name,fn in probes:
            try:
                facts[name]=fn()
                self.log(name+": "+(json.dumps(facts[name],ensure_ascii=False) if facts[name] else "не найден"))
            except (OSError,ValueError,RuntimeError) as e:
                self.log(f"{name}: {e}")
        return facts
    def iio(self):
        exe=Path(r"C:\libiio\iio_info.exe")
        if not exe.is_file():
            raise Refused("C:\\libiio\\iio_info.exe не установлен; PnP доступен независимо.")
        # Match the user's known working CLI; only Pluto USB entries count.
        result=self._invoke([str(exe),"-s"],12)
        self.log(f"iio_info.exe -s exit={result.returncode}\nstdout:\n{result.stdout.strip() or '(empty)'}"
                 f"\nstderr:\n{result.stderr.strip() or '(empty)'}")
        output=result.stdout+"\n"+result.stderr
        self.iio_serials=sorted({m.group(1) for line in output.splitlines() if pluto_iio_uris(line)
                                 for m in re.finditer(r"(?i)serial=([A-Za-z0-9._:-]+)",line)})
        return pluto_iio_uris(output)
    def normal_identity(self, rows=None,uris=None,interfaces=None):
        rows=self._json_ps(PNP_QUERY) if rows is None else rows
        interfaces=self._json_ps(NET_QUERY) if interfaces is None else interfaces
        if uris is None:
            try:uris=self.iio()
            except (OSError,ValueError,RuntimeError):uris=[];self.iio_serials=[]
        return normal_identity(rows,uris,interfaces,self.iio_serials)
    def require_no_stock_pluto(self):
        if any("PID_B673" in row["id"].upper() for row in self._json_ps(PNP_QUERY)):
            raise Refused("Одновременно с RAM DFU Windows видит рабочий USB Pluto. Передача запрещена.")
    def ssh_source(self, dst, interfaces=None):
        dst=str(ipaddress.IPv4Address(dst))
        routes=self._json_ps(r"""
$ErrorActionPreference='Stop'
$selected=@(Find-NetRoute -RemoteIPAddress '""" + dst + r"""')
$routes=@($selected | Where-Object { $_.CimClass.CimClassName -eq 'MSFT_NetRoute' })
$addrs=@($selected | Where-Object { $_.CimClass.CimClassName -eq 'MSFT_NetIPAddress' })
@(if($routes.Count -eq 1 -and $addrs.Count -eq 1 -and $addrs[0].InterfaceIndex -eq $routes[0].InterfaceIndex) {
  [PSCustomObject]@{ idx=$routes[0].InterfaceIndex; src=$addrs[0].IPAddress; hop=$routes[0].NextHop }
}) | ConvertTo-Json -Compress
""")
        return verified_usb_source(dst,self._json_ps(NET_QUERY) if interfaces is None else interfaces,routes)
    def ssh_ram(self, dst):
        dst=str(ipaddress.IPv4Address(dst))
        if self.list_ram() is not None:
            raise Refused("RAM DFU уже виден. Нажмите «Загрузить в RAM».")
        interfaces=self._json_ps(NET_QUERY)
        serial=self.normal_identity(interfaces=interfaces)
        src=self.ssh_source(dst,interfaces)
        kind,ssh=find_ssh_client()
        command=ssh_reboot_for_serial(serial)
        if kind=="openssh":
            args=[ssh,"-F","NUL","-o","StrictHostKeyChecking=ask","-o","ConnectTimeout=8",
                  "-o","NumberOfPasswordPrompts=1","-o","ForwardAgent=no","-o","ClearAllForwardings=yes",
                  "-b",src,"root@"+dst,command]
        else:
            check_putty_defaults(dst)
            args=[ssh,"-ssh","-P","22","-l","root","-noagent","-a","-x","-T",dst,command]
        # Recheck USB route immediately before spawning either client.
        if self.ssh_source(dst)!=src:
            raise Refused("USB-маршрут изменился.")
        self.log(f"{kind} root@{dst}; исходный адрес USB Windows: {src}; подтверждён USB serial.")
        with subprocess.Popen(args,creationflags=getattr(subprocess,"CREATE_NEW_CONSOLE",0)) as proc:
            try:
                deadline=time.monotonic()+120
                ended=None
                while time.monotonic()<deadline:
                    if self.list_ram() is not None:
                        return
                    if proc.poll() is not None:
                        ended=ended or time.monotonic()
                        if time.monotonic()-ended>15:
                            raise Refused("SSH завершился, но RAM DFU не появился; передача не запускалась.")
                    time.sleep(0.9)
                raise Refused("RAM DFU не появился за 120 секунд; передача не запускалась.")
            finally:
                if proc.poll() is None:
                    proc.kill()
    def serial(self, chosen, reboot=False):
        if self.ports() != [chosen]:
            raise Refused("USB COM изменился. Повторите поиск Pluto.")
        result=self.powershell(serial_cmd(chosen[0],secrets.token_hex(8).upper(),"device_reboot ram" if reboot else ""),15)
        return result.returncode == 0 and "PMW_ACM_OK" in result.stdout.splitlines()

    def boot_status(self, chosen, login=True):
        import ipaddress
        if self.ports() != [chosen]:
            return False,None
        result=self.powershell(serial_cmd(chosen[0],secrets.token_hex(8).upper(),"boot_status",allow_login=login),15)
        if result.returncode:
            return False,None
        lines=result.stdout.splitlines()
        ip=next((v[len("PMW_IP_"):] for v in lines if v.startswith("PMW_IP_")),None)
        try:
            ip=str(ipaddress.IPv4Address(ip)) if ip else None
        except ValueError:
            ip=None
        return "PMW_BOOT_OK" in lines,ip

def load_ram(backend, content, status, manual, *, clock=time.monotonic, delay=time.sleep):
    def wait_for(probe, seconds):
        limit=clock()+seconds
        while clock()<limit:
            result=probe()
            if result:
                return result
            delay(0.7)
        return None
    backend.verify_options()
    candidate=backend.list_ram()
    if candidate is None:
        # Never guess an ACM device. Normal-mode transition is an explicit
        # operation through the verified physical USB/IPv4 SSH route.
        if hasattr(backend,"normal_identity"):
            backend.normal_identity()
        raise Refused("Рабочий Pluto: нажмите «Проверить Pluto без загрузки», затем «Перевести Pluto в RAM DFU (SSH)». После подтверждения RAM DFU нажмите «Загрузить в RAM». COM-порт не выбирается автоматически.")
    if backend.ports():
        raise Refused("Одновременно видны Pluto в DFU и Linux USB COM. Оставьте один прибор.")
    status("Проверены оба RAM-target. Готовлю передачу…")
    with tempfile.TemporaryDirectory(prefix="pmw-pluto-ram-") as directory:
        image=Path(directory)/NAME
        image.write_bytes(content)
        args=("-d","0456:b673,"+candidate.vidpid,"-p",candidate.path,"-n",str(candidate.devnum),
              "-c",str(candidate.cfg),"-i",str(candidate.intf),"-a","firmware.dfu")
        if candidate.serial.upper() not in ("UNKNOWN","NONE","-"):
            args+=("-S",","+candidate.serial)
        if hasattr(backend,"require_no_stock_pluto"):
            backend.require_no_stock_pluto()
        if backend.list_ram() != candidate:
            raise Refused("USB-прибор изменился перед передачей. Остановлено.")
        status("Передаю проверенный образ только в RAM. Не отключайте кабель.")
        transfer=backend.dfu(*args,"-D",str(image),timeout=130)
        if not re.search(r"(?i)download done|file downloaded successfully",transfer):
            raise Refused("dfu-util не подтвердил завершение передачи. Команда выхода не отправлена.")
        if backend.list_ram() != candidate or backend.ports():
            raise Refused("После передачи RAM-режим изменился. Команда выхода не отправлена.")
        if hasattr(backend,"require_no_stock_pluto"):
            backend.require_no_stock_pluto()
        backend.dfu(*args,"-e",timeout=30)
    status("Команда запуска принята. Жду USB ACM после старта Linux…")
    # Avoid a stale runtime COM notice. Neither success nor a retry is
    # inferred until the exact DFU device has actually disappeared.
    def returned_port():
        if backend.list_ram() is not None:
            return None
        return backend.ports()
    try:
        ports=wait_for(returned_port,55)
    except Refused:
        ports=None
    if ports and len(ports)==1:
        status("USB COM появился. Проверяю метку Area06/30 без запуска приёма…")
        try:
            delay(3)  # COM may enumerate before getty and USB IPv4 are ready.
            verified,ip=backend.boot_status(ports[0],login=False)
        except Refused:
            verified,ip=False,None
        extra=(" USB IP: "+ip+".") if ip else ""
        if verified:
            return "PMW Area06: Linux подтвердил RX-only и ёмкость 30; "+ports[0][0]+"."+extra+" Приём запускается автоматически при успешной проверке RF."
        return "Команда запуска завершилась; USB "+ports[0][0]+" появился."+extra+" Linux Area06/30 по консоли не подтверждён."
    if ports and len(ports)>1:
        return "Передача и команда запуска завершились; USB COM появился (несколько функций). Не выбираю порт. Проверьте админ-панель http://192.168.2.1:8092/."
    return "Передача и команда запуска завершились; появление USB ACM не подтверждено. Не повторяйте прошивку. Проверьте кабель или консоль."

def window(base, exe):
    import tkinter as tk
    from tkinter import filedialog,messagebox,scrolledtext,ttk
    root=tk.Tk()
    root.title("PMW · Pluto · загрузка только в RAM")
    root.geometry("815x570")
    root.minsize(630,430)
    ev=queue.Queue()
    busy=False
    verified_target=None
    image_path=base/NAME
    status=tk.StringVar(value="Подключите один Pluto и закройте программы SDR.")
    ttk.Label(root,text="Pluto Marine Watch  •  Area06 / 30",font=("Segoe UI",15,"bold")).pack(pady=(15,5))
    ttk.Label(root,text=NAME+"  •  только RAM, не flash").pack()
    chosen_path=tk.StringVar(value=str(image_path))
    ttk.Label(root,textvariable=chosen_path,wraplength=725).pack()
    ttk.Label(root,textvariable=status,wraplength=725,padding=10).pack(fill="x")
    box=scrolledtext.ScrolledText(root,height=12,wrap="word",state="disabled")
    box.pack(fill="both",expand=True,padx=12)
    logpath=base/"pluto_ram_loader.log"
    def log(text):
        ev.put(("log",text))
        try:
            with logpath.open("a",encoding="utf-8") as file:
                file.write(time.strftime("%Y-%m-%d %H:%M:%S")+" "+text+"\n")
        except OSError:
            pass
    def work():
        try:
            image=snapshot_image(image_path)
            b=USBBackend(exe,log)
            msg=load_ram(b,image,lambda s:ev.put(("status",s)),lambda p:ev.put(("manual",p)))
            ev.put(("finished",msg))
        except (OSError,ValueError,RuntimeError) as exc:
            log(str(exc))
            ev.put(("finished","Остановлено: "+str(exc)))
    def start():
        nonlocal busy
        if busy:
            return
        if not exe:
            messagebox.showerror("Нет dfu-util","Установленная утилита ADI dfu-util.exe не найдена. Выберите её кнопкой «Выбрать dfu-util». Ничего не установлено.")
            return
        if not image_path.is_file():
            choose_image()
            if not image_path.is_file():
                return
        busy=True
        btn.configure(state="disabled")
        check_btn.configure(state="disabled")
        ssh_btn.configure(state="disabled")
        status.set("Проверяю файл и подключение…")
        threading.Thread(target=work,daemon=True).start()
    def choose_image():
        nonlocal image_path
        if not busy:
            f=filedialog.askopenfilename(title="Выберите оригинальный Area06/30",filetypes=[("Pluto DFU","*.dfu")])
            if f:
                image_path=Path(f)
                chosen_path.set(str(image_path))
    def choose_exe():
        nonlocal exe
        if not busy:
            f=filedialog.askopenfilename(title="Выберите установленный dfu-util.exe",filetypes=[("dfu-util.exe","dfu-util.exe")])
            if f and Path(f).name.lower()=="dfu-util.exe":
                exe=str(Path(f).resolve())
                status.set("Выбрана утилита dfu-util.")
    tools=ttk.Frame(root)
    tools.pack(pady=(6,0))
    ttk.Button(tools,text="Выбрать файл .dfu",command=choose_image).pack(side="left",padx=4)
    ttk.Button(tools,text="Выбрать dfu-util",command=choose_exe).pack(side="left",padx=4)
    btn=ttk.Button(root,text="Загрузить в RAM",command=start)
    btn.pack(pady=(12,5))
    def check_only():
        nonlocal busy,verified_target
        if busy:
            return
        verified_target=None
        dst.set("не определён")
        busy=True
        btn.configure(state="disabled")
        check_btn.configure(state="disabled")
        ssh_btn.configure(state="disabled")
        status.set("Ищу Pluto по USB PnP, COM, IIO и сети…")
        def probe():
            try:
                b=USBBackend(exe or "",log)
                facts=b.discover()
                interfaces=facts.get("USB-сеть: локальный IPv4 Windows",[])
                rows=facts.get("USB PnP",[])
                if any("PID_B673" in row["id"].upper() for row in rows):
                    b.normal_identity(rows,facts.get("USB IIO",[]),interfaces)
                elif interfaces:
                    raise Refused("Нет подтверждённого USB родителя Pluto.")
                target,why=discover_usb_target(interfaces,lambda ip:b.ssh_source(ip,interfaces))
                log("IP Pluto (не локальный IP Windows): "+((target+" — ") if target else "")+why)
                ev.put(("target",target))
                ports=b.ports() if facts.get("USB COM") else []
                if len(ports)!=1:
                    if facts.get("USB IIO") or any("PID_B673" in row["id"].upper() for row in facts.get("USB PnP",[])):
                        suffix=(" IP Pluto: "+target+". "+why) if target else (" "+why)
                        ev.put(("finished","Один физический Pluto обнаружен по USB. COM-функций может быть несколько; используйте SSH по проверенному IP."+suffix))
                        return
                    if exe and b.list_ram() is not None:
                        ev.put(("finished","Безопасный RAM DFU распознан. Можно нажать «Загрузить в RAM»."))
                        return
                    raise Refused("Windows не видит подтверждённый USB Pluto. Проверьте разъём USB DATA, кабель с передачей данных и питание. SSH не запускался. Подробности в журнале.")
                verified,ip=b.boot_status(ports[0],login=False)
                msg=("PMW Area06/30 подтверждён." if verified else "Маркер Area06/30 не подтверждён. Если нужен вход, откройте USB ACM и войдите в Linux.")
                if ip:
                    msg+=" USB IP: "+ip+"."
                ev.put(("finished",ports[0][0]+": "+msg))
            except (OSError,ValueError,RuntimeError) as exc:
                ev.put(("finished","Проверка остановлена: "+str(exc)))
        threading.Thread(target=probe,daemon=True).start()
    check_btn=ttk.Button(root,text="Проверить Pluto без загрузки",command=check_only)
    check_btn.pack(pady=(0,5))
    net=ttk.Frame(root)
    net.pack(pady=(0,5))
    ttk.Label(net,text="IP Pluto по USB:").pack(side="left",padx=4)
    dst=tk.StringVar(value="не определён")
    ttk.Entry(net,textvariable=dst,width=17,state="readonly").pack(side="left",padx=4)
    def via_ssh():
        nonlocal busy,verified_target
        if busy or not exe or not verified_target:
            return
        ip=verified_target
        if not messagebox.askyesno("Перевод в RAM DFU",f"Подключиться к Pluto {ip} только по проверенному USB-адаптеру и перевести его в RAM DFU?\n\n"
            "Откроется окно OpenSSH или PuTTY Plink. При первом входе подтвердите только известный ключ Pluto; пароль вводится вручную в SSH. Прошивка не передаётся на этом шаге."):
            return
        verified_target=None
        dst.set("не определён")
        busy=True
        btn.configure(state="disabled")
        check_btn.configure(state="disabled")
        ssh_btn.configure(state="disabled")
        status.set(f"Проверяю USB-маршрут к {ip}; жду RAM DFU…")
        def transition():
            try:
                b=USBBackend(exe,log)
                b.ssh_ram(ip)
                ev.put(("finished","RAM DFU подтверждён. Теперь нажмите «Загрузить в RAM»."))
            except (OSError,ValueError,RuntimeError) as exc:
                log(str(exc))
                ev.put(("finished","Остановлено: "+str(exc)))
        threading.Thread(target=transition,daemon=True).start()
    ssh_btn=ttk.Button(net,text="Перевести Pluto в RAM DFU (SSH)",command=via_ssh,state="disabled")
    ssh_btn.pack(side="left",padx=4)
    ttk.Label(root,text="Лог: "+str(logpath),wraplength=725).pack(padx=10,pady=(0,12))
    def tick():
        nonlocal busy,verified_target
        try:
            while True:
                key,value=ev.get_nowait()
                if key=="log":
                    box.configure(state="normal");box.insert("end",value+"\n");box.see("end");box.configure(state="disabled")
                elif key=="target":
                    verified_target=value
                    dst.set(value or "не определён")
                elif key=="manual":
                    port=("Порт: "+value+". ") if value else ""
                    messagebox.showinfo("Нужна консоль Pluto",
                        port+"Откройте USB ACM-консоль Pluto (например PuTTY, Serial 115200), войдите в Linux и выполните ровно:\n\n"
                        "device_reboot ram\n\nОкно ждёт USB RAM DFU. Не нажимайте кнопку DFU и не используйте режим sf.")
                else:
                    status.set(value)
                    if key=="finished":
                        busy=False
                        btn.configure(state="normal")
                        check_btn.configure(state="normal")
                        ssh_btn.configure(state="normal" if verified_target else "disabled")
        except queue.Empty:
            pass
        root.after(100,tick)
    def close():
        if busy:
            messagebox.showinfo("Идёт операция","Дождитесь окончания операции или безопасного тайм-аута.")
        else:
            root.destroy()
    root.protocol("WM_DELETE_WINDOW",close)
    root.after(100,tick)
    root.mainloop()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inspect-dfu-list",type=Path,help="Offline parse only; never opens USB or a GUI")
    args=parser.parse_args()
    if args.inspect_dfu_list:
        try:
            d=ram_device(args.inspect_dfu_list.read_text(encoding="utf-8"))
            print("RAM DFU confirmed" if d else "No RAM DFU")
            return 0 if d else 2
        except (OSError,Refused) as exc:
            print("REFUSED:",exc)
            return 2
    if os.name!="nt":
        parser.error("GUI requires Windows; only --inspect-dfu-list is available offline")
    # A second GUI/worker cannot act on the same USB device simultaneously.
    import ctypes
    from ctypes import wintypes
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    create=kernel.CreateMutexW
    create.argtypes=(wintypes.LPVOID,wintypes.BOOL,wintypes.LPCWSTR)
    create.restype=wintypes.HANDLE
    close=kernel.CloseHandle
    close.argtypes=(wintypes.HANDLE,)
    gate=create(None,False,r"Local\PMW-Area06-RAM-loader")
    err=ctypes.get_last_error()
    if not gate or err==183:
        if gate:
            close(gate)
        kernel_beep=ctypes.WinDLL("user32").MessageBoxW
        kernel_beep(None,"Загрузчик уже запущен или не удалось получить исключительный доступ.","PMW",0x10)
        return 2
    try:
        window(Path(__file__).resolve().parent,find_dfu())
    finally:
        close(gate)
    return 0
if __name__=="__main__":
    raise SystemExit(main())
