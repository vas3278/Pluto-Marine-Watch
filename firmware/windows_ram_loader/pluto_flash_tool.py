"""Pluto SF DFU backup and guarded firmware-only write. Never writes boot/environment.
No device command is sent by importing this module. Actual USB is Windows-only.
"""
import hashlib,json,os,re,struct,sys,tempfile,threading,time,zlib
from pathlib import Path
from pluto_ram_loader import Device, Refused, USBBackend, find_dfu

PARTS={0:("boot.dfu",0x100000),1:("firmware.dfu",0x1e00000),
       2:("uboot-extra-env.dfu",0x1000),3:("uboot-env.dfu",0x20000),4:("spare.dfu",0xe0000)}
LIMIT=PARTS[1][1]
# 32 MiB Pluto: older protected SF DFU misinterprets bottom protection as
# top-quarter protection. 24 MiB - 2 MiB firmware offset = 22 MiB.
SF_SAFE_LIMIT=22*1024*1024
SUFFIX=struct.pack('<HHHH3sB',0xffff,0xb673,0x0456,0x0100,b'UFD',16)
MAGIC=b'ITB PlutoSDR (ADALM-PLUTO)'

def require(ok,msg):
    if not ok:raise Refused(msg)
def sha(b):return hashlib.sha256(b).hexdigest()

def flash_device(output):
    """Strictly the five stock SF alternate targets. No RAM/mixed/extra device."""
    devices=[];targets=[]
    for line in output.splitlines():
        if not line.lstrip().startswith('Found '):continue
        m=re.fullmatch(r'\s*Found DFU: \[0456:b674\]\s*(.*)',line,re.I)
        require(m,'Нужен ровно один Pluto в SF DFU, не RAM DFU или обычный USB.')
        fields={}
        for entry in m[1].split(','):
            item=re.fullmatch(r'\s*([a-z]+)=(?:"([^"\r\n]*)"|([0-9A-Fa-f.]+))\s*',entry)
            require(item and item[1] not in fields,'Неоднозначный USB DFU список.')
            fields[item[1]]=item[2] if item[2] is not None else item[3]
        require({'devnum','cfg','intf','path','alt','name','serial'}<=fields.keys(),'Неполный USB DFU список.')
        require(all(fields[k].isdigit() for k in ('devnum','cfg','intf','alt')),'Неверный USB адрес.')
        require(fields['cfg']=='1' and fields['intf']=='0' and 1<=int(fields['devnum'])<=127,'Неизвестный USB интерфейс.')
        require(re.fullmatch(r'[0-9]+-[0-9]+(?:\.[0-9]+)*',fields['path']) and re.fullmatch(r'[A-Za-z0-9._:-]+',fields['serial']),'Неизвестный USB путь/серийный номер.')
        devices.append(Device('0456:b674',fields['path'],fields['serial'],int(fields['devnum']),1,0))
        targets.append((int(fields['alt']),fields['name']))
    require(len(devices)==5 and len(set(devices))==1 and set(targets)=={(k,v[0]) for k,v in PARTS.items()},'SF DFU не подтверждён: ожидаются пять штатных разделов. Запись запрещена.')
    return devices[0]

