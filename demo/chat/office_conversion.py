"""Serialized local LibreOffice previews; immutable input snapshots and bounded cache."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from threading import Lock
from zipfile import ZipFile, is_zipfile

MAX_BYTES = 50 * 1024 * 1024
TIMEOUT = 300
_LOCK = Lock()
_TEMP = tempfile.TemporaryDirectory(prefix='deepanalyze-office-')
_ROOT = Path(_TEMP.name)


class OfficePreviewError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message
        super().__init__(message)


def _validate_archive(data):
    if not is_zipfile(BytesIO(data)):
        return
    with ZipFile(BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) > 20000 or sum(item.file_size for item in entries) > 256 * 1024 * 1024:
            raise OfficePreviewError(413, '文档解压后过大，请下载原文件查看。')
        for entry in entries:
            if entry.filename.lower().endswith('vbaproject.bin'):
                raise OfficePreviewError(422, '含宏的文档不进行服务器预览，请下载原文件查看。')
            if entry.filename.endswith('.rels'):
                content = archive.read(entry).decode('utf-8', errors='replace')
                # Hyperlinks are not followed; external images/templates can trigger IO.
                from defusedxml.ElementTree import fromstring
                for relation in fromstring(content):
                    if relation.get('TargetMode') == 'External' and not relation.get('Type','').endswith('/hyperlink'):
                        raise OfficePreviewError(422, '文档包含外部链接资源，请嵌入资源后预览或下载原文件。')


def _profile():
    profile = _ROOT / 'profile'
    user = profile / 'user'
    user.mkdir(parents=True, exist_ok=True)
    settings = user / 'registrymodifications.xcu'
    if not settings.exists():
        settings.write_text('''<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry">
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item>
<item oor:path="/org.openoffice.Office.Calc/Content/Update"><prop oor:name="Link" oor:op="fuse"><value>0</value></prop></item>
<item oor:path="/org.openoffice.Office.Writer/Content/Update"><prop oor:name="Link" oor:op="fuse"><value>0</value></prop></item>
</oor:items>''')
    return profile


def _command(source, destination, profile):
    args = ['--headless','--nologo','--nodefault','--nolockcheck','--norestore',
            '-env:UserInstallation='+profile.as_uri(), '--convert-to','pdf',
            '--outdir',str(destination),str(source)]
    if sys.platform == 'darwin':
        app = Path('/Applications/LibreOffice.app')
        if not app.exists():
            raise OfficePreviewError(503, '本机缺少 LibreOffice，无法预览Office文件；仍可下载原文件。')
        return ['/usr/bin/open','-n','-W','-g','--stdin',os.devnull,'--stdout',os.devnull,'--stderr',os.devnull,
                '--env','HOME='+str(profile),'--env','SAL_DISABLE_OPENCL=1','-a',str(app),'--args',*args]
    executable = shutil.which('libreoffice') or shutil.which('soffice')
    if not executable:
        raise OfficePreviewError(503, '镜像缺少LibreOffice Writer/Impress/Calc组件，请使用完整离线镜像；仍可下载原文件。')
    return [executable,*args]


def _stop_mac_converter(profile):
    # LaunchServices detaches soffice from open; only terminate this private profile.
    result = subprocess.run(['/bin/ps','-axo','pid=,command='],capture_output=True,text=True,timeout=5)
    marker = '-env:UserInstallation='+profile.as_uri()
    for line in result.stdout.splitlines():
        parts = line.strip().split(None,1)
        if len(parts)==2 and marker in parts[1] and parts[1].split()[0].endswith('/soffice'):
            try:
                os.kill(int(parts[0]),signal.SIGTERM)
            except ProcessLookupError:
                pass


def _run(source, directory):
    profile = _profile()
    env = {**os.environ, 'SAL_DISABLE_OPENCL':'1'}
    if sys.platform != 'darwin':
        env = {**env, 'SAL_USE_VCLPLUGIN':'svp'}
    command = _command(source,directory,profile)
    process = subprocess.Popen(command,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                               env=env,start_new_session=True)
    try:
        code = process.wait(timeout=TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        os.killpg(process.pid,signal.SIGKILL)
        process.wait()
        if sys.platform == 'darwin':
            _stop_mac_converter(profile)
        raise OfficePreviewError(504, 'Office预览转换超时，请稍后重试或下载原文件。') from exc
    pdf = directory / source.with_suffix('.pdf').name
    if code or not pdf.is_file():
        raise OfficePreviewError(422, 'Office转换未成功，请检查文件是否加密、损坏或缺少本地转换组件；仍可下载原文件。')
    if pdf.stat().st_size > MAX_BYTES:
        raise OfficePreviewError(413, '预览PDF超过50MB，请下载原文件查看。')
    with pdf.open('rb') as stream:
        if stream.read(5) != b'%PDF-':
            raise OfficePreviewError(422, 'Office转换未生成有效PDF，请下载原文件查看。')
    return pdf


def convert_office(source):
    """Return cache PDF for exact source bytes. Never writes into the source file."""
    if not _LOCK.acquire(timeout=2):
        raise OfficePreviewError(429, '另一个Office文件正在转换，请稍后重试。')
    try:
        with source.open('rb') as stream:
            data = stream.read(MAX_BYTES+1)
        if len(data)>MAX_BYTES:
            raise OfficePreviewError(413, '文件超过50MB预览上限，请下载原文件查看。')
        _validate_archive(data)
        digest = sha256(str(source.resolve()).encode()+b'\0'+data).hexdigest()
        cached = _ROOT / (digest+'.pdf')
        if cached.is_file():
            return cached
        with tempfile.TemporaryDirectory(dir=_ROOT, prefix='job-') as job:
            directory = Path(job)
            snapshot = directory / ('document'+source.suffix.lower())
            snapshot.write_bytes(data)
            pdf = _run(snapshot,directory)
            shutil.copyfile(pdf,cached)
        # Limit cache to 16 documents; serialized conversions prevent duplicate jobs.
        older = sorted(_ROOT.glob('*.pdf'),key=lambda p:p.stat().st_mtime,reverse=True)[16:]
        for path in older:
            path.unlink(missing_ok=True)
        return cached
    finally:
        _LOCK.release()
