"""ADC ±1 V, amplifier attenuation 6; user-selectable SMA probe factors."""
from dataclasses import dataclass
import math


CALIBRATION = dict(adc_bits=12,adc_levels=4096,adc_min_v=-1,adc_span_v=2,
                   amplifier_attenuation=6,voltage_probe_attenuation=5000,current_probe_a_per_v=40)


@dataclass(frozen=True)
class ProbeCalibration:
    voltage_multiplier: float = 5000.0
    current_multiplier: float = 40.0

    def __post_init__(self):
        for value in (self.voltage_multiplier,self.current_multiplier):
            if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not .001<=value<=1e9:
                raise ValueError('倍率必须为 0.001–1,000,000,000 的有限正数')

    def to_dict(self):
        return dict(CALIBRATION,voltage_probe_attenuation=self.voltage_multiplier,
                    current_probe_a_per_v=self.current_multiplier)

    @classmethod
    def from_dict(cls,data):
        if not isinstance(data,dict):raise ValueError('换算参数必须为对象')
        return cls(data.get('voltage_probe_attenuation',5000),data.get('current_probe_a_per_v',40))


DEFAULT_CALIBRATION=ProbeCalibration()


def sma_voltage(raw):
    return (raw*(2.0/4096.0)-1.0)*6.0


def voltage_from_adc(raw,calibration=DEFAULT_CALIBRATION):
    return sma_voltage(raw)*calibration.voltage_multiplier


def current_from_adc(raw,calibration=DEFAULT_CALIBRATION):
    return sma_voltage(raw)*calibration.current_multiplier