def valid_fit(raw):
    """Read contained FIT total-size, validate every embedded image hash."""
    require(len(raw)>=40,'Нет полного FIT заголовка.')
    magic,total,off,strings,_,ver,_,_,names_len,struct_len=struct.unpack_from('>10I',raw)
    require(magic==0xd00dfeed and 40<=total<=min(LIMIT,len(raw)) and ver>=16 and 40<=off<=off+struct_len<=strings<=strings+names_len<=total,'FIT заголовок/размер не проходит проверку.')
    fit=raw[:total];names=fit[strings:strings+names_len];stop=off+struct_len;path=[];props={};ended=False
    def pad(n):return (n+3)&~3
    while off+4<=stop:
        t=struct.unpack_from('>I',fit,off)[0];off+=4
        if t==1:
            end=fit.find(b'\0',off,stop);require(end>=off,'Повреждён FIT node.');path.append(fit[off:end].decode('ascii'));off=pad(end+1)
        elif t==2:
            require(path,'Повреждена вложенность FIT.');path.pop()
        elif t==3:
            require(off+8<=stop,'Повреждён FIT property.');n,no=struct.unpack_from('>II',fit,off);off+=8
            end=names.find(b'\0',no);require(no<len(names) and end>=no and off+n<=stop,'FIT property вне границ.')
            key=tuple(path)+(names[no:end].decode('ascii'),);require(key not in props,'Повтор FIT property.');props[key]=fit[off:off+n];off=pad(off+n)
        elif t==4:continue
        elif t==9:ended=True;break
        else:raise Refused('Неизвестный FIT token.')
    require(ended and not path and MAGIC in props.get(('', 'magic'),b''),'Это не штатный Pluto FIT.')
    images={k[2]:v for k,v in props.items() if len(k)==4 and k[:2]==('','images') and k[3]=='data'}
    require(len(images)>=4 and any(k.startswith('fpga') for k in images) and any(k.startswith('linux') for k in images) and any(k.startswith('ramdisk') for k in images),'FIT не содержит полного Pluto firmware.')
    for name,value in images.items():
        hashes=[(k,d) for k,d in props.items() if len(k)==5 and k[:3]==('','images',name) and k[4]=='value']
        if not hashes and props.get(('', 'images',name,'type'))==b'flat_dt\0':
            # ADI FIT deliberately leaves DTB hashes absent for U-Boot edits.
            require(len(value)>=40 and struct.unpack_from('>2I',value)==(0xd00dfeed,len(value)),'Повреждён DTB: '+name)
            continue
        require(hashes,'FIT image без контрольной суммы: '+name)
        for k,digest in hashes:
            algo=props.get(k[:-1]+('algo',),b'').rstrip(b'\0').decode('ascii');require(algo in ('md5','sha1','sha256','crc32'),'Неизвестный алгоритм FIT.')
            actual=struct.pack('>I',zlib.crc32(value)) if algo=='crc32' else hashlib.new(algo,value).digest();require(actual==digest,'Неверная FIT сумма: '+name)
    return fit

def make_dfu(fit):
    require(valid_fit(fit)==fit,'Некорректный FIT.')
    b=fit+SUFFIX;return b+struct.pack('<I',zlib.crc32(b)^0xffffffff)
def check_dfu(data):
    require(len(data)>56 and data[-16:-4]==SUFFIX and struct.unpack('<I',data[-4:])[0]==zlib.crc32(data[:-4])^0xffffffff,'Неверный Pluto DFU suffix/CRC.')
    fit=data[:-16];require(valid_fit(fit)==fit,'Неверный размер FIT в DFU.');return fit

def env_values(data):
    if len(data)!=PARTS[3][1] or struct.unpack_from('<I',data)[0]!=zlib.crc32(data[4:]):return None
    try:
        pairs=[s.split('=',1) for s in data[4:].split(b'\0\0',1)[0].decode('ascii').split('\0') if '=' in s]
        env=dict(pairs)
        return env if len(env)==len(pairs) else None
    except (UnicodeError,ValueError):return None

def env_support(data):
    """Verify actually saved U-Boot env before relying on auto fit_size update."""
    env=env_values(data)
    if env is None:return False
    sf=env.get('dfu_sf','')
    return ('dfu_alt_num' in sf and 'fit_size' in sf and ('env save' in sf or 'saveenv' in sf))

def guard(b,expected=None):
    b.require_no_stock_pluto();d=flash_device(b.dfu('-l'))
    require(expected is None or d==expected,'USB прибор изменился; ничего больше не будет отправлено.')
    return d

def args_for(d,alt):
    a=['-d','0456:b673,0456:b674','-p',d.path,'-n',str(d.devnum),'-c','1','-i','0','-a',PARTS[alt][0]]
    if d.serial.upper() not in ('UNKNOWN','NONE','-'):a+=['-S',','+d.serial]
    return a

