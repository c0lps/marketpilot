"""Read-only chart replay from captured inputs; no live provider fallback."""
from datetime import datetime, timezone
from .multi_timeframe import study, digest, moment, number, PAIRS, VERSION, PARAMETERS
from .mtf_backtest import READABLE_ENGINES
from .replay import bar_end


class SnapshotError(ValueError):
    pass


def replay(report, as_of=None):
    if not isinstance(report, dict) or report.get('engine') not in READABLE_ENGINES:
        raise SnapshotError('该报告的撮合版本无法识别，不能伪装为当前快照。')
    if report.get('signal_version') != VERSION or report.get('signal_parameters') != PARAMETERS:
        raise SnapshotError('报告公式版本或参数与当前图表计算器不兼容；原报告与导出保留，不回退当前行情。')
    if (report.get('base'), report.get('confirm')) not in PAIRS:
        raise SnapshotError('报告周期组合不受支持。')
    sources = report.get('source_evidence')
    if not isinstance(sources, list) or len(sources) != 2:
        raise SnapshotError('报告未保存两个周期的完整输入，无法复核原始图表。')
    for source, interval in zip(sources, (report['base'], report['confirm'])):
        if not isinstance(source, dict) or source.get('interval') != interval or not isinstance(source.get('bars'), list) or not source['bars']:
            raise SnapshotError('报告原始K线缺失或周期归属异常，不能改用当前历史数据。')
    actual_hash = digest([{k:v for k,v in s.items() if k not in ('retrieved_at','as_of','source_timestamp')} for s in sources])
    expected_signature = digest([report.get('ticker'),report['base'],report['confirm'],report['engine'],
                                 report['signal_version'],report['signal_parameters'],report.get('parameters'),actual_hash])
    if actual_hash != report.get('dataset_hash') or expected_signature != report.get('signature') or report.get('id') != 'mtf-bt-'+expected_signature[:24]:
        raise SnapshotError('报告输入或参数与保存指纹不一致，已停止快照复核；原文件不修改。')
    ceiling = report.get('as_of')
    if not number(ceiling) or ceiling < 0 or any(moment(s.get('retrieved_at')) is None for s in sources):
        raise SnapshotError('报告数据截止或抓取时点缺失，不能补造历史可用性。')
    for source in sources:
        if source.get('as_of') != ceiling or ceiling > moment(source['retrieved_at']):
            raise SnapshotError('报告的共同截止时点与保存来源不一致，已停止快照复核。')
        for row in source['bars']:
            if not isinstance(row,dict) or not number(row.get('time')) or not number(row.get('available_at')):
                raise SnapshotError('保存K线缺少原始完成时点，不能用当前口径补齐。')
            try:
                available,basis=bar_end(row['time'],source['interval'])
            except (ValueError,OverflowError,OSError):
                raise SnapshotError('保存K线时间无法解释。') from None
            if row['available_at'] != available or row.get('availability_basis') != basis:
                raise SnapshotError('保存的K线完成口径与当前实现不兼容，不能静默改写；请查看原导出。')
    if as_of is not None and (not number(as_of) or as_of < 0):
        raise SnapshotError('无效快照复核时点。')
    envelopes = [{'source':s.get('source'),'status':s.get('status'),
                  'timestamp':s.get('source_timestamp'),'retrieved_at':s['retrieved_at'],
                  'delay':s.get('delay'),'data':{'meta':{'currency':s.get('currency')},'bars':s['bars']}}
                 for s in sources]
    result = study(report['ticker'],report['base'],report['confirm'],envelopes,as_of,clock=ceiling)
    result['generated_at'] = datetime.now(timezone.utc).isoformat()
    result['snapshot'] = {'id':report['id'],'engine':report['engine'],'created_at':report.get('created_at'),
                          'as_of':ceiling,'dataset_hash':actual_hash,'verified':True,
                          'basis':'saved_inputs','external_requests':False,'llm_calls':False}
    result['limitations'] = ['仅用报告保存的完整输入复核；上方当前报价不属于快照。',
                             '不会抓取新行情、重跑成交或改写原报告；公式不兼容或指纹不一致会停止复核。',
                             *result['limitations']]
    return result
