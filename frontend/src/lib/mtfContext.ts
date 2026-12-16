export function studyPath(symbol:string,base:string,confirm:string,cursor:number|null,snapshotId:string|null){
 const prefix=snapshotId?`/multi-timeframe-backtest/${encodeURIComponent(snapshotId)}/study`:`/multi-timeframe/${encodeURIComponent(symbol)}?base=${base}&confirm=${confirm}`;
 return cursor===null?prefix:prefix+(snapshotId?'?':'&')+'as_of='+Math.floor(cursor);
}
export function matchesStudy(data:any,symbol:string,base:string,confirm:string,snapshotId:string|null,cursor?:number|null){
 if(!data||data.ticker!==symbol||data.frames?.length!==2||data.frames[0].interval!==base||data.frames[1].interval!==confirm)return false;
 if(cursor!==undefined&&data.requested_as_of!==cursor)return false;
 return snapshotId?data.snapshot?.id===snapshotId&&data.snapshot?.basis==='saved_inputs'&&data.snapshot?.verified===true:!data.snapshot;
}
