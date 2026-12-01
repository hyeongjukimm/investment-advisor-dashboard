"""Approved research workspace implemented with native Streamlit controls."""
from __future__ import annotations
import html,json,os,tempfile
from pathlib import Path
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st
from snapshot_storage import materialize_snapshot
from research_data import bounds,metadata,read_sql,table_exists,trade_rows,trade_series,period_rows,source_csv,raw_columns,cycle_series,market_input,recover_snapshot_parts

ROOT=Path(__file__).resolve().parent;DATA=ROOT/'data'
PAGES=['종합현황','품목 모니터','경기순환','재고순환','Export Flash','수급','ATH','데이터 상태']
KCONTENT='K콘텐츠(실물)'
COUNTRIES={'WORLD':'전세계','CN':'중국 본토','HK':'홍콩','TW':'대만','MO':'마카오','US':'미국','JP':'일본','VN':'베트남','SG':'싱가포르','IN':'인도','DE':'독일','FR':'프랑스','GB':'영국','AU':'호주','CA':'캐나다','MY':'말레이시아','NL':'네덜란드','PL':'폴란드','TH':'태국','ID':'인도네시아','IT':'이탈리아','MX':'멕시코','ES':'스페인'}
CSS='''<style>
.stApp{background:#f5f7f9;color:#182a39}section[data-testid="stSidebar"]{background:white;border-right:1px solid #e3e9ed}.block-container{max-width:1600px;padding-top:1.8rem}h1{font-size:1.8rem!important;letter-spacing:-.04em}h2{font-size:1.1rem!important}h3{font-size:1rem!important}[data-testid="stMetric"]{background:white;border:1px solid #e3e9ed;border-radius:9px;padding:18px 16px}[data-testid="stMetricValue"]{font-size:1.65rem!important}[data-testid="stMetricLabel"]{font-size:.8rem;color:#718390}.ia-brand{color:#087f72;font-size:20px;font-weight:700;line-height:1.4;margin:14px 0 24px}.ia-brand small{display:block;font-size:10px;letter-spacing:1.5px;color:#8b9da5}.ia-status{background:white;border:1px solid #e3e9ed;border-radius:8px;padding:13px 16px;min-height:108px;margin-bottom:12px;font-size:12px;line-height:1.8}.ia-status b{display:block;color:#182a39}.ia-status small{color:#718390}.ia-label{color:#087f72;font-size:10px;letter-spacing:2px;font-weight:600}.ia-panel{background:white;border:1px solid #e3e9ed;border-radius:8px;padding:14px}.stDownloadButton button{white-space:nowrap}div[data-testid="stHorizontalBlock"]{gap:1rem}@media(max-width:640px){.block-container{padding:1rem}.ia-status{min-height:0}h1{font-size:1.5rem!important}[data-testid="stMetricValue"]{font-size:1.4rem!important}}
</style>'''

def resolve_workspace_mart():
    override=os.getenv('IA_MART_PATH')
    if override and Path(override).is_file():return Path(override)
    candidates=[]
    for p in [DATA/'investment_mart.sqlite',DATA/'share_snapshot.sqlite']:
        if p.exists():candidates.append(p)
    packed=DATA/'share_snapshot.sqlite.gz'
    if packed.exists():
        try:
            candidates.append(materialize_snapshot(recover_snapshot_parts(packed)))
            st.session_state.pop('workspace_snapshot_error',None)
        except (OSError,ValueError) as e:
            st.session_state['workspace_snapshot_error']=str(e)
            candidates.extend(Path(tempfile.gettempdir()).glob('export-mart-*.sqlite'))
    ready=[]
    for p in candidates:
        try:ready.append((metadata(p).get('built_at',''),p))
        except Exception:pass
    return max(ready,key=lambda x:x[0])[1] if ready else None

@st.cache_data(show_spinner=False,max_entries=12)
def load_trade(path,mtime,item,country,middle='전체',product='전체',hs=False):return trade_rows(path,item,country,middle,product,hs)
@st.cache_data(show_spinner=False,max_entries=32)
def query(path,mtime,sql,params=()):return read_sql(path,sql,params)
def disk_json(name):
    try:return json.loads((DATA/name).read_text())
    except (OSError,ValueError):return {}
