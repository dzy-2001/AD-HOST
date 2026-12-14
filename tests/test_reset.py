"""RST transport variants are simulations; firmware ACK timing is not assumed."""
from pathlib import Path
import json
import socket
import tempfile
import threading
from unittest.mock import patch
import time
import unittest
from src.models.core import CaptureConfig
from src.models.v26_protocol import AcquisitionSettings
from src.models.v26_session import V26Session
from src.models.status import present_status
from tools.v26_simulator import Simulator


class ResetBoard(Simulator):
    def __init__(self,reply='close',diagnostic_only=False,**kwargs):
        self.reset_reply=reply;self.diagnostic_only=diagnostic_only
        super().__init__(rate_support=True,**kwargs)

    def _handle(self,conn,cmd):
        if cmd=='TST' and self.diagnostic_only:
            self.commands.append((cmd,time.monotonic()));return b'\r\n?'
        if cmd=='GET' and self.fault in ('reset_stream','reset_tail'):
            self.commands.append((cmd,time.monotonic()));self.get_active.set()
            try:
                conn.sendall(b'08000ABC'*(10 if self.fault=='reset_tail' else 2))
                pending=b''
                while not self.stop_event.is_set():
                    try:data=conn.recv(1024)
                    except socket.timeout:continue
                    if not data:return None
                    pending+=data
                    if b'\r' in pending:
                        line,pending=pending.split(b'\r',1)
                        return self._handle(conn,line.decode('ascii'))
            finally:self.get_active.clear()
        if cmd!='RST':return super()._handle(conn,cmd)
        self.commands.append((cmd,time.monotonic()))
        if self.reset_reply=='reject':return b'\r\n?'
        self.phase='ready';self.active=None;self.diagnostic_only=False
        if self.reset_reply=='close':conn.shutdown(socket.SHUT_RDWR);return None
        if self.reset_reply=='silent':return None
        return b'\r\n*'


def wait(session,predicate,timeout=4):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        snap=session.snapshot()
        if predicate(snap):return snap
        time.sleep(.005)
    raise AssertionError(session.snapshot())


