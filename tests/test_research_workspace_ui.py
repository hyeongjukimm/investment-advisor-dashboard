from pathlib import Path
import sqlite3
import pandas as pd
from streamlit.testing.v1 import AppTest

def fixture_mart(path):
    dates=pd.date_range('2025-09-01','2026-10-01',freq='MS').strftime('%Y-%m-%d')
    product=pd.DataFrame({'date':dates,'item20':'반도체','middle_category':'메모리','product':'DRAM','export_usd':[100+i*10 for i in range(len(dates))],'export_weight':10})
    with sqlite3.connect(path) as c:
        pd.DataFrame({'key':['built_at','latest_export_month','earliest_export_month','latest_kosis_month'],'value':['2026-11-30','2026-10','2025-09','2026-10']}).to_sql('mart_metadata',c,index=False)
        product[['item20','middle_category','product']].drop_duplicates().to_sql('dim_product_taxonomy',c,index=False)
        product.to_sql('mart_export_product_monthly',c,index=False)
        top=product.copy();top['yoy_pct']=top.export_usd.pct_change(12,fill_method=None)*100;top['mom_pct']=top.export_usd.pct_change(1,fill_method=None)*100;top.to_sql('mart_export_top20_monthly',c,index=False)
        country=product.copy();country['country_code']='CN';country.export_usd=country.export_usd/2;country.to_sql('mart_product_country_monthly',c,index=False)
        total=product[['date','export_usd']].rename(columns={'export_usd':'total_export_usd'});total.to_sql('mart_export_total_monthly',c,index=False)
        content=pd.DataFrame({'date':dates,'country_code':'WORLD','category':'음반','product':'CD 음반','export_usd':200,'export_weight':10})
        cn=content.copy();cn['country_code']='CN';cn.export_usd=50
        content=pd.concat([content,cn]);content.to_sql('mart_content_trade_monthly',c,index=False)
        content['hsk10']='8523491040';content['hsk_name']='음성만 기록';content.to_sql('mart_content_hs_monthly',c,index=False)
        cycle=pd.DataFrame({'date':dates,'ksic_code':'C261','production_index':range(100,100+len(dates)),'shipment_index':range(110,110+len(dates)),'inventory_index':range(90,90+len(dates))});cycle.to_sql('mart_kosis_cycle_monthly',c,index=False)
    return path

def test_streamlit_real_controls_and_source_downloads(tmp_path,monkeypatch):
    monkeypatch.setenv('IA_MART_PATH',str(fixture_mart(tmp_path/'mart.sqlite')))
    app=AppTest.from_file(str(Path(__file__).resolve().parents[1]/'app.py'),default_timeout=30).run()
    assert not app.exception
    assert app.title[0].value=='종합현황'
    assert app.text_input(key='auto_end_종합현황').value=='2026-10'
    assert 'CSV 원본 다운로드' in [b.label for b in app.get('download_button')]
    app.selectbox(key='workspace_item').select('K콘텐츠(실물)').run()
    app.selectbox(key='middle_K콘텐츠(실물)').select('음반').run()
    app.selectbox(key='workspace_country').select('CN').run()
    assert not app.exception
    assert 'HS10 원본 CSV 다운로드' in [b.label for b in app.get('download_button')]
    app.radio(key='workspace_basis').set_value('MoM').run()
    assert not app.exception and any(m.value=='+0.0%' for m in app.metric)
    app.selectbox(key='workspace_quick').select('직접').run()
    app.text_input(key='direct_start_종합현황').set_value('2026-11').run()
    assert app.error and not app.exception

def test_kosis_page_uses_actual_latest_month(tmp_path,monkeypatch):
    monkeypatch.setenv('IA_MART_PATH',str(fixture_mart(tmp_path/'mart.sqlite')))
    app=AppTest.from_file(str(Path(__file__).resolve().parents[1]/'app.py'),default_timeout=30).run()
    app.radio(key='workspace_page').set_value('경기순환').run()
    assert not app.exception
    assert app.text_input(key='auto_end_경기순환').value=='2026-10'
    assert len(app.metric)==4

def test_both_cycle_pages_switch_metrics_and_scatter_to_mom(tmp_path,monkeypatch):
    monkeypatch.setenv('IA_MART_PATH',str(fixture_mart(tmp_path/'mart.sqlite')))
    app=AppTest.from_file(str(Path(__file__).resolve().parents[1]/'app.py'),default_timeout=30).run()
    for page in ['경기순환','재고순환']:
        app.radio(key='workspace_page').set_value(page).run()
        assert not app.exception
        app.radio(key='workspace_basis').set_value('MoM').run()
        assert not app.exception
        assert all('MoM' in m.label for m in app.metric)
        assert all('YoY 고정' not in x.value for x in app.caption)
        if page=='재고순환':
            assert 'shipment_rate' in app.dataframe[0].value.columns
        app.radio(key='workspace_basis').set_value('YoY').run()
        assert not app.exception
