"""64-bit Windows, local fixed NTFS only. Never use a check-then-replace operation."""
import os, re, secrets
from contextlib import contextmanager, ExitStack
from pathlib import PureWindowsPath
from local_io import require, digest

def components(value):
    raw=os.fspath(value).replace('/','\\')
    p=PureWindowsPath(raw)
    require(p.name and not raw.startswith('\\') and
            (not p.drive or (p.is_absolute() and re.fullmatch('[A-Za-z]:',p.drive))))
    for item in p.parts[int(bool(p.anchor)):]:
        require(item not in ('.','..') and item[-1] not in '. ' and
                not re.search(r'[<>:"|?*\x00-\x1f~]',item) and
                not re.fullmatch(r'(?i)(?:con|prn|aux|nul|clock\$|conin\$|conout\$|(?:com|lpt)[0-9¹²³])',item.split('.')[0].rstrip()))
    return p

if os.name=='nt':
    import ctypes as c
    from ctypes import wintypes as w
    require(c.sizeof(c.c_void_p)==8)
    k=c.WinDLL('kernel32',use_last_error=True)
    security=c.WinDLL('advapi32',use_last_error=True)
    H,D,P,W=w.HANDLE,w.DWORD,c.c_void_p,w.LPCWSTR
    def api(dll,name,ret,*args):
        fn=getattr(dll,name)
        fn.restype,fn.argtypes=ret,args
        return fn
    create=api(k,'CreateFileW',H,W,D,D,P,D,D,H)
    query=api(k,'GetFileInformationByHandle',w.BOOL,H,P)
    change=api(k,'SetFileInformationByHandle',w.BOOL,H,D,P,D)
    close=api(k,'CloseHandle',w.BOOL,H)
    flush=api(k,'FlushFileBuffers',w.BOOL,H)
    read=api(k,'ReadFile',w.BOOL,H,P,D,P,P)
    write=api(k,'WriteFile',w.BOOL,H,P,D,P,P)
    drive=api(k,'GetDriveTypeW',w.UINT,W)
    volume=api(k,'GetVolumeInformationW',w.BOOL,W,P,D,P,P,P,P,D)
    convert=api(security,'ConvertStringSecurityDescriptorToSecurityDescriptorW',w.BOOL,W,D,P,P)
    release=api(k,'LocalFree',P,P)
    class Attributes(c.Structure):
        _fields_=[('length',D),('descriptor',P),('inherit',w.BOOL)]
    class Info(c.Structure):
        _fields_=[('attributes',D),('times',w.FILETIME*3),('volume',D),
                  ('high',D),('low',D),('links',D),('idHigh',D),('idLow',D)]
    class Rename(c.Structure):
        _fields_=[('flags',D),('root',H),('length',D),('name',w.WCHAR*260)]

def checked(ok):
    if not ok:raise c.WinError(c.get_last_error())

@contextmanager
def opened(path,access,share,mode,flags,attrs=None):
    h=create(str(path),access,share,attrs,mode,flags|0x00200000,None)
    checked(h!=P(-1).value)
    try:yield h
    finally:close(h)

def info(h,directory=False):
    value=Info()
    checked(query(h,c.byref(value)))
    require(not value.attributes & (0x400|0x40|0x1000) and bool(value.attributes & 16)==directory)
    if not directory:require(value.links==1)
    return value

@contextmanager
def pinned(path):
    p=components(path)
    if not p.is_absolute():p=components(str(PureWindowsPath(os.getcwd())/p))
    require(len(str(p))<248 and drive(p.anchor)==3)
    fs=c.create_unicode_buffer(64)
    checked(volume(p.anchor,None,0,None,None,None,fs,64))
    require(fs.value=='NTFS')
    with ExitStack() as stack:
        for parent in reversed(p.parents):
            # Disallow write/delete sharing on each ancestor until the operation finishes.
            handle=stack.enter_context(opened(parent,0x80,1,3,0x02000000))
            info(handle,True)
        yield p

def snapshot(path,maximum):
    with pinned(path) as p, opened(p,0x80000000,1,3,0) as h:
        st=info(h)
        size=(st.high<<32)+st.low
        require(0<size<=maximum)
        data=bytearray(size)
        count=D()
        checked(read(h,(c.c_char*size).from_buffer(data),size,c.byref(count),None))
        require(count.value==size)
        return bytes(data)

def publish(path,buf,sources,maximum):
    with pinned(path) as p:
        tmp=p.with_name('.reco-'+secrets.token_hex(12)+'.tmp')
        require(len(str(tmp))<259)
        sd=P()
        # Protected DACL granting access only to the object's owner.
        checked(convert('D:P(A;;FA;;;OW)',1,c.byref(sd),None))
        try:
            sa=Attributes(c.sizeof(Attributes),sd,False)
            with opened(tmp,0x40010080,0,1,0x80,c.byref(sa)) as h:
                try:
                    info(h)
                    delete=w.BOOL(1)
                    checked(change(h,4,c.byref(delete),c.sizeof(delete)))
                    data=buf.getbuffer()
                    length=len(data)
                    count=D()
                    checked(write(h,(c.c_char*length).from_buffer(data),length,c.byref(count),None))
                    require(count.value==length)
                    checked(flush(h))
                    for src,original in sources:require(digest(snapshot(src,maximum))==original)
                    rename=Rename()
                    rename.name=str(p)
                    rename.length=len(str(p).encode('utf-16-le'))
                    require(rename.length<520)
                    # FileRenameInfo, ReplaceIfExists FALSE. Same directory and open handle.
                    keep=w.BOOL(0)
                    checked(change(h,4,c.byref(keep),c.sizeof(keep)))
                    checked(change(h,3,c.byref(rename),c.sizeof(rename)))
                except BaseException:
                    delete=w.BOOL(1)
                    checked(change(h,4,c.byref(delete),c.sizeof(delete)))
                    raise
        finally:release(sd)

def restrict(memory,seconds):
    # x64 JOBOBJECT_EXTENDED_LIMIT_INFORMATION. Keep job open until process exit.
    class Limits(c.Structure):
        _fields_=[('time',c.c_longlong),('jobtime',c.c_longlong),('flags',D),
                  ('minws',c.c_size_t),('maxws',c.c_size_t),('active',D),
                  ('affinity',c.c_size_t),('priority',D),('scheduling',D),
                  ('io',c.c_ulonglong*6),('memory',c.c_size_t),('other',c.c_size_t*3)]
    require(c.sizeof(Limits)==144 and Limits.memory.offset==112)
    obj=api(k,'CreateJobObjectW',H,P,W)(None,None)
    checked(obj)
    limits=Limits()
    limits.flags=0x102
    limits.time=seconds*10000000
    limits.memory=memory<<20
    checked(api(k,'SetInformationJobObject',w.BOOL,H,D,P,D)(obj,9,c.byref(limits),c.sizeof(limits)))
    checked(api(k,'AssignProcessToJobObject',w.BOOL,H,H)(obj,H(-1)))
