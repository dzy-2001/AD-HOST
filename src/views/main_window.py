"""Qt widgets and presentation only; commands are handled by controllers."""
from pathlib import Path
from PyQt6.QtCore import pyqtSignal,QTimer,Qt
from PyQt6.QtWidgets import (QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QLineEdit,
                             QTabWidget,QCheckBox,QProgressBar,QTextEdit,QFileDialog,QScrollArea,QListWidget,QMessageBox,QFrame)
from .widgets.controls import button,card,spin,combo
from .widgets.calibration_controls import CalibrationControls
from .widgets.theme import icon,status_icon
from .widgets.branding import application_icon
from ..models.calibration import voltage_from_adc,current_from_adc,DEFAULT_CALIBRATION
from ..models.status import NoticeState,brief_error,present_status


class MainWindow(QMainWindow):
    connect_requested=pyqtSignal()
    disconnect_requested=pyqtSignal()
    action_requested=pyqtSignal(str)
    command_requested=pyqtSignal(str)
    plot_requested=pyqtSignal(bool)
    save_requested=pyqtSignal()
    close_requested=pyqtSignal()
    settings_changed=pyqtSignal()
    calibration_changed=pyqtSignal(object)

    def __init__(self,calibration=DEFAULT_CALIBRATION):
        super().__init__();self.allow_close=False;self.diagnostic_messages=[];self.calibration=calibration
        self.setWindowTitle('AD-HOST 0.7.5 · 采集与波形');self.setWindowIcon(application_icon())
        self.resize(1180,870);self.setMinimumSize(950,680)
        root=QWidget();self.setCentralWidget(root);layout=QVBoxLayout(root);layout.setContentsMargins(18,14,18,12)
        title=QLabel('AD-HOST  /  双通道采集');title.setProperty('cssClass','title');layout.addWidget(title)
        widget,box=card('设备连接');layout.addWidget(widget)
        row=QHBoxLayout();box.addLayout(row)
        self.host=QLineEdit('192.168.3.178');self.host.setMaximumWidth(210)
        self.port=spin(1,65535,11235)
        self.connect_button=button('连接','plug','primary');self.disconnect_button=button('断开','unlink')
        for item in (QLabel('IP 地址'),self.host,QLabel('端口'),self.port,self.connect_button,self.disconnect_button):row.addWidget(item)
        row.addStretch()
        row=QHBoxLayout();box.addLayout(row);row.addWidget(QLabel('默认存档位置'))
        self.output=QLineEdit(str(Path.home()/'Documents/AD-HOST'));row.addWidget(self.output,1)
        self.browse_button=button('选择目录','folder-open');row.addWidget(self.browse_button)
        self.browse_button.clicked.connect(self.choose_directory)
        self.connect_button.clicked.connect(self.connect_requested.emit);self.disconnect_button.clicked.connect(self.disconnect_requested.emit)
        self.status_strip=QFrame();self.status_strip.setProperty('cssClass','status-strip')
        status_row=QHBoxLayout(self.status_strip);status_row.setContentsMargins(12,6,12,6);status_row.setSpacing(24)
        self.connection_state=QLabel();self.state=QLabel();self.read_state=QLabel()
        self.connection_indicator=QLabel();self.acquisition_indicator=QLabel()
        for title,value,indicator in (('连接',self.connection_state,self.connection_indicator),
                                     ('采集',self.state,self.acquisition_indicator),
                                     ('读取',self.read_state,None)):
            group=QHBoxLayout();group.setSpacing(6)
            if indicator is not None:
                indicator.setFixedSize(14,14);indicator.setAlignment(Qt.AlignmentFlag.AlignCenter);group.addWidget(indicator)
            caption=QLabel(title+'：');caption.setProperty('cssClass','status-caption');group.addWidget(caption)
            value.setProperty('cssClass','status-value');value.setTextFormat(Qt.TextFormat.PlainText)
            value.setWordWrap(False);group.addWidget(value)
            if indicator is not None:group.addStretch()
            status_row.addLayout(group,2 if indicator is None else 1)
        self.progress=QProgressBar();self.progress.setRange(0,1000);self.progress.setValue(0)
        self.progress.setTextVisible(False);self.progress.setProperty('cssClass','status-progress')
        self.progress.setFixedHeight(6);self.progress.setMinimumWidth(180);group.addWidget(self.progress,1)
        layout.addWidget(self.status_strip)
        self.tabs=QTabWidget();layout.addWidget(self.tabs,1)
        acquire,acq=self.page('采集与触发','sliders-h',with_footer=True);records,rec=self.page('记录与波形','chart-line');diag,dia=self.page('设备诊断','stethoscope')
        self.connection_widgets=[self.host,self.port]
        self.config_widgets=[];self.actions={};self.query_buttons=[]
        widget,box=card('1  采样窗口');acq.addWidget(widget)
        grid=QGridLayout();grid.setHorizontalSpacing(24);grid.setVerticalSpacing(6);box.addLayout(grid)
        self.len_mode=combo(['按采样时间设置','按采样点数设置'])
        self.length=spin(1,200,10,' ms');self.length.setGroupSeparatorShown(True)
        self.pre=spin(0,100,30,' %')
        self.length_label=QLabel('采样时间 / 每通道')
        self.length_hint=QLabel('范围 1–200 ms')
        self.pre_hint=QLabel()
        for col,label,field,hint in (
            (0,QLabel('设置方式'),self.len_mode,QLabel('每通道')),
            (1,self.length_label,self.length,self.length_hint),
            (2,QLabel('触发前占比'),self.pre,self.pre_hint)):
            label.setProperty('cssClass','field-label');label.setBuddy(field)
            hint.setProperty('cssClass','field-hint');hint.setWordWrap(True)
            field.setMinimumWidth(190)
            grid.addWidget(label,0,col);grid.addWidget(field,1,col);grid.addWidget(hint,2,col);grid.setColumnStretch(col,1)
        row=QHBoxLayout();box.addLayout(row)
        self.rate=spin(1,100,100,' MSPS');self.rate.setMinimumWidth(140);self.rate.setMaximumWidth(180)
        self.rate.setAccessibleName('保存采样率');self.rate.setToolTip('1–100 MSPS / 通道；ADC 和触发检测保持 100 MHz')
        label=QLabel('保存采样率');label.setBuddy(self.rate);label.setProperty('cssClass','field-label')
        row.addWidget(label);row.addWidget(self.rate)
        self.rate_status=QLabel('未连接');self.rate_status.setWordWrap(True)
        self.rate_status.setProperty('cssClass','field-hint');row.addWidget(self.rate_status,1)
        self.config_widgets.extend([self.len_mode,self.length,self.pre,self.rate])
        self.estimate=QLabel();self.estimate.setWordWrap(True);self.estimate.setProperty('cssClass','summary');box.addWidget(self.estimate)
        widget,box=card('2  SMA 换算');acq.addWidget(widget)
        self.calibration_controls=CalibrationControls(calibration);box.addWidget(self.calibration_controls)
        self.calibration_controls.applied.connect(self.apply_calibration)
        widget,box=card('3  触发条件');acq.addWidget(widget)
        row=QHBoxLayout();box.addLayout(row)
        self.mode=combo(['手动触发','自动阈值触发']);self.mode.setMinimumWidth(200)
        label=QLabel('触发模式');label.setBuddy(self.mode);row.addWidget(label);row.addWidget(self.mode)
        self.mode_hint=QLabel();self.mode_hint.setWordWrap(True);self.mode_hint.setProperty('cssClass','field-hint')
        row.addSpacing(12);row.addWidget(self.mode_hint,1)
        self.threshold_settings=QWidget();box.addWidget(self.threshold_settings)
        threshold_box=QVBoxLayout(self.threshold_settings);threshold_box.setContentsMargins(0,0,0,0)
        grid=QGridLayout();grid.setHorizontalSpacing(20);grid.setVerticalSpacing(8);threshold_box.addLayout(grid)
        for col,title in enumerate(('通道','条件','阈值（ADC）','实际阈值')):
            label=QLabel(title);label.setProperty('cssClass','field-label');grid.addWidget(label,0,col)
        self.enable_v=QCheckBox('电压 · 通道 A');self.enable_v.setChecked(True)
        self.enable_i=QCheckBox('电流 · 通道 B');self.enable_i.setChecked(True)
        comparisons=['≥  大于等于','>  大于','=  等于','≤  小于等于','<  小于']
        self.vcmp=combo(comparisons);self.icmp=combo(comparisons);self.icmp.setCurrentIndex(4)
        self.vth=spin(0,4095,2048,' ADC');self.ith=spin(0,4095,2048,' ADC')
        self.vth_hint=QLabel();self.ith_hint=QLabel()
        for r,enabled,comparison,threshold,hint in ((1,self.enable_v,self.vcmp,self.vth,self.vth_hint),(2,self.enable_i,self.icmp,self.ith,self.ith_hint)):
            comparison.setMinimumWidth(165);threshold.setMinimumWidth(190)
            comparison.setAccessibleName(enabled.text()+'比较关系');threshold.setAccessibleName(enabled.text()+'触发阈值')
            hint.setProperty('cssClass','threshold-value');hint.setWordWrap(True)
            grid.addWidget(enabled,r,0);grid.addWidget(comparison,r,1);grid.addWidget(threshold,r,2);grid.addWidget(hint,r,3)
        for col in range(4):grid.setColumnStretch(col,1)
        self.config_widgets.extend([self.mode,self.enable_v,self.enable_i,self.vcmp,self.icmp,self.vth,self.ith])
        note=QLabel('任一通道满足条件即触发。')
        note.setWordWrap(True);note.setProperty('cssClass','field-hint');threshold_box.addWidget(note)
        row=QHBoxLayout();acq.addLayout(row);self.repeat=QCheckBox('重复自动记录');self.gap=spin(0,600000,1000,' ms')
        row.addWidget(self.repeat);row.addWidget(QLabel('记录间隔'));row.addWidget(self.gap);row.addStretch()
        self.config_widgets.extend([self.repeat,self.gap])
        self.repeat.setToolTip('每组完成后等待手动读取；读取成功并到达间隔后，准备下一组。')
        self.acquisition_actions=QGridLayout();self.acquisition_actions.setHorizontalSpacing(12);self.acquisition_actions.setVerticalSpacing(8)
        self.acquisition_footer.addLayout(self.acquisition_actions)
        rows=(
            [('configure','应用配置','check',None),('start','准备采集','play','success'),('force','手动触发','bolt','primary'),('read','读取设备记录','download','primary')],
            [('cancel','取消当前采集','stop','danger'),('release','丢弃设备记录','trash-alt','danger'),('stop_repeat','停止后续记录','pause','warning'),('reset','RST 复位','redo-alt','warning')],
        )
        for row,items in enumerate(rows):
            for col,(action,text,glyph,css) in enumerate(items):
                self.acquisition_actions.addWidget(self.action_button(action,text,glyph,css),row,col)
        for col in range(4):self.acquisition_actions.setColumnStretch(col,1)
        self.actions['reset'].setToolTip('强制重启控制板；读取时立即中止，未完成记录不保存。重启后重新连接。')
        self.actions['read'].setToolTip('采集完成后手动发送 GET；停止脉冲输出后再读取，采样板保持供电。')
        self.actions['stop_repeat'].setToolTip('不再准备下一组；当前采集或读取继续，设备已有记录保留。')
        acq.addStretch()
        note=QLabel('保存时自动生成 HEX 和 CSV。');note.setWordWrap(True);rec.addWidget(note)
        self.path=QLineEdit();self.path.setReadOnly(True);self.path.setPlaceholderText('尚无采集记录');rec.addWidget(self.path)
        self.record_list=QListWidget();self.record_list.setMinimumHeight(110);rec.addWidget(self.record_list)
        row=QHBoxLayout();rec.addLayout(row)
        self.latest_button=button('查看选中记录','history');row.addWidget(self.latest_button)
        self.plot_button=button('选择 HEX / 波形查看','chart-line','primary');row.addWidget(self.plot_button)
        self.save_record_button=button('保存选中记录','save','success');row.addWidget(self.save_record_button);row.addStretch()
        self.save_record_button.clicked.connect(self.save_requested.emit)
        self.plot_button.clicked.connect(lambda:self.plot_requested.emit(False));self.latest_button.clicked.connect(lambda:self.plot_requested.emit(True))
        rec.addWidget(QLabel('电压 V · 电流 A · 保留原始计数'));rec.addStretch()
        widget,box=card('连接参数');dia.addWidget(widget);row=QHBoxLayout();box.addLayout(row)
        self.buffer=combo(['16','64','256']);self.buffer.setCurrentText('64');self.timeout=spin(1,600,30,' s')
        row.addWidget(QLabel('写盘缓冲 MiB'));row.addWidget(self.buffer);row.addWidget(QLabel('无进度超时'));row.addWidget(self.timeout);row.addStretch()
        self.connection_widgets.extend([self.buffer,self.timeout])
        row=QHBoxLayout();dia.addLayout(row)
        for name in ('VER','FST','TST','FREG','CLEAR_EVENTS','FINIT'):
            b=button(name,'terminal');row.addWidget(b);self.query_buttons.append(b);b.clicked.connect(lambda checked=False,n=name:self.command_requested.emit(n))
        row=QHBoxLayout();dia.addLayout(row);self.command=QLineEdit('TST');row.addWidget(self.command,1)
        self.send_button=button('发送指令','paper-plane','primary');row.addWidget(self.send_button)
        self.send_button.clicked.connect(lambda:self.command_requested.emit(self.command.text()));self.command.returnPressed.connect(lambda:self.command_requested.emit(self.command.text()))
        self.log=QTextEdit();self.log.setReadOnly(True);dia.addWidget(self.log,1)
        self.log.setToolTip('底部自动更新；向上查看或选中文本时暂停，回到底部并取消选择后继续。')
        notice_row=QHBoxLayout();notice_row.setContentsMargins(2,3,2,0)
        caption=QLabel('提示');caption.setProperty('cssClass','status-caption');notice_row.addWidget(caption)
        self.notice=QLabel();self.notice.setWordWrap(True);self.notice.setTextFormat(Qt.TextFormat.PlainText)
        self.notice.setMinimumWidth(0);notice_row.addWidget(self.notice,1);layout.addLayout(notice_row)
        self.notice_state=NoticeState();self.notice_timer=QTimer(self);self.notice_timer.setSingleShot(True)
        self.notice_timer.timeout.connect(self.clear_notice)
        self.update_status(present_status(None,alive=False))
        self.len_mode.currentIndexChanged.connect(self.update_length_limit)
        for w in self.config_widgets:
            signal=getattr(w,'valueChanged',None) or getattr(w,'currentIndexChanged',None) or getattr(w,'toggled',None)
            signal.connect(lambda *args:self.settings_changed.emit())
        self.pre.valueChanged.connect(self.update_setting_hints)
        self.mode.currentIndexChanged.connect(self.update_setting_hints)
        self.vth.valueChanged.connect(self.update_setting_hints)
        self.ith.valueChanged.connect(self.update_setting_hints)
        self.update_setting_hints();self.update_length_limit(0)
        self.set_idle()

    def page(self,title,glyph,with_footer=False):
        content=QWidget();layout=QVBoxLayout(content);layout.setContentsMargins(14,14,14,14);layout.setSpacing(12)
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setFrameShape(QScrollArea.Shape.NoFrame);scroll.setWidget(content)
        if with_footer:
            page=QWidget();outer=QVBoxLayout(page);outer.setContentsMargins(0,0,0,0);outer.setSpacing(0)
            outer.addWidget(scroll,1)
            footer=QWidget();self.acquisition_footer=QVBoxLayout(footer);self.acquisition_footer.setContentsMargins(14,8,14,10)
            outer.addWidget(footer);self.tabs.addTab(page,icon(glyph),title)
        else:self.tabs.addTab(scroll,icon(glyph),title)
        return content,layout

    def action_button(self,action,text,glyph,css=None):
        b=button(text,glyph,css);self.actions[action]=b;b.clicked.connect(lambda:self.action_requested.emit(action));return b

    def choose_directory(self):
        path=QFileDialog.getExistingDirectory(self,'选择保存目录',self.output.text())
        if path:self.output.setText(path)

    def update_length_limit(self,index):
        self.length_label.setText('采样时间 / 每通道' if index==0 else '采样点数 / 每通道')
        self.length.setSuffix(' ms' if index==0 else ' 点')
        self.length.setAccessibleName(self.length_label.text())
        self.length_hint.setText('范围 1–200 ms' if index==0 else '范围 1–20,000,000 点')
        self.length.setMaximum(200 if index==0 else 20_000_000)

    def apply_calibration(self,calibration):
        self.calibration=calibration;self.update_setting_hints();self.calibration_changed.emit(calibration)

    def update_setting_hints(self,*args):
        self.pre_hint.setText(f'触发后占比：{100-self.pre.value()}%')
        self.threshold_settings.setVisible(self.mode.currentIndex()!=0)
        self.mode_hint.setText('准备后点击“手动触发”。' if self.mode.currentIndex()==0
                               else '等待阈值条件。')
        self.vth_hint.setText(f'{voltage_from_adc(self.vth.value(),self.calibration):+,.3f} V')
        self.ith_hint.setText(f'{current_from_adc(self.ith.value(),self.calibration):+,.3f} A')

    def values(self):
        return dict(len_mode=self.len_mode.currentIndex(),length=self.length.value(),pre=self.pre.value(),mode=self.mode.currentIndex(),
                    vth=self.vth.value(),vcmp=self.vcmp.currentIndex(),ith=self.ith.value(),icmp=self.icmp.currentIndex(),
                    enable=int(self.enable_v.isChecked())+2*int(self.enable_i.isChecked()),gap_ms=self.gap.value(),rate_msps=self.rate.value())

    def set_idle(self):
        self.disconnect_button.setEnabled(False);self.latest_button.setEnabled(False);self.save_record_button.setEnabled(False)
        for w in list(self.actions.values())+self.query_buttons+[self.send_button]:w.setEnabled(False)

    def confirm_archive_directory(self):
        return QFileDialog.getExistingDirectory(self,'确认存档位置（保存后建立时间命名的子目录）',self.output.text(),
                                               QFileDialog.Option.ShowDirsOnly)

    def confirm_discard(self,count):
        answer=QMessageBox.warning(self,'尚有未保存的波形',f'还有 {count} 条记录未保存，或采集仍在进行。关闭后将清理暂存数据。',
                                   QMessageBox.StandardButton.Discard|QMessageBox.StandardButton.Cancel,
                                   QMessageBox.StandardButton.Cancel)
        return answer==QMessageBox.StandardButton.Discard

    def update_status(self,status):
        self.connection_state.setText(status.connection);self.state.setText(status.stage)
        self.state.setToolTip(status.stage_detail)
        self.read_state.setText(status.read+(' · '+status.speed if status.speed else ''))
        self.read_state.setToolTip(status.read_detail);self.progress.setToolTip(status.read_detail)
        self.progress.setValue(status.progress)
        meanings={'gray':'未连接或等待确认','green':'正常','red':'异常'}
        for indicator,color,text in ((self.connection_indicator,status.connection_color,'连接：'+status.connection),
                                     (self.acquisition_indicator,status.stage_color,'采集：'+status.stage)):
            if indicator.property('statusColor')!=color:
                indicator.setProperty('statusColor',color);indicator.setPixmap(status_icon(color).pixmap(12,12))
            indicator.setToolTip(text+' · '+meanings[color]);indicator.setAccessibleName(text)
        self.notice_state.set_context(status.hint,status.tone);self.render_notice()

    def render_notice(self):
        text,tone=self.notice_state.current();css='error' if tone=='error' else ''
        self.notice.setText(text);self.notice.setToolTip(text)
        if self.notice.property('cssClass')!=css:
            self.notice.setProperty('cssClass',css)
            self.notice.style().unpolish(self.notice);self.notice.style().polish(self.notice)

    def clear_notice(self):
        self.notice_timer.stop();self.notice_state.clear();self.render_notice()

    def show_notice(self,message,timeout_ms=5000):
        self.notice_timer.stop();self.notice_state.show(message);self.render_notice()
        if timeout_ms:self.notice_timer.start(timeout_ms)

    def log_error(self,message):
        self.diagnostic_messages.append(str(message));self.diagnostic_messages=self.diagnostic_messages[-100:]

    def update_diagnostics(self,text):
        vertical=self.log.verticalScrollBar();horizontal=self.log.horizontalScrollBar()
        # Freeze the actual document while it is being read/copied. Keeping only
        # numeric cursor offsets would select unrelated text when the snapshot
        # above the events changes. The controller retries the latest snapshot.
        if self.log.textCursor().hasSelection() or vertical.value()<vertical.maximum()-2:
            return False
        x=horizontal.value();self.log.setPlainText(text)
        vertical.setValue(vertical.maximum());horizontal.setValue(x)
        return True

    def show_error(self,message):
        self.log_error(message);self.notice_timer.stop()
        self.notice_state.show(brief_error(message),'error');self.render_notice()

    def closeEvent(self,event):
        if self.allow_close:event.accept()
        else:event.ignore();self.close_requested.emit()
