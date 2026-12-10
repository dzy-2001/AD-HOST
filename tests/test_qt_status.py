import os
import sys
os.environ.setdefault('QT_QPA_PLATFORM','windows' if sys.platform=='win32' else 'offscreen')
import time
import unittest
from pathlib import Path
from src.app import create_application
from src.models.status import present_status


class QtStatusTests(unittest.TestCase):
    def setUp(self):
        self.app,self.window,self.controller=create_application()
        self.app.setQuitOnLastWindowClosed(False);self.controller.timer.stop()
        self.window.show();self.app.processEvents()

    def tearDown(self):
        self.controller.close();self.app.processEvents()

    def test_offline_status_and_minimum_window_layout(self):
        w=self.window;self.controller.refresh()
        self.assertEqual(w.connection_state.text(),'未连接')
        self.assertEqual(w.state.text(),'未开始')
        self.assertNotIn('就绪',w.notice.text())
        self.assertEqual(w.connection_indicator.property('statusColor'),'gray')
        self.assertEqual(w.acquisition_indicator.property('statusColor'),'gray')
        self.assertFalse(w.connection_indicator.pixmap().isNull())
        self.assertFalse(hasattr(w,'metrics'));self.assertFalse(hasattr(w,'trigger'))
        w.resize(950,680);self.app.processEvents()
        for item in [w.status_strip,w.notice,*w.actions.values()]:
            self.assertTrue(w.centralWidget().rect().contains(item.mapTo(w.centralWidget(),item.rect().center())))
        for item in (w.connection_state,w.state,w.read_state):
            self.assertGreaterEqual(item.width(),item.fontMetrics().horizontalAdvance(item.text()))
        self.assertLessEqual(w.status_strip.height(),40)
        centers=[label.mapTo(w.status_strip,label.rect().center()).y() for label in (w.connection_state,w.state,w.read_state)]
        self.assertLessEqual(max(centers)-min(centers),1)
        w.tabs.setCurrentIndex(1);self.app.processEvents()
        self.assertLess(w.latest_button.x(),w.plot_button.x())
        self.assertLess(w.plot_button.x(),w.save_record_button.x())
        for page in range(3):
            w.tabs.setCurrentIndex(page);self.app.processEvents()
            self.assertTrue(w.status_strip.isVisible())
        w.tabs.setCurrentIndex(0)
        screenshots=os.environ.get('AD_HOST_SCREENSHOTS')
        if screenshots:
            Path(screenshots).mkdir(parents=True,exist_ok=True)
            w.grab().save(str(Path(screenshots)/'status-offline-small.png'))

    def test_transient_result_restores_latest_context(self):
        w=self.window;w.show_notice('已存档',timeout_ms=30)
        w.update_status(present_status({'state':'connected','can_start':True,'status':{}},alive=True))
        self.assertEqual(w.notice.text(),'已存档')
        end=time.monotonic()+2
        while w.notice_timer.isActive():
            self.assertLess(time.monotonic(),end);self.app.processEvents();time.sleep(.005)
        self.assertIn('准备采集',w.notice.text())
        self.assertNotEqual(w.notice.property('cssClass'),'error')

    def test_success_clears_error_color_and_device_error_has_priority(self):
        w=self.window;w.show_error('存档失败');self.assertEqual(w.notice.property('cssClass'),'error')
        w.show_notice('已存档');self.assertNotEqual(w.notice.property('cssClass'),'error')
        w.update_status(present_status({'state':'connected','status_error':'TST 被设备拒绝'},alive=True))
        self.assertEqual(w.connection_indicator.property('statusColor'),'green')
        self.assertEqual(w.acquisition_indicator.property('statusColor'),'red')
        w.show_notice('指令已提交')
        self.assertIn('TST 被设备拒绝',w.notice.text())
        w.update_status(present_status({'state':'connected','can_start':True,'status':{}},alive=True))
        w.clear_notice();self.assertNotEqual(w.notice.property('cssClass'),'error')


if __name__=='__main__':unittest.main()