def upload(b,d,alt,path):
    guard(b,d);require(not path.exists(),'Файл резервной копии уже существует.')
    r=b.dfu(*args_for(d,alt),'-U',str(path),timeout=900)
    require(re.search(r'(?i)upload done|file uploaded successfully',r) and path.is_file() and path.stat().st_size==PARTS[alt][1],'Чтение раздела неполное; запись запрещена.')
    guard(b,d);return path.read_bytes()

def backup(b,directory):
    b.verify_options();d=guard(b);directory.mkdir(parents=True,exist_ok=False)
    checks={};blobs={}
    for alt,(name,size) in PARTS.items():
        raw=upload(b,d,alt,directory/(name+'.raw'));blobs[alt]=raw;checks[name+'.raw']={'bytes':size,'sha256':sha(raw)}
    require(blobs[0][-0x1000:]==blobs[2],'Factory-раздел не совпадает с соответствующей областью boot. Запись запрещена.')
    # DTBs are not hashed by stock FIT. Read the original twice before allowing writes.
    second=upload(b,d,1,directory/'firmware.second.raw');require(second==blobs[1],'Два чтения firmware различаются; запись запрещена.')
    (directory/'firmware.second.raw').unlink()
    fit=valid_fit(blobs[1]);dfu=make_dfu(fit);(directory/'original_firmware.dfu').write_bytes(dfu)
    (directory/'original_pluto.frm').write_bytes(fit+hashlib.md5(fit).hexdigest().encode()+b'\n')
    for name in ('original_firmware.dfu','original_pluto.frm'):
        data=(directory/name).read_bytes();checks[name]={'bytes':len(data),'sha256':sha(data)}
    doc={'schema':1,'parts':checks,'fit_bytes':len(fit),'fit_sha256':sha(fit),'fit_size_supported':env_support(blobs[3]),'double_read_verified':True,'device_serial':d.serial,'rollback_sf_size_safe':len(fit)<=SF_SAFE_LIMIT}
    (directory/'BACKUP_MANIFEST.json').write_text(json.dumps(doc,indent=2),encoding='utf-8');return doc

def read_backup(directory):
    m=json.loads((directory/'BACKUP_MANIFEST.json').read_text(encoding='utf-8'));require(m.get('schema')==1 and m.get('double_read_verified') is True,'Неверный манифест резервной копии.')
    paths={name+'.raw' for name,_ in PARTS.values()}|{'original_firmware.dfu','original_pluto.frm'}
    require(set(m['parts'])==paths,'Неполный манифест резервной копии.')
    for name,row in m['parts'].items():
        expected_size=next((size for part,size in PARTS.values() if name==part+'.raw'),None)
        require(type(row.get('bytes')) is int and (row['bytes']==expected_size if expected_size else 40<row['bytes']<=LIMIT+33),'Неожиданный размер backup: '+name)
        p=directory/name;require(p.is_file() and p.stat().st_size==row['bytes'] and sha(p.read_bytes())==row['sha256'],'Повреждена резервная копия: '+name)
    raw=(directory/'firmware.dfu.raw').read_bytes();require(len(raw)==LIMIT,'Резервная копия flash не полная.')
    fit=check_dfu((directory/'original_firmware.dfu').read_bytes());require(valid_fit(raw)==fit and sha(fit)==m['fit_sha256'],'FIT резервной копии не совпадает.')
    return m,fit

