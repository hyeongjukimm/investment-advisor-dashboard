"""Physical K-content research overlay. Never added to official Top20 totals."""
from __future__ import annotations
import argparse,hashlib,json,sqlite3
from datetime import datetime,timezone
from pathlib import Path
import pandas as pd

MAPPING=Path(__file__).resolve().parent/'data/content_hs_mapping.csv'
NUMERIC=['export_usd','export_weight','import_usd','import_weight','balance_usd']
def load_content_mapping(path=MAPPING):
    frame=pd.read_csv(path,dtype=str).fillna('')
    required={'category','product','hs_prefix','valid_from','valid_to','scope_note'}
    if not required<=set(frame.columns):raise ValueError('K콘텐츠 매핑 열 누락')
    for i,a in frame.iterrows():
        if not a.hs_prefix.isdigit() or len(a.hs_prefix) not in (4,10) or a.valid_from>a.valid_to:raise ValueError('잘못된 HS 또는 유효기간')
        for _,b in frame.iloc[i+1:].iterrows():
            if (a.hs_prefix.startswith(b.hs_prefix) or b.hs_prefix.startswith(a.hs_prefix)) and max(a.valid_from,b.valid_from)<=min(a.valid_to,b.valid_to):raise ValueError('겹치는 HS 매핑')
    return frame

def content_raw(raw_db,mapping):
    values=','.join(['(?,?,?,?,?,?)']*len(mapping));params=tuple(mapping[['category','product','hs_prefix','valid_from','valid_to','scope_note']].itertuples(index=False,name=None));params=tuple(v for row in params for v in row)
    results=[]
    with sqlite3.connect(f'file:{Path(raw_db).resolve()}?mode=ro',uri=True) as c:
      available={r[0] for r in c.execute("select name from sqlite_master where type='table'")}
      for table in ['raw_item','raw_item_country']:
        if table not in available:continue
        country="'WORLD'" if table=='raw_item' else 'r.country_code'
        sql=f"""WITH mapping(category,product,hs_prefix,valid_from,valid_to,scope_note) AS (VALUES {values}),
        eligible AS MATERIALIZED (SELECT * FROM {table} WHERE date>='2010-01-01' AND (hsk10 LIKE '8523%' OR substr(hsk10,1,4) IN ('4901','4902','4903','4904')))
        SELECT r.date,{country} country_code,m.category,m.product,r.hsk10,r.hsk_name,
        r.export_usd,r.export_weight,r.import_usd,r.import_weight,r.balance_usd,m.scope_note
        FROM eligible r JOIN mapping m ON r.hsk10 LIKE m.hs_prefix||'%' AND r.date BETWEEN m.valid_from AND m.valid_to
        ORDER BY r.date,country_code,r.hsk10"""
        results.append(pd.read_sql_query(sql,c,params=params))
    if not results:return pd.DataFrame(columns=['date','country_code','category','product','hsk10','hsk_name',*NUMERIC,'scope_note'])
    out=pd.concat(results,ignore_index=True)
    if out.duplicated(['date','country_code','hsk10']).any():raise ValueError('K콘텐츠 중복 HS 행')
    return out

def build_content_mart(raw_db,mart_db,mapping_path=MAPPING):
    mapping=load_content_mapping(mapping_path);raw=content_raw(raw_db,mapping)
    monthly=raw.groupby(['date','country_code','category','product'],as_index=False)[NUMERIC].sum(min_count=1)
    counts=raw.groupby(['date','country_code','category','product']).size().rename('observed_hs_rows').reset_index()
    monthly=monthly.merge(counts,on=['date','country_code','category','product'])
    with sqlite3.connect(mart_db) as c:
      mapping.to_sql('dim_content_mapping',c,if_exists='replace',index=False)
      raw.to_sql('mart_content_hs_monthly',c,if_exists='replace',index=False)
      monthly.to_sql('mart_content_trade_monthly',c,if_exists='replace',index=False)
      c.execute('CREATE INDEX idx_content_hs ON mart_content_hs_monthly(country_code,category,product,date)')
      c.execute('CREATE INDEX idx_content_trade ON mart_content_trade_monthly(country_code,category,product,date)')
      latest=raw.loc[raw.country_code=='WORLD','date'].max() if len(raw) else ''
      meta={'content_mapping_sha256':hashlib.sha256(Path(mapping_path).read_bytes()).hexdigest(),'content_built_at':datetime.now(timezone.utc).isoformat(timespec='seconds'),'latest_content_month':str(latest)[:7],'content_rows':str(len(raw)),'content_scope':'실물 음반·광학 영상매체·HS4901~4904; Top20 중복합산 제외'}
      exists=c.execute("select 1 from sqlite_master where name='mart_metadata'").fetchone()
      if exists:
        for k,v in meta.items():c.execute('delete from mart_metadata where key=?',(k,));c.execute('insert into mart_metadata(key,value) values(?,?)',(k,v))
    return {'content_rows':len(raw),'content_monthly_rows':len(monthly),'latest_content_month':str(latest)[:7]}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('raw');p.add_argument('mart');p.add_argument('--mapping',default=str(MAPPING));args=p.parse_args()
    result=build_content_mart(args.raw,args.mart,args.mapping)
    if not result['content_rows']:raise SystemExit('K콘텐츠 원자료가 없습니다. 후보를 반영하지 않습니다.')
    print(json.dumps(result,ensure_ascii=False))