class ResetTests(unittest.TestCase):
    def connect(self,**kwargs):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        board=ResetBoard(**kwargs);self.addCleanup(board.close)
        session=V26Session(CaptureConfig('127.0.0.1',board.port,Path(temp.name)),command_timeout=.5,poll_interval=.02)
        self.addCleanup(lambda:(session.stop(),session.wait(3)))
        session.start();wait(session,lambda s:s['state']=='connected')
        return board,session

    def reset(self,session,text='RST'):
        try:session.submit_command(text)
        except (ValueError,RuntimeError) as exc:self.fail(f'RST rejected by host: {exc}')

    def test_reset_is_available_when_connected_including_diagnostic_only(self):
        board,s=self.connect(diagnostic_only=True)
        self.assertTrue(s.snapshot().get('can_reset',False))
        self.reset(s);self.assertTrue(s.wait(3))
        self.assertEqual([c for c,t in board.commands].count('RST'),1)
        self.assertFalse(s.snapshot()['can_reset'])

    def test_reboot_disconnect_is_expected_without_ack_and_never_retried(self):
        board,s=self.connect()
        s.submit('start',AcquisitionSettings(len_mode=1,length=10))
        wait(s,lambda x:x['can_force'])
        self.reset(s,'  rSt  ');self.assertTrue(s.wait(3))
        snap=s.snapshot();self.assertEqual(snap['state'],'finished')
        self.assertFalse(snap['error']);self.assertEqual(snap['status'],{})
        self.assertIsNone(snap['configured']);self.assertIsNone(snap['active_settings'])
        self.assertEqual(snap['reset_state'],'unconfirmed')
        names=[c for c,t in board.commands];self.assertEqual(names[names.index('RST'):],['RST'])
        self.assertIn('重新连接',present_status(snap,alive=False).hint)
        self.assertNotIn('失败',present_status(snap,alive=False).connection)

    def test_ack_closes_session_and_preserves_downloaded_record(self):
        board,s=self.connect(reply='ack')
        s.submit('start',AcquisitionSettings(len_mode=1,length=10,mode=1))
        wait(s,lambda x:x['can_read']);s.submit('read');snap=wait(s,lambda x:x['completed']==1 and x['can_start'])
        path=Path(snap['last_path']);data=path.read_bytes()
        self.reset(s);self.assertTrue(s.wait(3));snap=s.snapshot()
        self.assertEqual(snap['reset_state'],'acknowledged');self.assertEqual(snap['records'],[str(path)])
        self.assertEqual(path.read_bytes(),data)
        self.assertFalse(snap['can_start']);self.assertFalse(snap['repeat'])

    def test_no_ack_timeout_still_closes_without_reporting_reset_completed(self):
        board,s=self.connect(reply='silent');self.reset(s);self.assertTrue(s.wait(3))
        snap=s.snapshot();self.assertEqual(snap['state'],'finished')
        self.assertEqual(snap['reset_state'],'unconfirmed')
        self.assertNotIn('已确认',present_status(snap,alive=False).hint)
        self.assertEqual([c for c,t in board.commands].count('RST'),1)

    def test_rejected_reset_remains_an_error_and_stops_repeat(self):
        board,s=self.connect(reply='reject')
        s.submit('start',AcquisitionSettings(len_mode=1,length=10,mode=1),repeat=True)
        wait(s,lambda x:x['can_read']);self.reset(s);snap=wait(s,lambda x:not x['busy'])
        self.assertEqual(snap['state'],'connected');self.assertIn('RST 被设备拒绝',snap['error'])
        self.assertEqual(snap['reset_state'],'rejected');self.assertFalse(snap['repeat'])
        self.assertTrue(snap['can_read']);self.assertEqual(board.arm_count,1)

    def test_later_error_does_not_keep_old_reset_rejection_title(self):
        board,s=self.connect(reply='reject');self.reset(s);wait(s,lambda x:not x['busy'])
        s.submit_command('TST');wait(s,lambda x:not x['busy'])
        s.submit_command('ARM');snap=wait(s,lambda x:not x['busy'])
        self.assertIn('完整配置',snap['error'])
        self.assertNotEqual(present_status(snap,alive=True).stage,'复位被拒绝')

    def test_send_failure_is_not_reported_as_sent_reset(self):
        board,s=self.connect();send=s.transport.send
        def fail_reset(payload):
            if payload==b'RST\r':raise ConnectionError('模拟 RST 发送失败')
            return send(payload)
        s.transport.send=fail_reset
        self.reset(s);self.assertTrue(s.wait(3));snap=s.snapshot()
        self.assertEqual(snap['state'],'failed');self.assertIn('发送失败',snap['error'])
        self.assertNotIn('RST 已发送',present_status(snap,alive=False).hint)
        self.assertNotIn('RST',[c for c,t in board.commands])

    def test_reset_interrupts_stalled_get_and_other_commands_remain_blocked(self):
        board,s=self.connect(fault='stall_get')
        with self.assertRaises(ValueError):s.submit_command('RST extra')
        s.submit('start',AcquisitionSettings(len_mode=1,length=10,mode=1))
        wait(s,lambda x:x['can_read']);s.submit('read');self.assertTrue(board.get_active.wait(2))
        self.assertTrue(s.snapshot()['can_reset'])
        with self.assertRaises(RuntimeError):s.submit_command('VER')
        started=time.monotonic();self.reset(s)
        self.assertTrue(s.wait(2));self.assertLess(time.monotonic()-started,2)
        wait(s,lambda x:bool(board.interleaved),timeout=2)
        self.assertEqual(b''.join(board.interleaved),b'RST\r')
        snap=s.snapshot();self.assertEqual(snap['state'],'finished')
        self.assertEqual(snap['reset_state'],'unconfirmed');self.assertFalse(snap['error'])
        self.assertEqual(snap['completed'],0);self.assertFalse(snap['records'])

    def test_force_reset_during_body_or_end_marker_keeps_only_partial_record(self):
        for fault in ('reset_stream','reset_tail'):
            with self.subTest(fault=fault):
                board,s=self.connect(fault=fault)
                s.submit('start',AcquisitionSettings(len_mode=1,length=10,mode=1),repeat=True)
                wait(s,lambda x:x['can_read']);s.submit('read')
                wait(s,lambda x:x['receiving'] and x['received']>0)
                self.reset(s);self.assertTrue(s.wait(2));snap=s.snapshot()
                self.assertEqual(snap['state'],'finished');self.assertFalse(snap['repeat'])
                self.assertEqual(snap['completed'],0);self.assertEqual(snap['records'],[])
                names=[c for c,t in board.commands]
                self.assertEqual(names[names.index('GET'):],['GET','RST'])
                partials=list(s.directory.glob('*.partial.hex'));self.assertEqual(len(partials),1)
                meta=json.loads(Path(str(partials[0])+'.json').read_text('utf-8'))
                self.assertFalse(meta['complete']);self.assertIn('RST',meta['error'])
                self.assertEqual(meta['written_hex_bytes'],len(partials[0].read_bytes()))
                self.assertTrue(all(p.name.endswith('.partial.hex') for p in s.directory.glob('*.hex')))
                self.assertIn('重新连接',present_status(snap,alive=False).hint)

    def test_force_reset_does_not_wait_for_final_disk_flush(self):
        board,s=self.connect()
        flushing=threading.Event();release=threading.Event()
        import os
        real_fsync=os.fsync
        def delayed_fsync(fd):
            if threading.current_thread().name=='v26-record-writer':
                flushing.set();release.wait(4)
            return real_fsync(fd)
        with patch('src.models.v26_transport.os.fsync',side_effect=delayed_fsync):
            try:
                s.submit('start',AcquisitionSettings(len_mode=1,length=10,mode=1))
                wait(s,lambda x:x['can_read']);s.submit('read');self.assertTrue(flushing.wait(2))
                self.reset(s)
                wait(s,lambda x:any(c=='RST' for c,t in board.commands),timeout=2)
                self.assertEqual(s.snapshot()['completed'],0)
            finally:
                release.set();self.assertTrue(s.wait(3))
        self.assertEqual(s.snapshot()['state'],'finished')
        self.assertEqual(s.snapshot()['records'],[])

    def test_force_reset_preserves_an_earlier_complete_record(self):
        board,s=self.connect()
        settings=AcquisitionSettings(len_mode=1,length=10,mode=1,gap_ms=0)
        s.submit('start',settings);wait(s,lambda x:x['can_read']);s.submit('read')
        snap=wait(s,lambda x:x['completed']==1 and x['can_start'])
        path=Path(snap['last_path']);data=path.read_bytes()
        wait(s,lambda x:x['can_start'] and x['status'].get('GAP_LEFT_MS',0)==0)
        board.fault='reset_stream';s.submit('start',settings)
        wait(s,lambda x:x['can_read']);s.submit('read');wait(s,lambda x:x['receiving'] and x['received']>0)
        self.reset(s);self.assertTrue(s.wait(2));snap=s.snapshot()
        self.assertEqual(snap['records'],[str(path)]);self.assertEqual(snap['completed'],1)
        self.assertEqual(path.read_bytes(),data)

    def test_force_reset_send_failure_is_not_retried_or_shown_as_sent(self):
        board,s=self.connect(fault='reset_stream')
        s.submit('start',AcquisitionSettings(len_mode=1,length=10,mode=1))
        wait(s,lambda x:x['can_read']);s.submit('read');wait(s,lambda x:x['receiving'] and x['received']>0)
        with patch.object(s.transport,'send_reset',side_effect=ConnectionError('RST 发送失败')) as send:
            self.reset(s);self.assertTrue(s.wait(2));self.assertEqual(send.call_count,1)
        snap=s.snapshot();self.assertEqual(snap['state'],'failed');self.assertEqual(snap['records'],[])
        self.assertNotIn('RST 已发送',present_status(snap,alive=False).hint)



if __name__=='__main__':unittest.main()