def write_verified(b,directory,content,*,restore=False):
    """Explicitly called after operator confirmation; full readback before exit.
    No retries, no boot/env writes. Refuse unknown legacy DFU fit_size behavior.
    """
    fit=check_dfu(content)
    require(len(fit)<=SF_SAFE_LIMIT,'FIT превышает безопасные 22 МиБ для защищённого SF DFU. Запись запрещена; используйте штатный FRM updater.')
    m,original=read_backup(directory);b.verify_options();d=guard(b)
    require(not restore or fit==original,'Восстановление допускает только FIT из выбранной резервной копии.')
    if m.get('device_serial','UNKNOWN').upper() not in ('UNKNOWN','NONE','-'):
        require(d.serial==m['device_serial'],'Serial Pluto не совпадает с резервной копией.')
    with tempfile.TemporaryDirectory(prefix='pmw-flash-verify-') as td:
        p=Path(td)
        for alt in (0,2,3):
            name=PARTS[alt][0]+'.raw';raw=upload(b,d,alt,p/name)
            if alt!=3:require(sha(raw)==m['parts'][name]['sha256'],'Boot/factory отличается от резервной копии.')
            else:require(env_support(raw),'Фактический U-Boot env не подтверждает автоматическое обновление fit_size. Остановлено до записи; используйте штатный FRM updater.')
        if not restore:
            raw=upload(b,d,1,p/'before.raw');require(valid_fit(raw)==original,'Текущий FIT изменился — сделайте новую резервную копию.')
        image=p/'verified_firmware.dfu';image.write_bytes(content);guard(b,d)
        r=b.dfu(*args_for(d,1),'-D',str(image),timeout=900)
        require(re.search(r'(?i)download done|file downloaded successfully',r),'DFU не подтвердил запись. Не выходите из DFU; сохраните журнал.')
        raw=upload(b,d,1,p/'readback.raw');require(valid_fit(raw)==fit,'Считанный FIT не совпал. Не выходите из DFU; восстановите из backup.')
        guard(b,d);b.dfu(*args_for(d,1),'-e',timeout=30)
    return sha(fit)

def prepare_frm(directory,content,dest):
    """Offline export only; the user must verify stock USB updater separately."""
    fit=check_dfu(content);m,original=read_backup(directory)
    require(len(original)<=SF_SAFE_LIMIT,'Исходный FIT больше 22 МиБ: штатный SF откат не подтверждён.')
    require(m.get('fit_size_supported') is True and env_support((directory/'uboot-env.dfu.raw').read_bytes()),'Нет проверенного окружения U-Boot для отката.')
    require(dest.name=='pluto.frm','Имя для штатного updater должно быть pluto.frm.')
    frm=fit+hashlib.md5(fit).hexdigest().encode()+b'\n'
    with dest.open('xb') as fp:fp.write(frm)
    check=dest.read_bytes();require(check==frm,'FRM не совпал при проверке файла на ПК.')
    return sha(fit)

def verify_programmed(b,directory,content):
    """Read-only SF verification after stock FRM update. No -D or -e."""
    fit=check_dfu(content);m,original=read_backup(directory);b.verify_options();d=guard(b)
    if m.get('device_serial','UNKNOWN').upper() not in ('UNKNOWN','NONE','-'):
        require(d.serial==m['device_serial'],'Serial Pluto не совпадает с резервной копией.')
    with tempfile.TemporaryDirectory(prefix='pmw-frm-readback-') as td:
        p=Path(td)
        for alt in (0,2,4):
            name=PARTS[alt][0]+'.raw';raw=upload(b,d,alt,p/name)
            require(sha(raw)==m['parts'][name]['sha256'],'Boot/factory/spare отличается от копии: '+name)
        raw=upload(b,d,1,p/'firmware.raw');require(valid_fit(raw)==fit,'Записанный FIT не совпал с ожидаемым.')
        env=env_values(upload(b,d,3,p/'env.raw'));original_env=env_values((directory/'uboot-env.dfu.raw').read_bytes())
        require(env is not None and original_env is not None,'CRC окружения U-Boot неверна.')
        size=env.pop('fit_size','');original_env.pop('fit_size',None)
        require(re.fullmatch(r'(?:0[xX])?[0-9a-fA-F]+',size) and int(size,16)==len(fit),'fit_size не совпал с точным FIT.')
        require(env==original_env,'Окружение U-Boot изменилось помимо fit_size.')
    return sha(fit)

