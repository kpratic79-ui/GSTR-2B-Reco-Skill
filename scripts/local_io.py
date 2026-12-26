"""One-shot Windows/Linux CLI boundary. All report construction happens in memory."""
import argparse, hashlib, io, os, re, stat, sys, warnings, zipfile
from contextlib import contextmanager
from pathlib import Path
from xml.etree import ElementTree as ET

MAX = 8 << 20
ROWS = 10000
CACHED = False

def limits(parser):
    parser.add_argument('--cached-arithmetic',action='store_true')
    parser.add_argument('--max-rows',type=int,default=200000)
    parser.add_argument('--max-input-mib',type=int,default=128)
    parser.add_argument('--memory-mib',type=int,default=6144)
    parser.add_argument('--cpu-seconds',type=int,default=1200)

def configure(args):
    global MAX,ROWS,CACHED
    CACHED=args.cached_arithmetic
    require(1<=args.max_rows<=400000 and 1<=args.max_input_mib<=256)
    require(512<=args.memory_mib<=16384 and 10<=args.cpu_seconds<=3600)
    MAX,ROWS=args.max_input_mib<<20,args.max_rows
    protect(args.memory_mib,args.cpu_seconds)


def require(ok):
    if not ok:
        raise ValueError("Unsupported or unsafe input")

class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("Invalid arguments")

def protect(memory=1536,seconds=120):
    warnings.simplefilter("ignore")
    require(sys.platform in ("linux","win32") and sys.version_info >= (3, 12))
    from importlib.metadata import version
    for pkg, pin in [('openpyxl','3.1.5'),('et_xmlfile','2.0.0'),('XlsxWriter','3.2.9'),('lxml','6.1.1')]:
        require(version(pkg)==pin)
    if os.name=='nt':
        import windows_io
        return windows_io.restrict(memory,seconds)
    import resource
    for key, cap in [(resource.RLIMIT_CORE, 0), (resource.RLIMIT_AS, memory << 20),
                     (resource.RLIMIT_CPU, seconds)]:
        soft, hard = resource.getrlimit(key)
        resource.setrlimit(key, (cap if soft < 0 else min(cap, soft), hard))

@contextmanager
def parent(path):
    require(sys.platform == 'linux')
    p = Path(path)
    require(p.name and '..' not in p.parts and not str(path).startswith('//')
            and not re.search(r'[\\:\x00-\x1f]', str(path)))
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    fd = os.open(p.anchor or '.', flags)
    try:
        for item in p.parent.parts[int(p.is_absolute()):]:
            new = os.open(item, flags, dir_fd=fd)
            os.close(fd)
            fd = new
        yield fd, p.name
    finally:
        os.close(fd)

def snapshot(path):
    if os.name=='nt':
        import windows_io
        return windows_io.snapshot(path,MAX)
    with parent(path) as (fd, name):
        st = os.stat(name, dir_fd=fd, follow_symlinks=False)
        require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and 0 < st.st_size <= MAX)
        with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd), 'rb') as f:
            require(os.path.samestat(st, os.fstat(f.fileno())))
            data = f.read(MAX + 1)
            require(len(data) == st.st_size)
            return data

def digest(data):
    return hashlib.sha256(data).digest()

def publish(path, buf, sources):
    require(Path(path).suffix.lower() == '.xlsx' and 0 < len(buf.getbuffer()) <= 512 << 20)
    if os.name=='nt':
        import windows_io
        return windows_io.publish(path,buf,sources,MAX)
    with parent(path) as (fd, name):
        d = os.fstat(fd)
        require(d.st_uid == os.geteuid() and not d.st_mode & 0o022)
        with os.fdopen(os.open('.', os.O_TMPFILE | os.O_RDWR, 0o600, dir_fd=fd), 'wb') as f:
            f.write(buf.getbuffer())
            f.flush()
            os.fsync(f.fileno())
            for src, original in sources:
                require(digest(snapshot(src)) == original)
            # Atomic link fails for every existing directory entry, including dangling links.
            os.link('/proc/self/fd/' + str(f.fileno()), name, dst_dir_fd=fd, follow_symlinks=True)

PART = re.compile(r'(?:\[Content_Types\]\.xml|_rels/\.rels|docProps/(?:core|app)\.xml|xl/(?:_rels/workbook\.xml\.rels|(?:workbook|styles|sharedStrings|theme/theme1|worksheets/sheet[1-9][0-9]?)\.xml))')
BLOCK = set('formula formula1 formula2 externalReference hyperlink oleObject drawing legacyDrawing dataValidation conditionalFormatting extLst pivotCache connection webPublishItem'.split())

