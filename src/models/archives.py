"""Explicit waveform archives; acquisition cache remains owned by the controller."""
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import threading


def reserve_directory(parent,now=None):
    """Atomically claim a minute-based name without overwriting existing data."""
    parent=Path(parent);parent.mkdir(parents=True,exist_ok=True)
    stem=(now or datetime.now()).strftime('%Y%m%d_%H%M')
    suffix=0
    while True:
        path=parent/(stem if suffix==0 else f'{stem}_{suffix}')
        try:path.mkdir();return path
        except FileExistsError:suffix+=1


def save_archive(source,parent,*,now=None,calibration=None):
    source=Path(source)
    meta=json.loads(Path(str(source)+'.json').read_text('utf-8'))
    expected=meta.get('expected_hex_bytes')
    if meta.get('complete') is not True or type(expected) is not int or expected<=0 or source.stat().st_size!=expected:
        raise ValueError('只有已完整接收且长度正确的波形可以存档')
    if calibration is not None:
        if 'calibration' in meta:meta.setdefault('capture_calibration',meta['calibration'])
        meta['calibration']=calibration.to_dict()
    directory=reserve_directory(parent,now)
    target=directory/(directory.name+'.hex')
    partial=directory/(directory.name+'.partial.hex')
    metadata=Path(str(target)+'.json')
    try:
        with source.open('rb') as src,partial.open('xb') as dst:
            shutil.copyfileobj(src,dst,1024*1024);dst.flush();os.fsync(dst.fileno())
        if partial.stat().st_size!=expected:raise OSError('存档长度与原记录不一致')
        with metadata.open('x',encoding='utf-8') as dst:
            json.dump(meta,dst,ensure_ascii=False,indent=2);dst.flush();os.fsync(dst.fileno())
        partial.replace(target)
        return target
    except Exception:
        # Only remove files created by this operation in its exclusively claimed directory.
        for path in (partial,metadata):
            try:path.unlink(missing_ok=True)
            except OSError:pass
        try:directory.rmdir()
        except OSError:pass
        raise


class ArchiveJob:
    """Save durable HEX first, then derive CSV from that exact archived record."""
    def __init__(self,source,parent,*,calibration=None,archive_path=None):
        self.source=Path(source);self.parent=Path(parent);self.calibration=calibration
        self.archive_path=Path(archive_path) if archive_path is not None else None
        self.done=threading.Event();self.path=None;self.error='';self.csv_path=None;self.csv_error=''
        self.phase='正在保存 HEX';self.progress=(0,0)
        self.thread=threading.Thread(target=self._run,name='waveform-archive',daemon=True)

    def start(self):self.thread.start()

    def _run(self):
        try:
            self.path=self.archive_path or save_archive(self.source,self.parent,calibration=self.calibration)
            self.phase='HEX 已保存，正在生成 CSV'
            try:
                from .recording import load_recording
                from .csv_export import export_csv
                recording=load_recording(self.path)
                self.csv_path=export_csv(recording,self.path.with_suffix('.csv'),progress=self._progress)
            except Exception as exc:self.csv_error=str(exc)
        except Exception as exc:self.error=str(exc)
        finally:self.done.set()

    def _progress(self,done,total):self.progress=(done,total)
