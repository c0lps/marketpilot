"""Macro transmission-channel candidates for headlines.

`macro_channel` answers one narrow question: does this headline contain an
explicit economic transmission channel (rates, inflation data, trade policy,
energy/shipping supply, systemic finance, major cross-border conflict)?
A channel is a *rule candidate* only: it is not fact verification and it never
proves that any company is directly exposed. The helper is pure: no service,
config, cache or model access, and non-string input returns None.
"""
import re

_FLAGS = re.IGNORECASE | re.VERBOSE

# Order matters: the first matching channel is reported.
_CHANNELS = (
    ('货币政策', re.compile(r'''
        \b(?:fed|fomc|federal\ reserve|central\ banks?|ecb|boe|boj|bank\ of\ england|bank\ of\ japan|european\ central\ bank)\b [^.]{0,80}
        (?: interest[- ]rates?
          | (?:rate|rates)[- ](?:cut|cuts|hike|hikes|decision|statement|hold|path)
          | rate\ (?:cut|cuts|hike|hikes|decision|statement|hold)
          | (?:cuts?|raises?|holds?|hikes?)\ (?:interest\ )?rates?
          | monetary\ policy | basis\ points? | policy\ rate )
        | \bfomc\b [^.]{0,60} \b(?:statement|minutes|decision|meeting|implementation)\b
        | \b(?:statement|minutes|decision|meeting)\b [^.]{0,60} \bfederal\ open\ market\ committee\b
        | \bfederal\ open\ market\ committee\b [^.]{0,60} \b(?:statement|minutes|decision|meeting)\b
        | (?:美联储|联邦储备|联邦公开市场委员会) [^。]{0,60}
          (?:降息|加息|利率|货币政策|基点|议息)
    ''', _FLAGS)),
    ('通胀数据', re.compile(r'''
        \b(?:cpi|pce)\b | consumer\ price\ index | producer\ price\ index
        | \binflation\s+(?:report|data|rate|rates|rises?|rose|fell|falls?|accelerat\w*|eases?|surges?|jumps?|climbs?|slows?|cools?|outlook)\b
        | \binflation\b [^.]{0,40} \b(?:report|data|forecast|surprise)\b
        | (?:通胀|通货膨胀|消费者物价指数|生产者物价指数)
    ''', _FLAGS)),
    ('就业数据', re.compile(r'''
        \bnonfarm\ payrolls?\b
        | \b(?:unemployment\ (?:rate|rates|data|figures|report|claims)|jobless\ claims|jobs\ report|employment\ (?:data|report|figures|situation))\b
        | \bpayrolls?\b (?!\s*(?:software|system|systems|processing|company|provider|services|designer))
          [^.]{0,40} \b(?:rise|rises|rose|fall|falls|fell|gain|gains|grew|grow|growth|jump|jumps|drop|drops|increase|increases|decline|declines|report|data|number|numbers|figures)\b
        | (?:非农|失业率|就业数据|新增就业|就业报告)
    ''', _FLAGS)),
    ('增长与消费', re.compile(r'''
        \bgdp\b | gross\ domestic\ product | economic\ (?:growth|outlook|slowdown)
        | trade\ balance | personal\ (?:consumption|income)
        | (?:国内生产总值|经济增长|贸易差额|个人消费|贸易收支)
    ''', _FLAGS)),
    ('贸易与关税', re.compile(r'''
        \btariffs?\b | 关税
    ''', _FLAGS)),
    ('经济制裁', re.compile(r'''
        \b(?:economic|trade|sectoral)\ sanctions?
        | \bsanctions?\b [^.]{0,40} \b(?:economy|economic|trade|sector|industr\w*|banks?|oil|energy|exports?|imports?)\b
        | \b(?:economy|economic|trade|sector|industr\w*|banks?|oil|energy|exports?|imports?)\b [^.]{0,40} \bsanctions?\b
        | \bembargo\b | (?:经济制裁|贸易制裁|禁运)
    ''', _FLAGS)),
    ('芯片与半导体供应', re.compile(r'''
        \b(?:semiconductors?|chips?)\b [^.]{0,60}
        \b(?:factor\w*|plants?|supply|shortage|shutdown|shuts?|disrupt\w*|production|manufactur\w*|exports?|imports?|fabs?|capacity)\b
        | \b(?:factor\w*|plants?|supply|shortage|shutdown|shuts?|disrupt\w*|production|manufactur\w*|exports?|imports?|fabs?|capacity)\b
          [^.]{0,60} \b(?:semiconductors?|chips?)\b
        | (?:芯片|半导体) [^。]{0,40} (?:供应|工厂|停产|短缺|出口|进口|断供|产能)
    ''', _FLAGS)),
    ('能源供应', re.compile(r'''
        \b(?:oil|crude|brent|wti|lng|natural\ gas|gasoline|diesel)\b [^.]{0,60}
        \b(?:price|prices|supply|jump\w*|surge\w*|soar\w*|plunge\w*|ris(?:e|es|ing)|fell|fall|falls|disrupt\w*|output|opec|barrel|shock|exports?|imports?|cut|cuts)\b
        | \b(?:opec|opec\+)\b [^.]{0,60} \b(?:oil|crude|production|output|supply|cut|cuts)\b
        | (?:原油|油价|石油|天然气|液化天然气) [^。]{0,40} (?:价格|供应|上涨|下跌|中断|减产|暴涨|推升|成本)
    ''', _FLAGS)),
    ('关键矿产供应', re.compile(r'''
        \b(?:rare[- ]earths?|critical\ minerals?|lithium|cobalt)\b [^.]{0,70}
          \b(?:exports?|suppl\w*|shortage|ban\w*|disrupt\w*|restrict\w*|halt\w*|production)\b
        | (?:稀土|关键矿产) [^。]{0,50} (?:出口|供应|短缺|禁运|停产|限制)
    ''', _FLAGS)),
    ('航运通道', re.compile(r'''
        \b(?:strait\ of\ hormuz|red\ sea|suez(?:\ canal)?|shipping|freight|container\ ships?|cargo\ ships?|tankers?)\b
          [^.]{0,60} \b(?:disrupt\w*|attack\w*|halt\w*|block\w*|suspend\w*|delay\w*|divert\w*|closure|closed)\b
        | \b(?:disrupt\w*|attack\w*|halt\w*|block\w*|suspend\w*|clos\w*)\b [^.]{0,60}
          \b(?:shipping|freight|cargo\ ships?|red\ sea|suez|strait\ of\ hormuz)\b
        | (?:航运|红海|苏伊士|霍尔木兹) [^。]{0,40} (?:中断|袭击|攻击|封锁|停运|改道|受阻)
    ''', _FLAGS)),
    ('系统性金融', re.compile(r'''
        \bbank\ runs?\b | \bbanking\ crisis\b | \bbank(?:ing)?\ (?:crisis|failures?|collapse|bailout)\b
        | \bsovereign\ default\b | \bcredit\ crisis\b | \bfinancial\ crisis\b
        | \bdebt\ (?:default|ceiling)\b | \bmarket\ (?:crash|meltdown|plunge|sell-?off|rout)\b
        | \bcircuit\ breaker\b
        | (?:银行挤兑|银行业危机|主权违约|债务违约|金融危机|股市崩盘|熔断)
    ''', _FLAGS)),
    ('美债与利率市场', re.compile(r'''
        \b(?:treasury|treasuries|bond|government\ bond)\ (?:yields?|rates?)\b
        | \b(?:two|2|ten|10|thirty|30)[- ]year\ (?:treasury|bond)?\ ?(?:yields?)\b
        | \b(?:treasury|bond)\ yields?\b
        | (?:美债收益率|国债收益率|债券收益率)
    ''', _FLAGS)),
    ('地缘冲突', re.compile(r'''
        \b(?:russia|ukraine|israel|iran|taiwan|china|united\ states|u\.s\.|north\ korea|south\ korea|gaza|lebanon|saudi\ arabia|yemen|houthis?|nato|middle\ east)\b
          [^.]{0,80}
          \b(?:invad\w*|invasion|military\ (?:strikes?|action|operation|conflict|offensive)|missile\ (?:strikes?|attacks?)|airstrikes?|air\ strikes?|bombing|bombard\w*|declar\w*\ war|war\ (?:erupts?|escalat\w*|breaks?\ out|expands?)|ceasefire)\b
        | \b(?:invad\w*|invasion|military\ (?:strikes?|action|operation|offensive)|missile\ (?:strikes?|attacks?)|airstrikes?|air\ strikes?|bombing|bombard\w*|declar\w*\ war|war\ (?:erupts?|escalat\w*|breaks?\ out|expands?)|ceasefire)\b
          [^.]{0,80}
          \b(?:russia|ukraine|israel|iran|taiwan|china|united\ states|gaza|lebanon|saudi\ arabia|yemen|houthis?|nato)\b
        | (?:俄罗斯|乌克兰|以色列|伊朗|台湾|中国|美国|朝鲜|韩国|加沙|也门|北约)
          [^。]{0,50} (?:入侵|军事行动|军事冲突|导弹袭击|导弹攻击|空袭|开战|宣战|战争升级|停火)
    ''', _FLAGS)),
)


def macro_channel(title):
    """Return the first explicit macro transmission channel candidate, or None."""
    if not isinstance(title, str):
        return None
    text = title.strip()
    if not text:
        return None
    for channel, pattern in _CHANNELS:
        if pattern.search(text):
            return channel
    return None
