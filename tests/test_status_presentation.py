import unittest
from src.models.status import present_status, NoticeState


def connected(**changes):
    value=dict(state='connected',phase='就绪',status={'STATUS':0x2061},can_start=True,
               receiving=False,received=0,expected=0,completed=0,error='',status_error='')
    value.update(changes)
    return value


class StatusPresentationTests(unittest.TestCase):
    def test_indicators_distinguish_connection_and_acquisition_errors(self):
        idle=present_status(None,alive=False)
        self.assertEqual((getattr(idle,'connection_color',None),getattr(idle,'stage_color',None)),('gray','gray'))
        ready=present_status(connected(),alive=True)
        self.assertEqual((ready.connection_color,ready.stage_color),('green','green'))
        diagnostic=present_status(connected(status_error='TST 被设备拒绝'),alive=True)
        self.assertEqual((diagnostic.connection_color,diagnostic.stage_color),('green','red'))
        failed=present_status(connected(state='failed',error='连接失败'),alive=False)
        self.assertEqual(failed.connection_color,'red')
        closed=present_status(connected(state='finished'),alive=False)
        self.assertEqual((closed.connection_color,closed.stage_color),('gray','gray'))

    def test_initial_state_does_not_claim_device_is_ready(self):
        result=present_status(None,alive=False)
        self.assertEqual(result.connection,'未连接')
        self.assertEqual(result.stage,'未开始')
        self.assertIn('连接',result.hint)
        self.assertNotIn('就绪',result.hint)

    def test_live_ready_and_connecting_are_distinct(self):
        self.assertEqual(present_status(connected(),alive=True).stage,'可准备采集')
        result=present_status(connected(state='connecting'),alive=True)
        self.assertEqual(result.connection,'正在连接')
        self.assertNotIn('就绪',result.stage)

    def test_diagnostic_only_connection_is_not_ready(self):
        result=present_status(connected(status_error='TST 被设备拒绝；IERR=4'),alive=True)
        self.assertEqual(result.connection,'已连接')
        self.assertEqual(result.stage,'状态不可用')
        self.assertEqual(result.tone,'error')
        self.assertIn('TST 被设备拒绝',result.hint)

    def test_history_manual_and_auto_trigger_states(self):
        sample=connected(can_start=False,status={'STATUS':2,'HISTORY_READY':0})
        self.assertEqual(present_status(sample,alive=True).stage,'准备前触发数据')
        sample['status']['HISTORY_READY']=1
        sample['can_force']=True
        self.assertEqual(present_status(sample,alive=True).stage,'等待手动触发')
        sample['can_force']=False;sample['active_settings']={'mode':1}
        self.assertEqual(present_status(sample,alive=True).stage,'等待阈值触发')
        sample['status']['TRIGGERED']=1
        self.assertEqual(present_status(sample,alive=True).stage,'正在采集')

    def test_pending_new_record_does_not_reuse_previous_transfer(self):
        result=present_status(connected(can_start=False,can_read=True,status={'STATUS':0x8C},
                              completed=1,received=8000000,expected=8000000),alive=True,rate=5000000)
        self.assertEqual(result.stage,'待手动读取')
        self.assertEqual(result.progress,0)
        self.assertNotIn('MB/s',result.read_detail)
        self.assertIn('保持供电',result.hint)

    def test_receiving_and_writing_are_not_archiving(self):
        result=present_status(connected(receiving=True,received=4000000,expected=8000000),alive=True,rate=2000000)
        self.assertEqual(result.progress,500)
        self.assertIn('2.00 MB/s',result.read_detail)
        result=present_status(connected(receiving=True,phase='完成写盘',received=8000000,expected=8000000),alive=True)
        self.assertEqual(result.stage,'正在写入暂存')
        self.assertNotIn('已存档',result.hint)

    def test_finished_transfer_and_disconnect_clear_live_rate(self):
        sample=connected(completed=1,received=8000000,expected=8000000)
        self.assertEqual(present_status(sample,alive=True).read,'读取完成')
        result=present_status(sample,alive=False,rate=2000000)
        self.assertEqual(result.connection,'已断开')
        self.assertEqual(result.progress,0)
        self.assertNotIn('MB/s',result.read_detail)

    def test_repeated_run_and_error_take_priority_over_ready(self):
        result=present_status(connected(repeat=True,status={'STATUS':0x2061,'GAP_LEFT_MS':200}),alive=True)
        self.assertEqual(result.stage,'等待下一组')
        self.assertIn('200 ms',result.stage_detail)
        result=present_status(connected(error='记录元数据不一致'),alive=True)
        self.assertEqual(result.tone,'error')
        self.assertNotEqual(result.stage,'可准备采集')

    def test_notice_restores_current_context_and_device_errors_win(self):
        notice=NoticeState()
        notice.set_context('请连接设备')
        notice.show('本地操作失败','error')
        self.assertEqual(notice.current(),('本地操作失败','error'))
        notice.show('指令已提交')
        self.assertEqual(notice.current(),('指令已提交','info'))
        notice.set_context('TST 被设备拒绝','error')
        self.assertEqual(notice.current(),('TST 被设备拒绝','error'))
        notice.set_context('请准备采集')
        notice.clear()
        self.assertEqual(notice.current(),('请准备采集','info'))


if __name__=='__main__':unittest.main()
