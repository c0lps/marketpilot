"""Serve only known-public compressed historical hashed assets."""
import asyncio,gzip,mimetypes,re
from pathlib import Path
from starlette.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse,Response
from starlette.datastructures import Headers

class RetainedStaticFiles(StaticFiles):
    def __init__(self,directory,retained,**kwargs):
        super().__init__(directory=directory,**kwargs);self.retained=Path(retained).resolve()
    async def get_response(self,path,scope):
        try:response=await super().get_response(path,scope)
        except HTTPException as exc:
            if exc.status_code!=404:raise
            response=None
        if response is not None and response.status_code!=404:return response
        if not re.fullmatch(r'assets/[A-Za-z0-9_.-]+\.(?:js|css|woff2?|svg|png|jpg)',path):
            if response is not None:return response
            raise HTTPException(404)
        file=self.retained/(path+'.gz')
        if not file.is_file() or file.resolve().parent!=self.retained/'assets':raise HTTPException(404)
        headers=Headers(scope=scope);media=mimetypes.guess_type(path)[0] or 'application/octet-stream'
        accepts=any(part.strip().split(';')[0]=='gzip' and not re.search(r'q=0(?:\.0*)?(?:$|;)',part) for part in headers.get('accept-encoding','').split(','))
        if accepts:
            result=FileResponse(file,media_type=media,headers={'Content-Encoding':'gzip','Vary':'Accept-Encoding'})
        else:
            raw=await asyncio.to_thread(lambda:gzip.decompress(file.read_bytes()))
            result=Response(raw,media_type=media,headers={'Vary':'Accept-Encoding'})
        return result
