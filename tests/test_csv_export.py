import csv
from pathlib import Path
import tempfile
import threading
import unittest
import numpy as np
from src.models.recording import Recording,ParseCancelled
from src.models.calibration import ProbeCalibration
from src.models.csv_export import export_csv


class CsvExportTests(unittest.TestCase):
    def record(self):
        return Recording(Path('source.hex'),np.array([[2048,2048],[3072,3072],[0,4095]],dtype=np.uint16),
                         trigger_index=1,sample_rate_hz=5e6,calibration=ProbeCalibration(1000,20))

    def test_export_all_samples_with_time_physical_values_and_exact_adc(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'wave.csv';progress=[]
            export_csv(self.record(),path,chunk_size=1,progress=lambda n,total:progress.append((n,total)))
            with path.open(newline='',encoding='utf-8') as f:rows=list(csv.reader(f))
            self.assertEqual(rows[0],['Time_s','Voltage_V','Current_A','Voltage_ADC','Current_ADC'])
            self.assertEqual(len(rows),4)
            np.testing.assert_allclose([float(row[0]) for row in rows[1:]],[-2e-7,0,2e-7])
            self.assertEqual([float(v) for v in rows[2]],[0,3000,60,3072,3072])
            self.assertEqual(rows[3][3:],['0','4095']);self.assertEqual(progress[-1],(3,3))

    def test_cancel_preserves_existing_destination_and_cleans_temporary_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'wave.csv';path.write_text('old export','utf-8');cancel=threading.Event()
            with self.assertRaises(ParseCancelled):
                export_csv(self.record(),path,cancel=cancel,chunk_size=1,progress=lambda *args:cancel.set())
            self.assertEqual(path.read_text('utf-8'),'old export')
            self.assertEqual(list(Path(tmp).iterdir()),[path])

    def test_export_rejects_overwriting_source(self):
        with self.assertRaises(ValueError):export_csv(self.record(),Path('source.hex'))


if __name__=='__main__':unittest.main()
