export function localToUTC(value:string,zone:string){
 const [y,m,d,h=0,min=0]=value.split(/[-T:]/).map(Number);if(!y||!m||!d)throw new Error('请填写有效日期');const wanted=Date.UTC(y,m-1,d,h,min),fmt=new Intl.DateTimeFormat('en-CA',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});let result=wanted;
 const wall=(time:number)=>{const p=fmt.formatToParts(new Date(time)),v=(k:string)=>Number(p.find(x=>x.type===k)?.value);return Date.UTC(v('year'),v('month')-1,v('day'),v('hour'),v('minute'))};
 for(let i=0;i<3;i++)result+=wanted-wall(result);
 if(wall(result)!==wanted)throw new Error('该时区的时间不存在，请核对夏令时切换');return new Date(result).toISOString();
}
