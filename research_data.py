"""Data access and calculations shared by the Streamlit research workspace."""
from __future__ import annotations
import hashlib,json,os,shutil,sqlite3,tempfile,urllib.request
from pathlib import Path
import numpy as np
import pandas as pd

SOURCE_COLUMNS=['date','country_code','item20','middle_category','category','product','hsk10','hsk_name','ksic_code','ksic_name','export_usd','export_weight','import_usd','import_weight','balance_usd','production_index','shipment_index','inventory_index','observed_hs_rows','scope_note']
def recover_snapshot_parts(packed):
    """Recover content-addressed public shards during a Cloud source hot deploy."""
    packed=Path(packed)
    try:manifest=json.loads(packed.read_text())
    except (ValueError,UnicodeDecodeError):return packed
    if manifest.get('format')!='sqlite-gzip-parts-v1':raise ValueError('잘못된 스냅샷 manifest')
    parts=manifest.get('parts',[])
    if not parts:raise ValueError('스냅샷 분할 목록이 비어 있습니다.')
    for part in parts:
        name=part['name'];digest=part['sha256']
        if name!='share_snapshot.sqlite.gz.part-'+digest or len(digest)!=64 or any(ch not in '0123456789abcdef' for ch in digest):raise ValueError('잘못된 분할 파일 경로')
    if all((packed.parent/p['name']).is_file() for p in parts):return packed
    cache=Path(tempfile.gettempdir())/'ia-part-cache'/hashlib.sha256(packed.read_bytes()).hexdigest();cache.mkdir(parents=True,exist_ok=True)
    for part in parts:
        target=cache/part['name']
        if target.exists():continue
        source=packed.parent/part['name']
        with tempfile.NamedTemporaryFile(dir=cache,delete=False) as out:temporary=Path(out.name)
        try:
            if source.is_file():shutil.copyfile(source,temporary)
            else:
                url='https://raw.githubusercontent.com/hyeongjukimm/investment-advisor-dashboard/main/data/'+part['name']
                with urllib.request.urlopen(url,timeout=90) as response,temporary.open('wb') as out:shutil.copyfileobj(response,out,1024*1024)
            digest=hashlib.sha256()
            with temporary.open('rb') as inp:
                while chunk:=inp.read(1024*1024):digest.update(chunk)
            if digest.hexdigest()!=part['sha256']:raise ValueError('분할 파일 SHA256 검증 실패')
            os.replace(temporary,target)
        finally:temporary.unlink(missing_ok=True)
    pointer=cache/packed.name
    if not pointer.exists():pointer.write_bytes(packed.read_bytes())
    return pointer
def read_sql(path,sql,params=()):
    with sqlite3.connect(f'file:{Path(path).resolve()}?mode=ro',uri=True) as c:return pd.read_sql_query(sql,c,params=params)
def table_exists(path,table):return not read_sql(path,"select name from sqlite_master where type='table' and name=?",(table,)).empty
def metadata(path):return dict(read_sql(path,'select key,value from mart_metadata').itertuples(index=False,name=None))
def bounds(path,cycle=False):
    table='mart_kosis_cycle_monthly' if cycle else 'mart_export_total_monthly'
    r=read_sql(path,f'select min(date) lo,max(date) hi from {table}').iloc[0]
    return str(r.lo)[:7],str(r.hi)[:7]
def trade_rows(path,item='전체',country='WORLD',middle='전체',product='전체',hs=False):
    params=[];where=[]
    if item=='K콘텐츠(실물)':
        table='mart_content_hs_monthly' if hs else 'mart_content_trade_monthly'
        if not table_exists(path,table):return pd.DataFrame()
        where=['country_code=?'];params=[country]
        if middle!='전체':where.append('category=?');params.append(middle)
        if product!='전체':where.append('product=?');params.append(product)
    elif item=='전체' and country=='WORLD':
        df=read_sql(path,'select date,total_export_usd as export_usd from mart_export_total_monthly order by date')
        df['export_weight']=np.nan;return df
    else:
        table='mart_export_product_monthly' if country=='WORLD' else 'mart_product_country_monthly'
        if country!='WORLD':where.append('country_code=?');params.append(country)
        if item!='전체':where.append('item20=?');params.append(item)
        if middle!='전체':where.append('middle_category=?');params.append(middle)
        if product!='전체':where.append('product=?');params.append(product)
    return read_sql(path,f"select * from {table}"+(' where '+' and '.join(where) if where else '')+' order by date',tuple(params))
