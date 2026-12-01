"""Add the physical-content overlay to an existing verified shared snapshot."""
import json,os,pathlib,shutil,sqlite3,sys,urllib.request
ROOT=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from content_trade import build_content_mart
from snapshot_storage import materialize_snapshot,pack_snapshot
from validate_snapshot import promote_snapshot

def main():
    data=ROOT/'data';packed=data/'share_snapshot.sqlite.gz'
    try:manifest=json.loads(packed.read_text())
    except (UnicodeDecodeError,ValueError):manifest=None
    if manifest:
      revision=os.environ.get('GITHUB_SHA','main')
      for part in manifest['parts']:
        name=part['name']
        if pathlib.Path(name).name!=name:raise ValueError('Invalid part name')
        p=data/name
        if not p.exists():
          with urllib.request.urlopen(f'https://raw.githubusercontent.com/hyeongjukimm/investment-advisor-dashboard/{revision}/data/{name}',timeout=180) as r,p.open('wb') as out:shutil.copyfileobj(r,out,1024*1024)
    candidate=data/'share_snapshot.candidate.sqlite'
    shutil.copyfile(materialize_snapshot(packed),candidate)
    result=build_content_mart(data/'investment_advisor.sqlite',candidate)
    with sqlite3.connect(candidate) as c:
      meta=dict(c.execute('select key,value from mart_metadata'))
      if result['content_rows']<=0 or result['latest_content_month']!=meta['latest_export_month']:raise ValueError('K콘텐츠 최신월 검증 실패')
    promote_snapshot(candidate,data/'share_snapshot.sqlite')
    pack_snapshot(data/'share_snapshot.sqlite')
    print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':main()
