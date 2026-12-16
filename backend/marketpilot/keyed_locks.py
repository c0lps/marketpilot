import asyncio
from contextlib import asynccontextmanager

class KeyedLocks:
    def __init__(self):self.entries={}
    def __len__(self):return len(self.entries)
    @asynccontextmanager
    async def hold(self,key):
        entry=self.entries.setdefault(key,{'lock':asyncio.Lock(),'users':0});entry['users']+=1;acquired=False
        try:
            await entry['lock'].acquire();acquired=True;yield
        finally:
            if acquired:entry['lock'].release()
            entry['users']-=1
            if not entry['users']:self.entries.pop(key,None)
