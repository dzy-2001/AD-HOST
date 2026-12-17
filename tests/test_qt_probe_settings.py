import os
import sys
os.environ.setdefault('QT_QPA_PLATFORM','windows' if sys.platform=='win32' else 'offscreen')
import csv
import json
from pathlib import Path
import tempfile
import time
import unittest
from PyQt6.QtCore import QSettings
from src.app import create_application
from src.models.calibration import ProbeCalibration


class QtProbeSettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.preferences=QSettings(str(Path(self.temp.name)/'settings.ini'),QSettings.Format.IniFormat)
        self.app,self.window,self.controller=create_application(preferences=self.preferences)
        self.app.setQuitOnLastWindowClosed(False);self.addCleanup(self.shutdown)

    def pump(self,predicate):
        end=time.monotonic()+8
        while not predicate():
            self.assertLess(time.monotonic(),end)
            self.app.processEvents();time.sleep(.005)
        self.controller.refresh();self.app.processEvents()

    def shutdown(self):
        self.controller.close();self.pump(lambda:self.window.allow_close)

    def test_main_factors_change_threshold_curve_cursors_and_persist(self):
        w=self.window;c=self.controller;w.vth.setValue(3072);w.ith.setValue(3072)
        path=Path(self.temp.name)/'wave.hex';path.write_bytes(b'080008000C000C00')
        c.open_plot();wave=c.waveforms[0];wave.load_path(path)
        self.pump(lambda:wave.recording is not None and wave.current_view is not None)
        wave.set_cursor('A',0);wave.set_cursor('B',.00001)
        w.calibration_controls.voltage.setValue(1000);w.calibration_controls.current.setValue(20)
        w.calibration_controls.apply_button.click()
        self.pump(lambda:wave.current_view is not None and wave.current_view.voltage[-1]==3000)
        self.assertEqual(w.vth.value(),3072);self.assertEqual(w.ith.value(),3072)
        self.assertIn('3,000.000',w.vth_hint.text());self.assertIn('60.000',w.ith_hint.text())
        self.assertEqual(wave.cursors['B'].voltage,3000);self.assertEqual(wave.cursors['B'].current,60)
        self.assertEqual(wave.cursors['B'].voltage_raw,3072)
        self.assertEqual(float(self.preferences.value('probe/voltage')),1000)
        self.assertEqual(float(self.preferences.value('probe/current')),20)
        screenshots=os.environ.get('AD_HOST_SCREENSHOTS')
        if screenshots:
            Path(screenshots).mkdir(parents=True,exist_ok=True);w.mode.setCurrentIndex(1);w.show()
            self.app.processEvents();w.grab().save(str(Path(screenshots)/'probe-settings.png'))

    def test_record_factors_restore_and_csv_uses_current_full_record(self):
        path=Path(self.temp.name)/'saved.hex';path.write_bytes(b'0C000C00'*7000)
        Path(str(path)+'.json').write_text(json.dumps({'calibration':ProbeCalibration(2000,10).to_dict()}),'utf-8')
        self.controller.open_plot();wave=self.controller.waveforms[0];wave.load_path(path)
        self.pump(lambda:wave.recording is not None and wave.current_view is not None)
        self.assertEqual(wave.recording.calibration,ProbeCalibration(2000,10))
        self.assertEqual(wave.view.calibration_controls.voltage.value(),2000)
        wave.view.calibration_controls.voltage.setValue(1000);wave.view.calibration_controls.current.setValue(20)
        wave.view.calibration_controls.apply_button.click()
        self.pump(lambda:wave.current_view is not None and wave.current_view.voltage[0]==3000)
        dest=Path(self.temp.name)/'full.csv';wave.export_csv(dest)
        self.pump(lambda:wave.export_job is None)
        with dest.open(newline='',encoding='utf-8') as f:rows=list(csv.reader(f))
        self.assertEqual(len(rows),7001);self.assertEqual(float(rows[1][1]),3000)
        self.assertEqual(float(rows[1][2]),60);self.assertEqual(rows[-1][3:],['3072','3072'])
        self.assertTrue(wave.view.tools['csv'].isEnabled())
        screenshots=os.environ.get('AD_HOST_SCREENSHOTS')
        if screenshots:
            Path(screenshots).mkdir(parents=True,exist_ok=True);wave.view.show();self.app.processEvents()
            wave.view.grab().save(str(Path(screenshots)/'waveform-calibration-csv.png'))
        bare=Path(self.temp.name)/'bare.hex';bare.write_bytes(b'0C000C00')
        wave.load_path(bare);self.pump(lambda:wave.recording is not None and wave.current_view is not None)
        self.assertEqual(wave.recording.calibration,ProbeCalibration())


if __name__=='__main__':unittest.main()
