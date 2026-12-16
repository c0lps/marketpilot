"""Private local terminal-result journal; replay storage, never inference."""
import hashlib
import json
import logging
import os
import re
import tempfile


def encoded(job):
    return json.dumps(job,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()


class QuickJournal:
    def __init__(self,directory):self.directory=directory/'news-impact-recovery'
    def path(self,id):
        if not isinstance(id,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}',id):raise ValueError('Invalid local recovery identity')
        return self.directory/(id+'.json')
    def save(self,job):
        path=self.path(job['id']);self.directory.mkdir(mode=0o700,exist_ok=True)
        wrapper={'version':1,'job':job,'sha256':hashlib.sha256(encoded(job)).hexdigest()}
        fd,temp=tempfile.mkstemp(prefix='.pending-',dir=self.directory)
        try:
            with os.fdopen(fd,'wb') as output:
                output.write(encoded(wrapper));output.flush();os.fsync(output.fileno())
            os.replace(temp,path)
        finally:
            if os.path.exists(temp):os.unlink(temp)
    def clear(self,id):self.path(id).unlink(missing_ok=True)
    def load(self):
        jobs=[]
        for path in sorted(self.directory.glob('*.json')):
            try:
                if path.is_symlink():raise ValueError('Recovery symlink refused')
                wrapper=json.loads(path.read_bytes());job=wrapper.get('job')
                if wrapper.get('version')!=1 or not isinstance(job,dict):raise ValueError('Invalid recovery format')
                if self.path(job.get('id'))!=path or wrapper.get('sha256')!=hashlib.sha256(encoded(job)).hexdigest():raise ValueError('Recovery fingerprint mismatch')
                if job.get('status') not in ('completed','failed','cancelled') or not isinstance(job.get('ticker'),str):raise ValueError('Invalid recovery state')
                if not isinstance(job.get('event_ids'),list) or not all(isinstance(i,str) for i in job['event_ids']):raise ValueError('Invalid recovery input')
                jobs.append(job)
            except Exception as exc:
                # Preserve invalid evidence for local inspection; no payload,
                # URL or user text is copied into logs and nothing is executed.
                logging.getLogger(__name__).warning('Quick recovery record skipped: %s',type(exc).__name__)
        return jobs
