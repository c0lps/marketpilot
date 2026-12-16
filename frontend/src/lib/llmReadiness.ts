export function modelReadiness(data:any,error=''){
 const no=(reason:string,message:string)=>({allowed:false,reason,message});
 if(error)return no('unavailable','费用状态暂不可核实，新分析暂停；仍可读取已有结果。');
 if(!data)return no('loading','正在核对费用状态；仍可读取已有结果。');
 if(data.configured===false)return no('unset','尚未设置本机日金额，新分析暂停；仍可读取已有结果。');
 if(data.paused===true)return no('paused','本机收费请求已暂停；仍可读取已有结果。');
 if(data.needs_review===true)return no('review','本机费用记录待复核，新分析暂停；仍可读取已有结果。');
 if(data.configured!==true||data.paused!==false||data.needs_review!==false)return no('unknown','费用状态不完整，新分析暂停；仍可读取已有结果。');
 const numeric=(value:any)=>(typeof value==='number'||typeof value==='string'&&value.trim()!=='')&&Number.isFinite(Number(value))?Number(value):null;
 const limit=numeric(data.daily_limit),remaining=numeric(data.remaining);
 if(limit===null||remaining===null)return no('unknown','可预留金额尚未核实，新分析暂停；仍可读取已有结果。');
 if(limit<=0||remaining<=0)return no('exhausted','本机可预留金额已用尽或暂停；仍可读取已有结果。');
 return {allowed:true,reason:'ready',message:'费用状态允许提交；新调用仍需后台核验可预留金额。'};
}
