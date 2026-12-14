"""User-facing state derived from a single session snapshot; no Qt dependency."""
from dataclasses import dataclass
from .v26_protocol import ERROR_MASK


@dataclass
class StatusPresentation:
    connection: str = '未连接'
    stage: str = '未开始'
    stage_detail: str = '连接后设置采集参数'
    read: str = '尚未读取'
    read_detail: str = '采集完成后手动读取'
    progress: int = 0
    hint: str = '请输入设备地址并连接，或打开已有波形。'
    tone: str = 'info'
    connection_color: str = 'gray'
    stage_color: str = 'gray'
    speed: str = ''


def brief_error(message):
    text=str(message).replace('\n',' ')
    summary=text.split('；')[0][:65]
    return summary+' · 详见设备诊断'


def present_status(snapshot, *, alive, rate=0, disconnecting=False):
    result=StatusPresentation()
    if not snapshot:return result
    s=snapshot;state=s.get('state');st=s.get('status',{})
    if disconnecting and alive:
        result.connection='正在断开';result.stage='正在停止'
        result.stage_detail='等待接收线程退出';result.hint='正在断开连接，请稍候。'
        return result
    reset=s.get('reset_state','')
    if state!='failed' and (reset in ('sent','acknowledged','unconfirmed') or reset=='sending' and alive):
        result.connection='正在复位' if alive else '待重新连接'
        result.stage='已停止';result.stage_detail='设备重启后重新连接'
        result.read='未在读取';result.read_detail='已接收的本地记录保留'
        prefix='正在发送 RST' if reset=='sending' else '设备已确认 RST' if reset=='acknowledged' else 'RST 已发送'
        result.hint=prefix+'；请等待控制板重启后重新连接。'
        return result
    if not alive or state in ('failed','finished'):
        result.connection='连接失败' if state=='failed' else '已断开'
        result.connection_color='red' if state=='failed' or s.get('error') else 'gray'
        result.stage='已停止';result.stage_detail='设备状态需重新连接确认'
        result.read='未在读取';result.read_detail='本地波形仍可查看与保存'
        result.hint='已断开连接；可重新连接，或查看和保存本地波形。'
        if s.get('error'):
            result.hint=brief_error(s['error']);result.tone='error'
        return result
    if state in ('new','connecting'):
        result.connection='正在连接';result.stage='正在核对设备'
        result.stage_detail='读取版本与采集状态';result.hint='正在连接并读取设备状态，请稍候。'
        return result
    result.connection='已连接';result.connection_color='green'
    error=(s.get('error') if reset=='rejected' else '') or s.get('status_error') or s.get('error')
    if error or st.get('STATUS',0)&ERROR_MASK:
        result.stage='复位被拒绝' if reset=='rejected' else '状态不可用' if s.get('status_error') else '需要处理'
        result.stage_detail='请查看设备诊断';result.hint=brief_error(error or '设备报告异常')
        result.tone='error';result.stage_color='red';return result
    result.stage_color='green'
    if s.get('receiving'):
        result.stage='正在写入暂存' if s.get('phase')=='完成写盘' else '正在读取波形'
        result.stage_detail='读取期间暂停状态查询'
        expected=s.get('expected',0);received=s.get('received',0)
        result.progress=min(1000,max(0,int(received/max(1,expected)*1000)))
        result.read=f'{result.progress/10:.1f}%'
        result.speed=f'{max(0,rate)/1e6:.2f} MB/s'
        result.read_detail=f'{received/1e6:.2f} / {expected/1e6:.2f} MB · {result.speed}'
        result.hint='波形正在写入本机暂存；读取完成后可查看并选择保存。'
        return result
    if s.get('busy'):
        result.stage='正在执行操作';result.stage_detail='等待设备回复'
        result.hint='正在执行操作，请稍候。';return result
    status=st.get('STATUS',0)
    if status&4 or s.get('can_read'):
        result.stage='待手动读取';result.stage_detail='记录保留在设备中'
        result.read='等待读取';result.read_detail='点击“读取设备记录”'
        result.hint='停止脉冲输出后点击“读取设备记录”；采样板保持供电。'
        if not s.get('can_read'):
            result.stage_color='red'
            result.stage='记录待处理';result.stage_detail='当前记录尚不可读取'
            result.hint='请查看设备诊断，确认记录状态后读取或丢弃。'
        return result
    if status&2:
        if st.get('TRIGGERED'):
            result.stage='正在采集';result.stage_detail='触发后数据写入设备'
            result.hint='正在完成本次采集，完成后可手动读取。'
        elif not st.get('HISTORY_READY'):
            result.stage='准备前触发数据';result.stage_detail='积累触发前采样点'
            result.hint='正在建立前触发记录，请稍候。'
        elif s.get('can_force'):
            result.stage='等待手动触发';result.stage_detail='前触发数据已就绪'
            result.hint='点击“手动触发”完成本次采集。'
        elif (s.get('active_settings') or {}).get('mode')==1:
            result.stage='等待阈值触发';result.stage_detail='任一启用通道满足条件即触发'
            result.hint='等待信号满足触发条件；可取消当前采集。'
        else:
            result.stage_color='gray'
            result.stage='设备正在等待触发';result.stage_detail='本次采集配置尚未确认'
            result.hint='设备已有采集任务，请在诊断页核对状态。'
        return result
    if s.get('repeat'):
        result.stage='等待下一组';result.stage_detail=f"剩余间隔 {st.get('GAP_LEFT_MS','—')} ms"
        result.hint='间隔结束后准备下一组；点击“停止后续记录”可结束重复采集。'
    elif s.get('can_start'):
        result.stage='可准备采集';result.stage_detail='设置参数后点击“准备采集”'
        result.hint='确认采样与触发设置后，点击“准备采集”。'
    else:
        result.stage_color='gray'
        result.stage='设备未就绪';result.stage_detail='请查看设备诊断'
        result.hint='设备尚不可采集，请在诊断页核对状态。'
    if s.get('completed') and s.get('expected') and s.get('received',0)>=s['expected']:
        result.read='读取完成';result.progress=1000
        result.read_detail=f"上次读取 {s['received']/1e6:.2f} MB · 本会话 {s['completed']} 条"
    return result


class NoticeState:
    """Device errors outrank transient results; clearing restores the latest context."""
    def __init__(self):
        self.context=(StatusPresentation().hint,'info')
        self.message=None

    def set_context(self,text,tone='info'):
        self.context=(text,tone)

    def show(self,text,tone='info'):
        self.message=(str(text),tone)

    def clear(self):
        self.message=None

    def current(self):
        return self.context if self.context[1]=='error' else (self.message or self.context)