def candidate(root):
    p=root/'FLASH_MANIFEST.json';require(p.is_file(),'В RAM-комплекте запись PMW в flash отключена.')
    m=json.loads(p.read_text(encoding='utf-8'));name=m.get('image','')
    require(m.get('schema')==3 and m.get('method')=='stock_frm_only' and re.fullmatch(r'pmw_area06_30_[a-z0-9_]+_ram\.dfu',name or '') and m.get('partition')=='firmware.dfu','Неверный или устаревший FRM-манифест (требуется stock_frm_only).')
    q=m.get('qualification',{});require(isinstance(q,dict) and m.get('physical_qualification') is True and q.get('operator_approved') is True and q.get('physical_ram_checked') is True,'Требуется подтверждённая физическая RAM-приёмка и разрешение оператора.')
    require(re.fullmatch(r'[0-9a-f]{40}',m.get('source_commit','')) and q.get('runtime_revision')==m['source_commit'] and q.get('dfu_sha256')==m.get('sha256'),'Приёмка не относится к этому образу.')
    data=(root/name).read_bytes();require(len(data)==m.get('bytes') and sha(data)==m.get('sha256'),'Flash-образ SHA256 не совпал.')
    fit=check_dfu(data);require(len(fit)==m.get('fit_bytes') and sha(fit)==m.get('fit_sha256'),'FIT не совпадает с проверенным RAM-образом.')
    build=json.loads((root/'BUILD_MANIFEST.json').read_text(encoding='utf-8'))
    require(build.get('runtime_revision')==m['source_commit'] and build.get('dfu_sha256')==m['sha256'] and build.get('dfu_bytes')==len(data),'Build манифест не совпадает с flash-образом.')
    return data

