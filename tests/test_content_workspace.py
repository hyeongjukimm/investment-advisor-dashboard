from pathlib import Path
import sqlite3
import pandas as pd
import pytest
from content_trade import build_content_mart,load_content_mapping,MAPPING
from research_data import trade_series,period_rows,source_csv,raw_columns,trade_rows,recover_snapshot_parts
import hashlib,io,json

def test_cloud_snapshot_recovers_only_verified_content_addressed_parts(tmp_path,monkeypatch):
    content=b'verified snapshot part';digest=hashlib.sha256(content).hexdigest();name='share_snapshot.sqlite.gz.part-'+digest
    packed=tmp_path/'share_snapshot.sqlite.gz';packed.write_text(json.dumps({'format':'sqlite-gzip-parts-v1','parts':[{'name':name,'sha256':digest}]}))
    monkeypatch.setattr('research_data.tempfile.gettempdir',lambda:str(tmp_path/'cache'))
    seen=[]
    def fetch(url,timeout):seen.append(url);return io.BytesIO(content)
    monkeypatch.setattr('research_data.urllib.request.urlopen',fetch)
    recovered=recover_snapshot_parts(packed)
    assert (recovered.parent/name).read_bytes()==content
    assert len(seen)==1 and seen[0].endswith(name)
    recover_snapshot_parts(packed);assert len(seen)==1
    packed.write_text(json.dumps({'format':'sqlite-gzip-parts-v1','parts':[{'name':'../outside','sha256':digest}]}))
    with pytest.raises(ValueError):recover_snapshot_parts(packed)

def test_content_hs_revision_does_not_double_count_legacy_residuals(tmp_path):
    raw=tmp_path/'raw.sqlite';mart=tmp_path/'mart.sqlite'
    with sqlite3.connect(raw) as c:
        c.execute('create table raw_item(date text,hsk10 text,hsk_name text,export_usd real,export_weight real,import_usd real,import_weight real,balance_usd real)')
        rows=[('2011-12-01','8523402120','CD',10,1,2,1,8),('2012-01-01','8523402120','구코드 잔여',999,1,0,0,999),('2012-01-01','8523491020','CD',20,1,2,1,18),('2022-01-01','8523491020','구코드 잔여',999,1,0,0,999),('2022-01-01','8523491040','CD',30,1,2,1,28),('2022-01-01','4901991000','서적',40,1,2,1,38)]
        c.executemany('insert into raw_item values(?,?,?,?,?,?,?,?)',rows)
        c.execute('create table raw_item_country as select *,"CN" country_code from raw_item where 0')
        c.execute("insert into raw_item_country select *, 'CN' from raw_item where hsk10='8523491040'")
    with sqlite3.connect(mart) as c:
        c.execute('create table mart_export_top20_monthly(export_usd real)');c.execute('insert into mart_export_top20_monthly values(1000)')
    result=build_content_mart(raw,mart)
    audio=trade_rows(mart,'K콘텐츠(실물)','WORLD','음반','전체',True)
    assert audio.export_usd.tolist()==[10,20,30]
    assert result['content_rows']==5
    assert trade_rows(mart,'K콘텐츠(실물)','MO').empty
    with sqlite3.connect(mart) as c:assert c.execute('select sum(export_usd) from mart_export_top20_monthly').fetchone()[0]==1000

def test_content_mapping_rejects_overlapping_hs_ranges(tmp_path):
    mapping=load_content_mapping();mapping=pd.concat([mapping,mapping.iloc[:1]],ignore_index=True)
    path=tmp_path/'mapping.csv';mapping.to_csv(path,index=False)
    with pytest.raises(ValueError,match='겹치는'):load_content_mapping(path)

def test_calendar_growth_and_download_preserve_missing_source_amounts():
    raw=pd.DataFrame({'date':['2024-01-01','2025-01-01','2025-03-01'],'export_usd':[10,20,30],'export_weight':[0,2,3]})
    full=trade_series(raw);jan=full[full.date==pd.Timestamp('2025-01-01')].iloc[0]
    assert jan.yoy==100
    assert pd.isna(full.loc[full.date==pd.Timestamp('2025-02-01'),'export_usd'].iloc[0])
    assert pd.isna(full.loc[full.date==pd.Timestamp('2024-01-01'),'unit_price'].iloc[0])
    selected=period_rows(full,'2025-01','2025-03');assert len(selected)==3
    csv=source_csv(raw_columns(raw),{'built_at':'snapshot'},country='CN').decode('utf-8-sig')
    assert 'export_usd' in csv and 'yoy' not in csv and 'snapshot' in csv
    with pytest.raises(ValueError):period_rows(full,'2025-03','2025-01')

def test_new_workspace_is_default_and_legacy_tools_remain_reachable():
    app=Path('app.py').read_text();assert 'st.query_params.get("view") != "legacy"' in app
    assert 'render_workspace()' in app
    ui=Path('research_workspace.py').read_text()
    for label in ['CSV 원본 다운로드','HS10 원본 CSV 다운로드','K콘텐츠(실물)','경기순환','재고순환','Export Flash','수급','ATH','데이터 상태']:assert label in ui
