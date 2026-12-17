"""Reusable probe-factor inputs; appearance comes from the common styles."""
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QWidget,QHBoxLayout,QLabel,QDoubleSpinBox
from .controls import button
from ...models.calibration import ProbeCalibration,DEFAULT_CALIBRATION


class CalibrationControls(QWidget):
    applied=pyqtSignal(object)

    def __init__(self,calibration=DEFAULT_CALIBRATION,parent=None):
        super().__init__(parent)
        row=QHBoxLayout(self);row.setContentsMargins(0,0,0,0);row.setSpacing(10)
        self.voltage=QDoubleSpinBox();self.current=QDoubleSpinBox()
        for label,field,suffix in [('电压倍率',self.voltage,' ×'),('电流系数',self.current,' A/V')]:
            field.setDecimals(3);field.setRange(.001,1e9);field.setKeyboardTracking(False)
            field.setMinimumWidth(175);field.setMaximumWidth(220);field.setSuffix(suffix);field.setAccessibleName(label)
            caption=QLabel(label);caption.setBuddy(field);row.addWidget(caption);row.addWidget(field)
        self.apply_button=button('应用倍率','check','primary');row.addWidget(self.apply_button);row.addStretch()
        self.set_calibration(calibration)
        self.apply_button.clicked.connect(lambda:self.applied.emit(self.value()))
        self.setToolTip('SMA 电压乘以对应系数；运放缩小 6 倍的补偿由软件固定处理。')

    def value(self):return ProbeCalibration(self.voltage.value(),self.current.value())

    def set_calibration(self,calibration):
        self.voltage.setValue(calibration.voltage_multiplier);self.current.setValue(calibration.current_multiplier)