def check_xlsx(data, streaming=False):
    # Check every package part before openpyxl. Permit passive print/filter ranges.
    cell_limit=max(300000,32*ROWS) if streaming else min(3000000,max(300000,ROWS*24))
    expanded=min(512<<20,max(32<<20,cell_limit*70))
    merged=0
    from openpyxl.utils import range_boundaries
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        entries = z.infolist()
        require(len(entries) <= 32 and len(set(z.namelist())) == len(entries))
        require(sum(i.file_size for i in entries) <= expanded)
        area = cells = nodes = 0
        for i in entries:
            require(PART.fullmatch(i.orig_filename) and i.compress_type in (0,8)
                    and not i.flag_bits & 1 and i.file_size <= (expanded if i.filename.startswith("xl/worksheets/") else 64<<20)
                    and i.file_size <= 200 * max(i.compress_size, 1))
            raw = z.read(i)
            raw.decode('utf-8-sig')
            require(b'\0' not in raw and b'<!' not in raw and
                    not re.search(br'(?i)<\?xml[^>]*encoding\s*=\s*["\'](?!utf-8["\'])', raw))
            height = width = depth = 0
            lastrow = 0
            lastcol=0
            need_value=False
            for event, el in ET.iterparse(io.BytesIO(raw), events=('start','end')):
                tag=el.tag.split('}')[-1]
                if event == 'end':
                    if tag=='f':
                        # No functions, other sheets, links, arrays or shared formulas.
                        require(CACHED and not el.attrib and re.fullmatch(r'[A-Z0-9$ .+*/%()-]{1,256}',el.text or '')
                                and not re.search(r'[A-Z]{4,}|[A-Z] *\(',el.text))
                        need_value=True
                    if tag=='v' and need_value:
                        require(re.fullmatch(r'-?[0-9]{1,15}(?:[.][0-9]{1,10})?',el.text or ''))
                        need_value=False
                    if tag=='c':require(not need_value)
                    if tag=='definedName':
                        require(el.get('name') in ('_xlnm._FilterDatabase','_xlnm.Print_Area','_xlnm.Print_Titles')
                                and re.fullmatch(r"[\w '.!$:,()-]{1,512}",el.text or '') and '(' not in el.text.split('!')[-1])
                    depth -= 1
                    el.clear()
                    continue
                nodes += 1
                depth += 1
                tag = el.tag.split('}')[-1]
                require(nodes <= 4*cell_limit+200000 and depth <= 48 and tag not in BLOCK)
                if tag=='c':cell_type=el.get('t','n')
                if tag=='f':require(cell_type=='n')
                if tag in ('Override','Default'):
                    require(not re.search('macro|vba|external|activex|oleobject|connections',el.get('ContentType',''),re.I))
                if tag == 'Relationship':
                    require(el.get('Type','').split('/')[-1] in {
                        'officeDocument','core-properties','extended-properties','worksheet','styles','theme','sharedStrings'})

                    require(el.get('TargetMode','Internal') == 'Internal' and
                            PART.fullmatch(el.get('Target','').removeprefix('/')) or
                            (el.get('TargetMode','Internal') == 'Internal' and
                             re.fullmatch(r'(?:styles|sharedStrings|theme/theme1|worksheets/sheet\d+)\.xml',el.get('Target',''))))
                if tag=='sheetFormatPr': require(el.get('zeroHeight','0') in ('0','false'))
                if tag=='mergeCell':
                    a,b,c,r=range_boundaries(el.get('ref',''))
                    require(1<=a<=c<=256 and 1<=b<=r<=ROWS+30)
                    merged+=(c-a+1)*(r-b+1)
                    require(merged<=100000)
                if tag == 'sheet':
                    require(el.get('state','visible') == 'visible' and re.fullmatch(r'[\w .()&-]{1,31}',el.get('name','')))
                if tag in ('row','col'):
                    require(el.get('hidden','0') in ('0','false') and el.get('collapsed','0') in ('0','false') and float(el.get('ht','1'))>0 and float(el.get('width','1'))>0)
                    if tag == 'row':
                        require(lastrow < int(el.get('r','0')) <= ROWS+30)
                        lastrow = int(el.get('r'))
                        lastcol=0
                    else: require(0 < int(el.get('min','0')) <= int(el.get('max','0')) <= 256)
                if tag in ('dimension','c'):
                    ref = el.get('ref' if tag=='dimension' else 'r','')
                    if tag == 'c':
                        require(re.fullmatch('[A-Z]{1,2}[1-9][0-9]{0,5}',ref))
                        cells += 1
                    a,b,c,r = range_boundaries(ref)
                    require(1 <= a <= c <= 256 and 1 <= b <= r <= ROWS+30)
                    if tag=='c':
                        require(r==lastrow and c>lastcol)
                        lastcol=c
                    height, width = max(height,r), max(width,c)
            require(not need_value)
            area += height * width
            require(area <= cell_limit and cells <= cell_limit)

def workbook(data,streaming=False):
    import openpyxl
    check_xlsx(data,streaming)
    wb = openpyxl.load_workbook(io.BytesIO(data), keep_links=False,read_only=streaming,data_only=CACHED)
    require(not wb.defined_names and len(wb.worksheets) <= 12)
    if streaming:return wb
    for ws in wb:
        require(ws.sheet_state == 'visible' and not ws.defined_names and not ws.sheet_format.zeroHeight)
        for c in ws._cells.values():
            require(c.data_type != 'f' and not c.hyperlink and not c.comment and len(str(c.value)) <= 2048)
    return wb
