"""Administrator-installed proprietary EID converter; never downloads software."""
import os
from pathlib import Path
import signal
import subprocess
import tempfile

MAX_PDF_BYTES = 50 * 1024 * 1024


def convert_eid(data):
    """Adapter contract: /absolute/executable input.eid output.pdf (no shell)."""
    executable = os.environ.get('DEEPANALYZE_EID_CONVERTER', '')
    if (not executable or not Path(executable).is_absolute()
            or not Path(executable).is_file() or not os.access(executable,os.X_OK)):
        raise ValueError('EID为永中专有格式。尚未配置可用的本地永中转换组件；'
                         '请由管理员设置DEEPANALYZE_EID_CONVERTER，或在永中另存为DOCX/PDF后上传。')
    with tempfile.TemporaryDirectory(prefix='deepanalyze-eid-') as directory:
        source, target = Path(directory)/'input.eid', Path(directory)/'output.pdf'
        source.write_bytes(data)
        process = subprocess.Popen([executable,str(source),str(target)],cwd=directory,
                                   stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL,start_new_session=True)
        try:
            code = process.wait(timeout=300)
        except subprocess.TimeoutExpired as exc:
            os.killpg(process.pid,signal.SIGKILL)
            process.wait()
            raise ValueError('本地EID转换超时，请检查永中组件或另存为PDF。') from exc
        if code or target.is_symlink() or not target.is_file():
            raise ValueError('本地EID转换未成功，请检查组件授权、架构兼容性和源文件。')
        with target.open('rb') as stream:
            output = stream.read(MAX_PDF_BYTES+1)
        if len(output)>MAX_PDF_BYTES or not output.startswith(b'%PDF-'):
            raise ValueError('EID组件未生成有效且大小受限的PDF，已停止学习。')
        return output
