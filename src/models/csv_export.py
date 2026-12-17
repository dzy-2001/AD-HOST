"""Chunked export of original samples; publish only after a complete write."""
import os
from pathlib import Path
import tempfile
import threading
import numpy as np
from .calibration import voltage_from_adc,current_from_adc
from .recording import ParseCancelled


def export_csv(recording,path,*,cancel=None,progress=None,chunk_size=65536):
    path=Path(path)
    if path.suffix.lower()!='.csv' or path.resolve()==recording.path.resolve():
        raise ValueError('请选择独立的 .csv 文件，不能覆盖原始记录')
    if chunk_size<1:raise ValueError('导出块大小必须大于零')
    def check():
        if cancel is not None and cancel.is_set():raise ParseCancelled('CSV 导出已取消')
    check();temporary=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',newline='',dir=path.parent,
                                         prefix='.'+path.name+'.',suffix='.tmp',delete=False) as f:
            temporary=Path(f.name)
            f.write('Time_s,Voltage_V,Current_A,Voltage_ADC,Current_ADC\n')
            total=len(recording.samples);origin=recording.trigger_index or 0
            for start in range(0,total,chunk_size):
                check();stop=min(total,start+chunk_size)
                raw=recording.samples[start:stop]
                time_s=(np.arange(start,stop,dtype=np.float64)-origin)/recording.sample_rate_hz
                data=np.column_stack((time_s,voltage_from_adc(raw[:,0].astype(np.float64),recording.calibration),
                                      current_from_adc(raw[:,1].astype(np.float64),recording.calibration),raw))
                np.savetxt(f,data,delimiter=',',fmt=['%.17g','%.17g','%.17g','%d','%d'])
                if progress:progress(stop,total)
            check();f.flush();os.fsync(f.fileno())
        check();os.replace(temporary,path);return path
    finally:
        if temporary is not None:temporary.unlink(missing_ok=True)


class CsvExportJob:
    def __init__(self,recording,path):
        self.recording=recording;self.path=Path(path);self.cancel=threading.Event();self.done=threading.Event()
        self.progress=(0,len(recording.samples));self.error='';self.cancelled=False
        self.thread=threading.Thread(target=self._run,name='waveform-csv-export',daemon=True)

    def start(self):self.thread.start()

    def _run(self):
        try:export_csv(self.recording,self.path,cancel=self.cancel,progress=self._progress)
        except ParseCancelled:self.cancelled=True
        except Exception as exc:self.error=str(exc)
        finally:self.recording=None;self.done.set()

    def _progress(self,done,total):self.progress=(done,total)
