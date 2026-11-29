from concurrent.futures import ThreadPoolExecutor
import json
import pytest
from passreview.audit import append_review, verify_chain, read_log

@pytest.fixture
def verdict():
    return dict(severity="URGENT", low="URGENT", high="URGENT", uncertain=True, limit_driven=True,
                conflicts=["note_too_calm"], findings=[], action="Check independent voltage.")

def test_human_review_validation(tmp_path,verdict):
    path=tmp_path/"log.jsonl"
    for initials,reason,ack in [("","Long enough reason",True),("AB","short",True),("AB","Long enough reason",False)]:
        with pytest.raises(ValueError):
            append_review("D",verdict,initials,"WATCH",reason,ack,path)
    row=append_review("D",verdict,"AB","WATCH","Independent sensor review is pending.",True,path)
    assert row["system_severity"]=="URGENT" and row["decision"]=="WATCH"
    assert verify_chain(path) and verdict["severity"]=="URGENT"

def test_concurrent_writes_and_tampering(tmp_path,verdict):
    path=tmp_path/"log.jsonl"
    def record(i):
        return append_review("D",verdict,str(i),"URGENT",path=path)
    with ThreadPoolExecutor(max_workers=3) as workers:
        list(workers.map(record,range(3)))
    rows=read_log(path)
    assert len(rows)==3 and verify_chain(path)
    rows[0]["reason"]="changed"
    path.write_text("\n".join(json.dumps(r) for r in rows)+"\n",encoding="utf-8")
    assert not verify_chain(path)
    with pytest.raises(ValueError):
        record(4)