def number(v,d=1):return '—' if v is None or pd.isna(v) else f'{v:,.{d}f}'
def percent(v):return '—' if v is None or pd.isna(v) else f'{v:+,.1f}%'
def shift(month,n):return str(pd.Period(month,'M')+n)
def layout(fig,title,ytitle=None):
    fig.update_layout(title=title,height=360,margin=dict(l=12,r=12,t=55,b=15),paper_bgcolor='white',plot_bgcolor='white',legend=dict(orientation='h',y=1.13,x=0),hovermode='x unified',yaxis_title=ytitle)
    fig.update_xaxes(showgrid=False);fig.update_yaxes(gridcolor='#edf2f4',zerolinecolor='#c7d5d1');return fig
def export_chart(rows,basis,title):
    fig=make_subplots(specs=[[{'secondary_y':True}]])
    fig.add_trace(go.Bar(x=rows.date,y=rows.export_usd/1e8,name='수출금액 (억 달러)',marker_color='#a3cbbd'),secondary_y=False)
    fig.add_trace(go.Scatter(x=rows.date,y=rows[basis.lower()],name=basis,mode='lines',line=dict(color='#087f72',width=2),connectgaps=False),secondary_y=True)
    fig=layout(fig,title,'억 달러');fig.update_yaxes(ticksuffix='%',secondary_y=True);st.plotly_chart(fig,use_container_width=True)
def downloads(raw,analysis,meta,key,**context):
    a,b=st.columns(2)
    a.download_button('CSV 원본 다운로드',source_csv(raw,meta,**context),file_name=f'IA_{key}_source.csv',mime='text/csv',key=key+'_raw',disabled=raw.empty,use_container_width=True)
    b.download_button('분석 CSV 다운로드',source_csv(analysis,meta,**context),file_name=f'IA_{key}_analysis.csv',mime='text/csv',key=key+'_analysis',disabled=analysis.empty,use_container_width=True)
    st.caption('원본 CSV는 현재 조건의 월별 집계 원자료(USD·kg), 분석 CSV는 성장률·단가를 포함합니다. 미확인 값을 0으로 채우지 않습니다.')

def market_page(page):
    st.info('자동 수집 미연결입니다. CSV를 업로드하면 현재 세션에서만 분석합니다. ATH는 업로드된 관측 이력 내 최고가입니다.')
    template=['date','ticker','investor','net_value'] if page=='수급' else ['date','ticker','close']
    st.download_button('입력 양식 CSV',pd.DataFrame(columns=template).to_csv(index=False).encode('utf-8-sig'),f'{page}_template.csv','text/csv')
    upload=st.file_uploader('원자료 CSV 업로드',type=['csv'],key='upload_'+page)
    if not upload:st.caption('필수 열: '+', '.join(template));return
    try:
        if upload.size>8*1024*1024:raise ValueError('8MB 이하 파일을 사용하세요.')
        raw=market_input(pd.read_csv(upload,dtype={'ticker':str}),page)
    except Exception as e:st.error(str(e));return
    dates=st.date_input('조회 기간',(raw.date.min().date(),raw.date.max().date()),key='market_dates_'+page)
    ticker=st.selectbox('종목',['전체',*sorted(raw.ticker.unique())],key='market_ticker_'+page)
    selected=raw if ticker=='전체' else raw[raw.ticker==ticker]
    if len(dates)!=2:return
    lo,hi=map(pd.Timestamp,dates)
    if lo>hi:st.error('기간이 역전되었습니다.');return
    if page=='수급':
        investor=st.selectbox('투자자',['전체',*sorted(selected.investor.unique())])
        if investor!='전체':selected=selected[selected.investor==investor]
        selected=selected[selected.date.between(lo,hi)]
        result=selected.groupby(['ticker','investor'],as_index=False).net_value.sum()
        st.metric('선택 조건 순매수 합계 (억 원)',number(result.net_value.sum()/1e8));st.dataframe(result,use_container_width=True,hide_index=True)
    else:
        history=selected[selected.date<=hi].sort_values('date');results=[]
        for name,group in history.groupby('ticker'):
            if group.empty:continue
            last=group.iloc[-1];high=group.close.max();new_high=group.close>group.close.cummax().shift(1)
            results.append(dict(ticker=name,date=last.date,close=last.close,observed_ath=high,drawdown_pct=(last.close/high-1)*100,high_count_ytd=int(new_high[group.date.dt.year==last.date.year].sum())))
        result=pd.DataFrame(results);selected=history[history.date>=lo];st.dataframe(result,use_container_width=True,hide_index=True)
    downloads(selected,result,{},'market_'+page,source_file=upload.name)