def trade_series(raw):
    if raw.empty:return pd.DataFrame(columns=['date','export_usd','export_weight','yoy','mom','unit_price'])
    d=raw.copy();d['date']=pd.to_datetime(d.date).dt.to_period('M').dt.to_timestamp()
    for col in ['export_usd','export_weight']:
        if col not in d:d[col]=np.nan
        d[col]=pd.to_numeric(d[col],errors='coerce')
    out=d.groupby('date')[['export_usd','export_weight']].sum(min_count=1)
    out=out.reindex(pd.date_range(out.index.min(),out.index.max(),freq='MS'));out.index.name='date'
    out['yoy']=(out.export_usd/out.export_usd.shift(12).replace(0,np.nan)-1)*100
    out['mom']=(out.export_usd/out.export_usd.shift(1).replace(0,np.nan)-1)*100
    out['unit_price']=out.export_usd/out.export_weight.replace(0,np.nan)
    return out.replace([np.inf,-np.inf],np.nan).reset_index()
def period_rows(frame,start,end):
    if frame.empty:return frame.copy()
    lo,hi=pd.Period(start,'M').start_time,pd.Period(end,'M').end_time
    if lo>hi:raise ValueError('시작월은 종료월보다 늦을 수 없습니다.')
    dates=pd.to_datetime(frame.date,errors='coerce');return frame.loc[(dates>=lo)&(dates<=hi)].copy()
def source_csv(frame,meta=None,**context):
    df=frame.copy()
    for c in df.select_dtypes(include=['object','string']).columns:
        df[c]=df[c].map(lambda v:"'"+v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')) else v)
    for k,v in context.items():df['_'+k]=v
    if meta:df['_mart_built_at']=meta.get('built_at');df['_source']='관세청·KOSIS 프로젝트 Mart'
    return df.to_csv(index=False,date_format='%Y-%m-%d').encode('utf-8-sig')
def raw_columns(frame):return frame[[c for c in SOURCE_COLUMNS if c in frame]].copy()
def cycle_series(raw):
    if raw.empty:return raw
    d=raw.copy();d['date']=pd.to_datetime(d.date);d=d.sort_values('date').set_index('date')
    d=d.reindex(pd.date_range(d.index.min(),d.index.max(),freq='MS'));d.index.name='date'
    for prefix in ['production','shipment','inventory']:
        col=prefix+'_index';d[prefix+'_yoy']=(d[col]/d[col].shift(12).replace(0,np.nan)-1)*100;d[prefix+'_mom']=(d[col]/d[col].shift().replace(0,np.nan)-1)*100
    for basis in ['yoy','mom']:d['gap_'+basis]=d['shipment_'+basis]-d['inventory_'+basis]
    return d.replace([np.inf,-np.inf],np.nan).reset_index()
def market_input(frame,page):
    required=['date','ticker','investor','net_value'] if page=='수급' else ['date','ticker','close']
    if not set(required)<=set(frame):raise ValueError('필수 열: '+', '.join(required))
    d=frame.copy();d.date=pd.to_datetime(d.date,errors='coerce')
    col='net_value' if page=='수급' else 'close';d[col]=pd.to_numeric(d[col],errors='coerce')
    if d.date.isna().any() or d[col].isna().any() or not np.isfinite(d[col]).all():raise ValueError('날짜 또는 숫자 형식이 잘못되었습니다.')
    if page=='ATH' and (d.close<=0).any():raise ValueError('가격은 0보다 커야 합니다.')
    keys=['date','ticker']+(['investor'] if page=='수급' else [])
    if d.duplicated(keys).any():raise ValueError('날짜·종목·투자자 중복 행이 있습니다.')
    return d

def cycle_options(raw,links):
    """The production Mart stores codes only; display names belong to the bridge."""
    codes=raw[['ksic_code']].drop_duplicates().copy();codes.ksic_code=codes.ksic_code.astype(str)
    if links is None or links.empty:return codes.assign(ksic_name=codes.ksic_code)
    names=links[['ksic_code','ksic_name']].drop_duplicates('ksic_code').copy();names.ksic_code=names.ksic_code.astype(str)
    return codes.merge(names,on='ksic_code',how='inner').sort_values('ksic_code')

def industry_cycles(raw,links,end,basis):
    """Recompute selected-basis rates before selecting a month and weighting KSICs."""
    parts=[cycle_series(g).assign(ksic_code=code) for code,g in raw.groupby('ksic_code')]
    if not parts:return pd.DataFrame()
    data=pd.concat(parts,ignore_index=True);data=data[data.date<=pd.Period(end,'M').end_time]
    if data.empty:return pd.DataFrame()
    data=data[data.date==data.date.max()];data=data.merge(links,on='ksic_code',how='inner')
    records=[]
    for item,g in data.groupby('export_item'):
        out={'date':g.date.iloc[0],'item20':item}
        for prefix in ['production','shipment','inventory']:
            vals=pd.to_numeric(g[prefix+'_'+basis.lower()],errors='coerce');weights=pd.to_numeric(g.weight,errors='coerce');ok=vals.notna()&weights.gt(0)
            out[prefix+'_rate']=(vals[ok]*weights[ok]).sum()/weights[ok].sum() if ok.any() else np.nan
        out['inventory_cycle']=out['shipment_rate']-out['inventory_rate'];records.append(out)
    return pd.DataFrame(records)