def main():
    if os.name!='nt':raise SystemExit('Работает на Windows с подключённой Pluto.')
    import tkinter as tk
    from tkinter import ttk,messagebox,filedialog,simpledialog
    import queue
    root=Path(__file__).resolve().parent;window=tk.Tk();window.title('PMW • резервная копия / SF DFU');window.geometry('1000x560')
    ttk.Label(window,text='Pluto SF DFU — сохранение и восстановление',font=('Segoe UI',15,'bold')).pack(pady=8)
    ttk.Label(window,text='SF DFU: backup, проверка и откат исходного FIT до 22 МиБ.\nПервый PMW flash: только через проверенный штатный FRM updater. Сохраните backup локально.',justify='center').pack(pady=4)
    output=tk.Text(window,wrap='word',height=17);output.pack(fill='both',expand=True,padx=10,pady=8);output.configure(state='disabled');q=queue.Queue();buttons=[];busy=False
    log_path=root/'pluto_flash_tool.log'
    def log(s):
        value=str(s);q.put(('text',value))
        try:
            with log_path.open('a',encoding='utf-8') as fp:fp.write(time.strftime('%Y-%m-%d %H:%M:%S ')+value+'\n')
        except OSError:pass # GUI still shows failure; backup is stored separately

    def run(fn):
        nonlocal busy
        if busy:return
        busy=True
        for x in buttons:x.configure(state='disabled')
        def worker():
            try:
                exe=find_dfu();require(exe,'dfu-util не найден.');b=USBBackend(exe,log);log(fn(b))
            except Exception as e:log('ОСТАНОВЛЕНО: '+str(e)+'\nАвтоматического повтора или выхода из DFU нет.')
            finally:q.put(('done',''))
        threading.Thread(target=worker,daemon=False).start()
    def pump():
        nonlocal busy
        while True:
            try:k,s=q.get_nowait()
            except queue.Empty:break
            if k=='text':output.configure(state='normal');output.insert('end',s+'\n');output.see('end');output.configure(state='disabled')
            else:
                busy=False
                for x in buttons:x.configure(state='normal')
                buttons[2].configure(state='disabled')
                if not (root/'FLASH_MANIFEST.json').exists():
                    buttons[2].configure(state='disabled');buttons[4].configure(state='disabled');buttons[5].configure(state='disabled')
        window.after(100,pump)
    def make_backup():
        parent=filedialog.askdirectory(title='Папка на ПК для резервной копии',initialdir=str(root))
        if not parent:return
        dest=Path(parent)/('Pluto-backup-'+time.strftime('%Y%m%d-%H%M%S'))
        def done(b):
            m=backup(b,dest)
            return ('Резервная копия OK: '+str(dest)+'; fit_size U-Boot: '+str(m['fit_size_supported'])+'; FIT bytes: '+str(m['fit_bytes'])+'; SF rollback <=22 МиБ: '+str(m['rollback_sf_size_safe']))
        run(done)
    def program(restore):
        p=filedialog.askdirectory(title='Папка проверенной резервной копии Pluto (BACKUP_MANIFEST.json)',initialdir=str(root))
        if not p:return
        if not messagebox.askyesno('ВНИМАНИЕ','Вы подтвердили стабильное питание и USB, хотите записать только firmware-раздел? Boot и factory не записываются напрямую; при выходе SF DFU U-Boot может сохранить окружение по умолчанию и новый fit_size. Не отключать кабель до результата.'):return
        phrase=simpledialog.askstring('Подтверждение записи','Введите FLASH для продолжения:')
        if phrase!='FLASH':return
        run(lambda b:'Запись и чтение обратно совпали, FIT SHA256 '+write_verified(b,Path(p),(Path(p)/'original_firmware.dfu').read_bytes() if restore else candidate(root),restore=restore))
    def export_frm():
        backup_dir=filedialog.askdirectory(title='Папка проверенной исходной копии Pluto',initialdir=str(root))
        if not backup_dir:return
        parent=filedialog.askdirectory(title='Папка на ПК для штатного pluto.frm (НЕ USB диск Pluto)',initialdir=str(root))
        if not parent:return
        try:
            # Reject removable/network drives and the Pluto volume; export is not installation.
            import ctypes
            base=Path(parent).resolve();anchor=base.anchor
            require(anchor and ctypes.windll.kernel32.GetDriveTypeW(str(anchor))==3,'Выберите локальный фиксированный диск ПК, не USB Pluto.')
            label=ctypes.create_unicode_buffer(261)
            require(ctypes.windll.kernel32.GetVolumeInformationW(str(anchor),label,len(label),None,None,None,None,0) and label.value.lower()!='plutosdr','Том ПК не подтверждён; не экспортируем прямо на Pluto.')
            p=base/'pluto.frm';digest=prepare_frm(Path(backup_dir),candidate(root),p)
            log('Создан pluto.frm на ПК: '+str(p)+'; FIT SHA256 '+digest+'; только по инструкции для штатного updater.')
        except Exception as e:log('REFUSED: '+str(e))
    def verify_frm():
        p=filedialog.askdirectory(title='Папка исходной проверенной копии Pluto',initialdir=str(root))
        if p:run(lambda b:'Чтение обратно OK (без записи): FIT SHA256 '+verify_programmed(b,Path(p),candidate(root)))
    row=ttk.Frame(window);row.pack(pady=8)
    for title,fn in [('Проверить SF DFU',lambda:run(lambda b:guard(b))),('Создать резервную копию',make_backup),('SF запись запрещена',lambda:None),('Восстановить из копии',lambda:program(True)),('Создать FRM',export_frm),('Проверить flash (чтение)',verify_frm)]:
        x=ttk.Button(row,text=title,command=fn);x.pack(side='left',padx=4);buttons.append(x)
    buttons[2].configure(state='disabled')
    if not (root/'FLASH_MANIFEST.json').exists():
        buttons[4].configure(state='disabled');buttons[5].configure(state='disabled')
    def close():
        if busy:messagebox.showwarning('Идёт операция','Не закрывайте окно до завершения.')
        else:window.destroy()
    window.protocol('WM_DELETE_WINDOW',close);pump();window.mainloop()
if __name__=='__main__':main()