def flash_page(meta,start,end,basis):
    p=DATA/'export_provisional.csv'
    if not p.exists():st.warning('잠정치 원자료가 없습니다.');return
    raw=pd.read_csv(p);raw.date=pd.to_datetime(raw.date)
    st.info('Export Flash는 잠정치입니다. 1~10일·1~20일·월말을 분리하고 같은 누적기간끼리 비교합니다.')
    a,b,c=st.columns(3);dim=a.selectbox('비교 구분',sorted(raw.dimension.unique()),format_func=lambda v:'품목별' if v=='product' else '국가별')
    one=raw[raw.dimension==dim];cat=b.selectbox('잠정 품목·국가',sorted(one.category.unique()));checkpoint=c.selectbox('누적기간',list(one.checkpoint.unique()))
    one=one[(one.category==cat)&(one.checkpoint.astype(str)==str(checkpoint))].sort_values('date').drop_duplicates('date',keep='last')
    full=trade_series(one);selected=period_rows(full,start,end);original=period_rows(one,start,end)
    if selected.empty:st.warning('선택 기간에 동일 누적기간 자료가 없습니다.');return
    last=selected.iloc[-1];a,b=st.columns(2);a.metric('잠정 수출 (억 달러)',number(last.export_usd/1e8));b.metric(basis,percent(last[basis.lower()]))
    export_chart(selected,basis,f'{cat} · {checkpoint} 잠정 수출');downloads(original,selected,meta,'flash',checkpoint=checkpoint,category=cat)
    st.dataframe(original.sort_values('date',ascending=False),use_container_width=True,hide_index=True)

