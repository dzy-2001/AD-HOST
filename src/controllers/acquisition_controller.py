"""Connect view intents to the existing serial acquisition model."""
import json
import time
import tempfile
from pathlib import Path
from PyQt6.QtCore import QObject,QTimer
from ..models.core import CaptureConfig,RateMeter
from ..models.v26_protocol import AcquisitionSettings
from ..models.v26_session import V26Session
from ..models.archives import ArchiveJob
from ..models.status import present_status


class AcquisitionController(QObject):
    def __init__(self,view,preferences=None):
        super().__init__(view);self.view=view;self.session=None;self.waveforms=[];self.closing=False
        self.calibration=view.calibration;self.preferences=preferences
        view.calibration_changed.connect(self.set_calibration)
        self.meter=None;self.last_sample=0;self.last_log='';self.last_error='';self.rate=0
        self.cache=tempfile.TemporaryDirectory(prefix='AD-HOST-');self.records={};self.archive_job=None
        self.cleanup_done=False;self.disconnecting=False
        view.connect_requested.connect(self.connect_device);view.disconnect_requested.connect(self.disconnect)
        view.action_requested.connect(self.action);view.command_requested.connect(self.send_command)
        view.plot_requested.connect(self.open_plot);view.close_requested.connect(self.request_close)
        view.save_requested.connect(self.save_record);view.record_list.currentRowChanged.connect(self.update_selected_record)
        view.settings_changed.connect(self.estimate)
        self.timer=QTimer(self);self.timer.timeout.connect(self.refresh);self.timer.start(100);self.estimate()

    def set_calibration(self,calibration):
        self.calibration=calibration
        if self.preferences is not None:
            self.preferences.setValue('probe/voltage',calibration.voltage_multiplier)
            self.preferences.setValue('probe/current',calibration.current_multiplier);self.preferences.sync()
        if self.session:self.session.set_calibration(calibration)
        for wave in self.waveforms:
            if not wave.closed:wave.set_calibration(calibration,update_default=True)
        self.view.show_notice('倍率已应用')

    def estimate(self):
        try:
            config=AcquisitionSettings(**self.view.values());n=config.samples;p=config.pre_samples
            self.view.estimate.setText(f'<b>{n:,}</b> 点 / 通道 · <b>{n/(config.rate_msps*1000):.6f}</b> ms<br>触发前 {p:,} 点 · 触发后 {n-p:,} 点')
        except ValueError as exc:self.view.estimate.setText(str(exc))

    def connect_device(self):
        if self.closing or self.session and not self.session.wait(0):return
        v=self.view
        try:
            config=CaptureConfig(v.host.text().strip(),v.port.value(),Path(self.cache.name),queue_chunks=int(v.buffer.currentText()))
            self.collect_records()
            self.session=V26Session(config,progress_timeout=v.timeout.value(),calibration=self.calibration);self.disconnecting=False
            v.clear_notice();self.session.start()
            self.meter=RateMeter(time.monotonic());self.last_sample=0;self.rate=0;self.last_error='';self.refresh()
        except (ValueError,OSError) as exc:v.show_error(exc)

    def disconnect(self):
        if self.session:
            self.disconnecting=True;self.session.stop();self.view.clear_notice();self.refresh()

    def action(self,name):
        try:
            if self.session is None or self.closing:raise ValueError('请先连接设备')
            config=AcquisitionSettings(**self.view.values()) if name in ('configure','start') else None
            self.session.submit(name,config,repeat=self.view.repeat.isChecked() if name=='start' else False)
            self.view.clear_notice();self.refresh()
        except (ValueError,RuntimeError) as exc:self.view.show_error(exc)

    def send_command(self,text):
        try:
            if self.session is None or self.closing:raise ValueError('请先连接设备')
            self.session.submit_command(text)
            self.view.show_notice('指令已提交');self.last_error='';self.refresh()
        except (ValueError,RuntimeError) as exc:self.view.show_error(exc)

    def open_plot(self,latest=False):
        if self.closing:return
        from ..views.waveform_window import WaveformWindow
        from .waveform_controller import WaveformController
        active=next((w for w in self.waveforms if not w.closed),None)
        if active is None:
            active=WaveformController(WaveformWindow(self.view),calibration=self.calibration);self.waveforms.append(active)
        active.view.show();active.view.raise_();active.view.activateWindow()
        record=self.selected_record();path=(record['archive'] or record['source']) if latest and record else ''
        if path:active.load_path(path)

    def collect_records(self,snapshot=None):
        if not self.session:return
        snapshot=self.session.snapshot() if snapshot is None else snapshot
        for path in snapshot['records']:
            if path not in self.records:
                self.records[path]=dict(source=path,archive='',csv='')
                self.view.record_list.addItem(f'记录 {len(self.records)} · '+Path(path).stem+' · 待保存')
                self.view.record_list.setCurrentRow(self.view.record_list.count()-1)

    def selected_record(self):
        row=self.view.record_list.currentRow()
        return list(self.records.values())[row] if 0<=row<len(self.records) else None

    def update_selected_record(self,*args):
        record=self.selected_record()
        self.view.latest_button.setEnabled(record is not None)
        self.view.save_record_button.setEnabled(record is not None and not record.get('csv') and self.archive_job is None)
        self.view.save_record_button.setText('补存 CSV' if record and record['archive'] and not record.get('csv') else '保存选中记录')
        self.view.path.setText((record['archive'] or '暂存（尚未存档）：'+Path(record['source']).name) if record else '')

    def save_record(self):
        record=self.selected_record()
        if self.closing or self.archive_job or not record or record.get('csv'):return
        if record['archive']:
            saved=Path(record['archive'])
            self.archive_job=ArchiveJob(record['source'],saved.parent.parent,archive_path=saved)
            self.archive_job.start();self.view.show_notice('正在补存 CSV…',timeout_ms=0);self.update_selected_record();return
        # Snapshot selection before the modal dialog: new captures may arrive meanwhile.
        source=record['source'];parent=self.view.confirm_archive_directory()
        if not parent or self.closing:return
        if Path(parent).resolve().is_relative_to(Path(self.cache.name).resolve()):
            self.view.show_error('请选择软件临时目录以外的存档位置，避免退出时清理存档。');return
        self.view.output.setText(parent)
        calibration=self.calibration
        for wave in self.waveforms:
            if not wave.closed and wave.recording is not None and wave.recording.path.resolve()==Path(source).resolve():
                calibration=wave.recording.calibration;break
        self.archive_job=ArchiveJob(source,parent,calibration=calibration);self.archive_job.start()
        self.view.show_notice('正在保存 HEX 和 CSV…',timeout_ms=0);self.update_selected_record()

    def poll_archive(self):
        job=self.archive_job
        if job is None:return
        if not job.done.is_set():
            done,total=job.progress
            self.view.show_notice(job.phase+(f' · {done/total:.0%}' if total else '…'),timeout_ms=0);return
        job.thread.join();self.archive_job=None
        if job.error:self.view.show_error('存档失败，暂存记录仍可重试：'+job.error)
        else:
            record=self.records[str(job.source)];record['archive']=str(job.path)
            record['csv']=str(job.csv_path) if job.csv_path is not None else ''
            row=list(self.records).index(str(job.source))
            state='HEX 已保存 · CSV 待补存' if job.csv_error else 'HEX + CSV 已保存'
            self.view.record_list.item(row).setText(f'记录 {row+1} · '+job.path.parent.name+' · '+state)
            if job.csv_error:self.view.show_error('CSV 生成失败，HEX 已保留。可点击“补存 CSV”重试；'+job.csv_error)
            else:self.view.show_notice('HEX 和 CSV 已保存')
        self.update_selected_record()

    def request_close(self):
        snap=self.session.snapshot() if self.session else {}
        self.collect_records(snap);self.poll_archive()
        pending=sum(not r['archive'] for r in self.records.values())
        active=bool(snap.get('receiving') or snap.get('busy') or snap.get('repeat') or snap.get('status',{}).get('PENDING',0) or snap.get('status',{}).get('STATUS',0)&2)
        if (pending or active) and not self.view.confirm_discard(pending):return
        self.close()

    def refresh(self):
        v=self.view;alive=self.session is not None and not self.session.wait(0)
        self.collect_records();self.poll_archive();self.update_selected_record()
        for waveform in self.waveforms[:]:
            if waveform.closed and waveform.finished:
                self.waveforms.remove(waveform);waveform.view.deleteLater()
        if self.closing:
            if not alive and all(w.finished for w in self.waveforms) and self.archive_job is None:
                if not self.cleanup_done:
                    try:self.cache.cleanup();self.cleanup_done=True
                    except OSError as exc:
                        v.show_error('暂存目录清理失败：'+str(exc));self.timer.stop();v.allow_close=True;QTimer.singleShot(0,v.close);return
                self.timer.stop();v.allow_close=True;QTimer.singleShot(0,v.close)
            return
        v.connect_button.setEnabled(not alive);v.disconnect_button.setEnabled(alive)
        for w in v.connection_widgets:w.setEnabled(not alive)
        if not self.session:
            v.update_status(present_status(None,alive=False))
            text=json.dumps(dict(calibration=self.calibration.to_dict(),waveform=[w.diagnostics for w in self.waveforms if not w.closed],messages=v.diagnostic_messages),ensure_ascii=False,indent=2)
            if text!=self.last_log and v.update_diagnostics(text):self.last_log=text
            return
        s=self.session.snapshot()
        if s['state']=='connecting':
            v.rate_status.setText('读取中…')
        elif s.get('status_error'):
            v.rate_status.setText('状态不可用 · 查看诊断')
        elif s['state']!='connected':
            v.rate_status.setText('已断开')
        elif 'CFG_RATE_MSPS' in s['status']:
            v.rate_status.setText(f"设置 {s['status']['CFG_RATE_MSPS']} · 本次 {s['status'].get('ACTIVE_RATE_MSPS','—')} MSPS")
        else:v.rate_status.setText('未返回采样率 · 默认 100 MSPS')
        for action,key in (('configure','can_start'),('start','can_start'),('force','can_force'),('cancel','can_cancel'),('read','can_read'),('release','can_release'),('reset','can_reset')):
            v.actions[action].setEnabled(alive and not self.disconnecting and bool(s[key]))
        v.actions['stop_repeat'].setEnabled(alive and not self.disconnecting and s['repeat'])
        for w in v.config_widgets:w.setEnabled(not alive or bool(s['can_start']))
        query=alive and not self.disconnecting and s['state']=='connected' and not s['busy'] and not s['receiving']
        for w in v.query_buttons+[v.send_button]:w.setEnabled(query)
        now=time.monotonic()
        if now-self.last_sample>=1:
            self.rate=self.meter.sample(now,s['rx_bytes'])['instant'] if self.meter else 0;self.last_sample=now
        presentation=present_status(s,alive=alive,rate=self.rate,disconnecting=self.disconnecting)
        v.update_status(presentation)
        endpoint=f'{self.session.config.host}:{self.session.config.port}'
        v.connection_state.setToolTip('TCP · '+endpoint)
        if s['error'] and s['error']!=self.last_error:v.log_error(s['error'])
        self.last_error=s['error']
        diagnostics=dict(device=s['diagnostics'],status=s['status'],calibration=self.calibration.to_dict(),
                         transfer={k:s[k] for k in ('expected','received','written','pending','buffer_bytes','completed')},
                         waveform=[w.diagnostics for w in self.waveforms if not w.closed],messages=v.diagnostic_messages)
        text=json.dumps(diagnostics,ensure_ascii=False,indent=2)+'\n\n'+'\n'.join(e['time']+' '+e['message'] for e in self.session.events()[-40:])
        if text!=self.last_log and v.update_diagnostics(text):self.last_log=text

    def close(self):
        if self.closing:return
        self.closing=True;self.view.centralWidget().setEnabled(False)
        self.disconnect()
        self.view.notice_state.set_context('正在停止接收并关闭数据文件…');self.view.clear_notice()
        for waveform in self.waveforms:waveform.close()
        self.refresh()
