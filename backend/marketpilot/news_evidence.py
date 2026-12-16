"""Shared identity checks for cached analysis and per-event label attachment."""

# Keep the historical request signature stable. The additional evidence checks
# below validate attribution without treating retrieval/health updates as news.
QUICK_SIGNATURE_FIELDS=('event_id','content_hash','published_at','verification','source_primary','matched_scope')
CONTEXT_FIELDS=('event_id','content_hash','title','url','source_id','published_at','time_precision',
                'verification','source_primary','matched_scope')


def evidence_status(current,saved):
    if not isinstance(current,dict) or not isinstance(saved,dict):return 'context_unknown'
    if any(k not in current or k not in saved for k in CONTEXT_FIELDS):return 'context_unknown'
    for row in (current,saved):
        if any(not isinstance(row[k],str) or not row[k].strip() for k in CONTEXT_FIELDS if k not in ('published_at','source_primary')):
            return 'context_unknown'
        if not isinstance(row['source_primary'],bool):return 'context_unknown'
        if row['published_at'] is not None and not isinstance(row['published_at'],str):return 'context_unknown'
        if row.get('excerpt') is not None and not isinstance(row['excerpt'],str):return 'context_unknown'
        if row.get('user_material') is not None and not isinstance(row['user_material'],bool):return 'context_unknown'
    if any(current[k]!=saved[k] for k in CONTEXT_FIELDS):return 'context_changed'
    if current.get('excerpt')!=saved.get('excerpt') or bool(current.get('user_material'))!=bool(saved.get('user_material')):
        return 'context_changed'
    return 'matched'
