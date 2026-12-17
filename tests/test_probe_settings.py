import json
from pathlib import Path
import tempfile
import unittest
from dataclasses import replace
import numpy as np
from src.models.calibration import ProbeCalibration
from src.models.recording import Recording,load_recording,make_view
from src.models.waveform import sample_at,measurement


class ProbeSettingsTests(unittest.TestCase):
    def test_custom_factors_update_curve_cursor_and_delta_but_not_adc(self):
        samples=np.array([[2048,2048],[3072,3072]],dtype=np.uint16)
        r=Recording(Path('probe.hex'),samples,calibration=ProbeCalibration(1000,20))
        curve=make_view(r);a=sample_at(r,0);b=sample_at(r,.00001)
        np.testing.assert_allclose(curve.voltage,[0,3000]);np.testing.assert_allclose(curve.current,[0,60])
        self.assertEqual((b.voltage,b.current,b.voltage_raw,b.current_raw),(3000,60,3072,3072))
        self.assertEqual(measurement(a,b)['current'],60)
        changed=replace(r,calibration=ProbeCalibration(2000,10))
        self.assertIs(changed.samples,r.samples);self.assertEqual(sample_at(changed,.00001).voltage,6000)

    def test_saved_calibration_and_bare_hex_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'probe.hex';path.write_bytes(b'0C000C00')
            default=ProbeCalibration(1000,20)
            self.assertEqual(load_recording(path,default_calibration=default).calibration,default)
            Path(str(path)+'.json').write_text(json.dumps({'calibration':ProbeCalibration(2000,10).to_dict()}),'utf-8')
            r=load_recording(path,default_calibration=default)
            self.assertEqual(sample_at(r,0).voltage,6000);self.assertEqual(sample_at(r,0).current,30)

    def test_invalid_factors_are_rejected(self):
        for value in (0,-1,float('nan'),float('inf')):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):ProbeCalibration(value,40)
                with self.assertRaises(ValueError):ProbeCalibration(5000,value)
    def test_capture_and_archive_keep_selected_calibration(self):
        from src.models.core import CaptureConfig
        from src.models.v26_protocol import AcquisitionSettings
        from src.models.v26_session import V26Session
        from src.models.archives import save_archive
        from tools.v26_simulator import Simulator
        from test_reset import wait
        with tempfile.TemporaryDirectory() as tmp:
            board=Simulator(rate_support=True)
            s=V26Session(CaptureConfig('127.0.0.1',board.port,Path(tmp)/'cache'),calibration=ProbeCalibration(1000,20))
            try:
                s.start();wait(s,lambda x:x['can_start'])
                s.submit('start',AcquisitionSettings(len_mode=1,length=10,mode=1))
                wait(s,lambda x:x['can_read']);s.submit('read')
                snap=wait(s,lambda x:x['completed']==1)
                source=Path(snap['last_path'])
                self.assertEqual(load_recording(source).calibration,ProbeCalibration(1000,20))
                target=save_archive(source,Path(tmp)/'archive',calibration=ProbeCalibration(2000,10))
                self.assertEqual(load_recording(target).calibration,ProbeCalibration(2000,10))
                self.assertEqual(source.read_bytes(),target.read_bytes())
            finally:s.stop();s.wait(3);board.close()



if __name__=='__main__':unittest.main()