def render_workspace():
    st.set_page_config(page_title='Investment Advisor | Research Workspace',page_icon='📊',layout='wide')
    st.markdown(CSS,unsafe_allow_html=True)
    with st.sidebar:
        st.markdown('<div class="ia-brand">▥ Investment Advisor<small>RESEARCH WORKSPACE</small></div>',unsafe_allow_html=True)
        page=st.radio('페이지',PAGES,key='workspace_page',label_visibility='collapsed')
        st.divider();st.caption('MACRO → INDUSTRY → PRODUCT')
        st.link_button('기존 고급 분석 열기','?view=legacy',use_container_width=True)
    with st.spinner('검증된 분석 Mart를 불러오는 중…'):mart=resolve_workspace_mart()
    if mart is None:st.error('분석 Mart를 준비하지 못했습니다. 분할 데이터 파일의 배포가 끝난 뒤 다시 읽어주세요.');return
    if st.session_state.get('workspace_snapshot_error'):st.warning('새 스냅샷 확인 중 오류가 있어 마지막 정상 데이터를 유지합니다. '+st.session_state['workspace_snapshot_error'])
    path=str(mart);mtime=mart.stat().st_mtime_ns;meta=metadata(path);lo,hi=bounds(path);_,khi=bounds(path,True)
    meta['latest_export_month']=hi;meta['latest_kosis_month']=khi
    refresh=disk_json('refresh_status.json');provisional=disk_json('provisional_status.json');upstream=refresh.get('snapshot',{})
    with st.sidebar:
        st.caption(f'월간 수출 {hi} · 산업활동 {khi}')
        mapping=DATA/'content_hs_mapping.csv'
        if mapping.exists():st.download_button('K콘텐츠 HS 매핑 CSV',mapping.read_bytes(),'K_content_HS_mapping.csv','text/csv',use_container_width=True)
    head,action=st.columns([5,1]);head.caption('Workspace › '+page);head.markdown('<div class="ia-label">INVESTMENT ADVISOR</div>',unsafe_allow_html=True);head.title(page)
    if action.button('최신 분석 불러오기',use_container_width=True):st.cache_data.clear();st.rerun()
    statuses=[('관세청 · 월간 수출',hi,upstream.get('latest_export_month'),refresh.get('finished_at')),('KOSIS · 산업활동',khi,upstream.get('latest_kosis_month'),refresh.get('finished_at')),('Export Flash · 잠정',str(provisional.get('product',{}).get('latest_month','미확인'))[:7],None,provisional.get('fetched_at')),('수급 · ATH','사용자 CSV',None,'자동 수집 미연결')]
    for col,(name,loaded,source,stamp) in zip(st.columns(4),statuses):
        state='갱신 지연' if source and loaded<source else '수집 오류' if name.startswith(('관세청 · 월간','KOSIS')) and refresh.get('ok') is False else '연결' if stamp else '상태 미확인'
        col.markdown(f'<div class="ia-status"><b>{html.escape(name)}</b>{html.escape(str(loaded))} · {state}<br><small>원본 {html.escape(str(source or loaded))}<br>{html.escape(str(stamp or "기록 없음"))}</small></div>',unsafe_allow_html=True)
    if any(source and loaded<source for _,loaded,source,_ in statuses):st.warning('원본과 화면의 기준월이 다릅니다. 마지막 정상 Mart를 표시하고 있습니다.')
    if page in ['수급','ATH']:market_page(page);return
    if page=='데이터 상태':
        st.subheader('원본 수집과 화면 데이터의 기준')
        st.dataframe(pd.DataFrame([dict(source=n,loaded_month=v,upstream_month=u,collected_at=t) for n,v,u,t in statuses]),use_container_width=True,hide_index=True)
        st.write('Mart 생성:',meta.get('built_at'));st.write('K콘텐츠 생성:',meta.get('content_built_at','미생성'))
        st.caption('Streamlit은 GitHub 배포 스냅샷을 직접 사용합니다. GitHub 갱신 실패 시 이전 검증 스냅샷을 유지합니다. 최신 분석 불러오기는 원천 API 재수집이 아니라 검증된 Mart의 캐시를 다시 읽습니다.')
        for key in ['warnings','error']:
            if refresh.get(key):st.warning(str(refresh[key]))
        if table_exists(path,'dim_content_mapping'):
            st.subheader('K콘텐츠 품목 매핑');st.dataframe(query(path,mtime,'select * from dim_content_mapping'),use_container_width=True,hide_index=True)
        st.code('YoY = (당월 / 전년 같은 월 − 1) × 100\nMoM = (당월 / 전월 − 1) × 100\n재고순환 = 출하 증가율 − 재고 증가율 (%p)\n단가 = 수출금액(USD) / 순중량(kg)')
        return
    cycle=page in ['경기순환','재고순환']
    hi=khi if cycle else hi
    if page=='Export Flash' and (DATA/'export_provisional.csv').exists():
        dates=pd.read_csv(DATA/'export_provisional.csv',usecols=['date']).date;hi=str(dates.max())[:7];lo=str(dates.min())[:7]
    with st.container(border=True):
        a,b,c,d=st.columns([1,1,1,1]);quick=a.selectbox('조회 기간',['1Y','3Y','5Y','전체','직접'],index=1,key='workspace_quick')
        if quick!='직접':
            start=lo if quick=='전체' else shift(hi,-int(quick[0])*12+1);end=hi
            b.text_input('시작월',value=start,disabled=True,key='auto_start_'+page);c.text_input('종료월',value=end,disabled=True,key='auto_end_'+page)
        else:
            start=b.text_input('시작월',value=shift(hi,-35),key='direct_start_'+page);end=c.text_input('종료월',value=hi,key='direct_end_'+page)
        basis=d.radio('성장률 기준',['YoY','MoM'],horizontal=True,key='workspace_basis')
    try:
        if pd.Period(start,'M')>pd.Period(end,'M'):raise ValueError('시작월은 종료월보다 늦을 수 없습니다.')
    except Exception as e:st.error('YYYY-MM 형식의 올바른 기간을 입력하세요. '+str(e));return
    if page=='Export Flash':flash_page(meta,start,end,basis);return
    industries=query(path,mtime,'select distinct item20 from dim_product_taxonomy order by item20').item20.tolist()
    a,b,c,d=st.columns(4)
    item=a.selectbox('산업 · 품목',['전체',*industries,KCONTENT],key='workspace_item')
    countries=query(path,mtime,'select distinct country_code from mart_product_country_monthly order by country_code').country_code.tolist()
    country=b.selectbox('수출 대상국',['WORLD',*countries],format_func=lambda v:COUNTRIES.get(v,v)+(' ('+v+')' if v!='WORLD' else ''),key='workspace_country',disabled=cycle)
    middle=product='전체'
    if not cycle and item!='전체':
        if item==KCONTENT:
            if not table_exists(path,'mart_content_trade_monthly'):st.info('K콘텐츠 매핑이 추가되었습니다. GitHub의 K콘텐츠 Mart 생성 작업이 완료되면 원자료와 차트가 표시됩니다.');return
            dims=query(path,mtime,'select distinct category as middle_category,product from mart_content_trade_monthly order by category,product')
        else:dims=query(path,mtime,'select distinct middle_category,product from dim_product_taxonomy where item20=? order by middle_category,product',(item,))
        middle=c.selectbox('리서치 중분류',['전체',*dims.middle_category.drop_duplicates().tolist()],key='middle_'+item)
        dims=dims if middle=='전체' else dims[dims.middle_category==middle]
        product=d.selectbox('대표품목',['전체',*dims['product'].drop_duplicates().tolist()],key='product_'+item+'_'+middle)
    if cycle:
        bridge=DATA/'industry_export_bridge.csv'
        options=query(path,mtime,'select distinct ksic_code,ksic_name from mart_kosis_cycle_monthly order by ksic_code')
        if bridge.exists():
            links=pd.read_csv(bridge);codes=links.ksic_code.astype(str).unique();options=options[options.ksic_code.isin(codes)]
        if options.empty:st.info('산업활동 연결 자료가 없습니다.');return
        preferred='C261' if 'C261' in options.ksic_code.tolist() else options.ksic_code.iloc[0]
        if bridge.exists() and item!='전체':
            linked=links.loc[links.export_item==item,'ksic_code'].astype(str).tolist()
            if linked and linked[0] in options.ksic_code.tolist():preferred=linked[0]
            elif item==KCONTENT:st.info('K콘텐츠에는 직접 연결된 제조업 KSIC가 없습니다. 아래 통계는 직접 선택한 제조업 업종의 자료입니다.')
        code=st.selectbox('KOSIS 업종 · KSIC',options.ksic_code.tolist(),index=options.ksic_code.tolist().index(preferred),format_func=lambda v:v+' · '+str(options.loc[options.ksic_code==v,'ksic_name'].iloc[0]))
        raw=query(path,mtime,'select * from mart_kosis_cycle_monthly where ksic_code=? order by date',(code,));full=cycle_series(raw);view=period_rows(full,start,end)
        if view.empty:st.warning('선택 기간의 업종 자료가 없습니다.');return
        last=view.iloc[-1];cols=st.columns(4)
        for col,prefix,title in zip(cols,['production','shipment','inventory','gap'],['생산','출하','재고','출하 − 재고']):col.metric(title+' '+basis,percent(last[prefix+'_'+basis.lower()]) if prefix!='gap' else number(last['gap_'+basis.lower()])+'%p')
        fig=go.Figure()
        for field,color,label in [('production','#087f72','생산'),('shipment','#6486c5','출하'),('inventory','#d0a052','재고')]:fig.add_trace(go.Scatter(x=view.date,y=view[field+'_'+basis.lower()],name=label,mode='lines',line_color=color,connectgaps=False))
        st.plotly_chart(layout(fig,'생산·출하·재고 성장률','%'),use_container_width=True)
        if page=='재고순환':
            signals=query(path,mtime,'select * from mart_industry_signal_monthly where date=(select max(date) from mart_industry_signal_monthly where date<=?)',(end+'-31',))
            if not signals.empty:
                fig=go.Figure(go.Scatter(x=signals.shipment_yoy,y=signals.inventory_yoy,text=signals.item20,mode='markers+text',marker=dict(size=9,color='#087f72'),textposition='top center'))
                fig.add_hline(y=0,line_dash='dash');fig.add_vline(x=0,line_dash='dash');fig=layout(fig,'산업별 재고순환 · YoY 고정','재고 YoY (%)');fig.update_xaxes(title='출하 YoY (%)');st.plotly_chart(fig,use_container_width=True)
                st.dataframe(signals,use_container_width=True,hide_index=True)
        st.caption('KOSIS 광업제조업동향. MoM은 원지수 기준이며 계절성이 포함됩니다. 수출 대상국 필터는 적용되지 않습니다.')
        downloads(raw_columns(period_rows(raw,start,end)),view,meta,'cycle',ksic=code,basis=basis,start=start,end=end)
        st.dataframe(view.sort_values('date',ascending=False),use_container_width=True,hide_index=True);return
    if item==KCONTENT:st.info('K콘텐츠(실물)는 별도 리서치 분류이며 공식 20대 품목·총수출에 중복 합산하지 않습니다. 디지털 음원·게임·공연·방송/영화 판권과 서비스 수출은 제외합니다. HS코드만으로 한국 IP만 분리할 수 없습니다. 마카오는 원자료 미수집이며 0이 아닙니다.')
    raw=load_trade(path,mtime,item,country,middle,product);full=trade_series(raw);view=period_rows(full,start,end)
    if view.empty or view.export_usd.notna().sum()==0:st.warning('선택 조건에 수집된 자료가 없습니다. 미수집 값은 0으로 대체하지 않습니다.');return
    last=view.dropna(subset=['export_usd']).iloc[-1];cols=st.columns(4)
    cols[0].metric(('한국 총수출' if item=='전체' and country=='WORLD' else item+' 수출')+' (억 달러)',number(last.export_usd/1e8),percent(last[basis.lower()]))
    cols[1].metric(basis+' 성장률',percent(last[basis.lower()]));cols[2].metric('수출 중량 (천 톤)',number(last.export_weight/1e6));cols[3].metric('수출 단가 (USD/kg)',number(last.unit_price,2))
    st.caption(f"최종 관측월 {last.date:%Y-%m} · {COUNTRIES.get(country,country)} · {len(view)}개월 · 성장률은 조회 기간 이전 비교월을 포함해 계산")
    export_chart(view,basis,'수출 흐름과 성장 모멘텀')
    if page=='품목 모니터':
        fig=go.Figure(go.Scatter(x=view.date,y=view.unit_price,name='수출 단가',line_color='#6486c5',mode='lines',connectgaps=False));st.plotly_chart(layout(fig,'가격과 물량 · 수출 단가','USD/kg'),use_container_width=True)
    if item==KCONTENT:
        china=trade_series(load_trade(path,mtime,item,'CN',middle,product));world=trade_series(load_trade(path,mtime,item,'WORLD',middle,product));shares=world[['date','export_usd']].merge(china[['date','export_usd']],on='date',suffixes=('_world','_cn'));shares['china_share']=shares.export_usd_cn/shares.export_usd_world.replace(0,float('nan'))*100;shares=period_rows(shares,start,end)
        fig=go.Figure(go.Scatter(x=shares.date,y=shares.china_share,name='중국 본토 비중',line_color='#d0a052',mode='lines',connectgaps=False));st.plotly_chart(layout(fig,'선택 K콘텐츠 품목의 중국 본토 수출 비중','%'),use_container_width=True)
        hs=load_trade(path,mtime,item,country,middle,product,True);hs=period_rows(hs,start,end)
        st.download_button('HS10 원본 CSV 다운로드',source_csv(hs,meta,country=country,start=start,end=end),f'K_content_HS10_{start}_{end}.csv','text/csv',key='content_hs_download',use_container_width=True)
        st.caption('HS10 원본은 DB의 실제 품목×국가 월별 행입니다. 구코드는 유효기간에 맞춰 연결하며 2010~2011년 음반·과거 영상 코드는 공식 연계표 추가 대조가 필요합니다.')
    elif item=='전체':
        ranks=query(path,mtime,'select item20,export_usd,yoy_pct,mom_pct from mart_export_top20_monthly where date=?',(last.date.strftime('%Y-%m-%d'),)) if country=='WORLD' else pd.DataFrame()
        if country!='WORLD' and 'item20' in raw:
            records=[]
            for name,group in raw.groupby('item20'):
                ts=trade_series(group);point=ts[ts.date==last.date]
                if not point.empty:records.append(dict(item20=name,export_usd=point.iloc[0].export_usd,yoy_pct=point.iloc[0].yoy,mom_pct=point.iloc[0].mom))
            ranks=pd.DataFrame(records)
        if not ranks.empty:st.subheader('품목별 수출 모멘텀 · 공식 Top20');st.dataframe(ranks.sort_values('yoy_pct' if basis=='YoY' else 'mom_pct',ascending=False),use_container_width=True,hide_index=True)
    original=raw_columns(period_rows(raw,start,end));downloads(original,view,meta,'export',item=item,country=country,middle=middle,product=product,start=start,end=end)
    st.subheader('월별 원자료와 성장률');st.dataframe(view.sort_values('date',ascending=False),use_container_width=True,hide_index=True)
    with st.expander('데이터 범위와 산출 기준'):
        st.write('원본: 관세청·KOSIS / GitHub 검증 Mart. 금액 USD, 중량 kg. HS 고정분류와 KSIC 업종의 범위는 다를 수 있습니다. 국가 미수집은 결측이며 목적지는 최종 소비지가 아닙니다.')
        st.caption('Mart 생성 '+str(meta.get('built_at'))+' · K콘텐츠 생성 '+str(meta.get('content_built_at','미생성')))
