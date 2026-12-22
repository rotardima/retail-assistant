import React,{useEffect,useRef,useState} from 'react'
import {ArrowLeft,ArrowRight,FileText,Check,ChevronRight,Search,Upload,X,Settings2,BookOpen} from 'lucide-react'
import {api,dt} from './main'

const labels={live:'Опубликовано',review:'На проверке',retired:'В архиве'}
const fmt=n=>n.toLocaleString('ru-RU')
export function Library({me,openSource,err,refresh}){
  const [q,setQ]=useState(''), [topic,setTopic]=useState(''),[status,setStatus]=useState(''),[offset,page]=useState(0)
  const [data,set]=useState(null), [busy,wait]=useState(true),[rev,reload]=useState(0)
  const editor=me.role==='editor'
  const dataset=me.role==='dataset'
  const [full,fullText]=useState(false)
  useEffect(()=>{
    let alive=true
    wait(true)
    const t=setTimeout(()=>api('docs?'+new URLSearchParams({q,topic,status,offset,full})).then(x=>{if(alive)set(x)}).catch(e=>err(e.message)).finally(()=>{if(alive)wait(false)}),full?380:120)
    return ()=>{clearTimeout(t);alive=false}
  },[q,topic,status,offset,full,refresh,rev])
  const file=useRef()
  const upload=async e=>{
    const f=e.target.files[0];e.target.value=''
    if(!f)return
    if(f.size>1500000||!f.name.toLowerCase().endsWith('.md'))return err('Выберите файл .md до 1,5 МБ.')
    try{
      const content=new TextDecoder('utf-8',{fatal:true}).decode(await f.arrayBuffer())
      const d=await api('upload',{name:f.name,content});reload(v=>v+1);openSource(d)
    }catch(e){err(e.message)}
  }
  return <>
    <div className="row"><h1>Документы</h1>{editor&&<><input ref={file} type="file" accept=".md" hidden onChange={upload}/><button className="primary" onClick={()=>file.current.click()}><Upload size={16}/>Загрузить .md</button></>}</div>
    <p>{editor?'Методолог видит исходный архив. Сотрудникам доступны только опубликованные для их роли документы.':dataset?'Здесь весь исходный архив. Откройте документ, чтобы задать вопрос только по нему.':'Действующие документы для Вашей роли в учебной базе.'} Даты, редакции и доступ размечены для демо.</p>
    <div className="filters">
      <label className="search"><Search size={18}/><input aria-label="Поиск по названию" maxLength="200" value={q} placeholder="Название или код документа" onChange={e=>{setQ(e.target.value);page(0)}}/></label>
      <select aria-label="Раздел" value={topic} onChange={e=>{setTopic(e.target.value);page(0)}}><option value="">Все темы</option>{data?.topics.map(t=><option key={t}>{t}</option>)}</select>
      {(editor||dataset)&&<select aria-label="Статус" value={status} onChange={e=>{setStatus(e.target.value);page(0)}}><option value="">Все статусы</option>{Object.entries(labels).map(([v,l])=><option key={v} value={v}>{l} · {data?.counts[v]}</option>)}</select>}
    </div>
    <label className="scope"><input type="checkbox" checked={full} onChange={e=>{fullText(e.target.checked);page(0)}}/>Искать также в тексте документов</label>
    <div className="row resultline"><small aria-live="polite">{busy?'Ищем…':fmt(data?.total||0)+' найдено'}</small>
      {data?.total>25&&<div className="pager"><button className="icon" aria-label="Назад" disabled={!offset} onClick={()=>page(offset-25)}><ArrowLeft size={17}/></button>{offset+1}–{Math.min(data.total,offset+25)}<button className="icon" aria-label="Вперёд" disabled={offset+25>=data.total} onClick={()=>page(offset+25)}><ArrowRight size={17}/></button></div>}</div>
    {!data&&!busy&&<p>Не удалось загрузить каталог.</p>}
    {data?.total===0&&<p>Совпадений нет. Попробуйте другое название или снимите фильтры.</p>}
    <div className="docs">{data?.rows.map(r=><button key={r.id} onClick={()=>openSource(r)}><FileText size={20}/><span>{r.title}<small>{r.topic}{r.edition&&' · ред. '+r.edition}{r.starts&&' · с '+r.starts.split('-').reverse().join('.')}{r.filename&&' · '+r.filename}</small></span>{(editor||dataset)&&<small className={r.available?'ok':''}>{labels[r.status]}</small>}<ChevronRight size={16}/></button>)}</div>
  </>
}

function Metadata({source:s,me,onSave}){
  const [form,set]=useState({...Object.fromEntries(['starts','expires','owner','topic','status','family','edition'].map(k=>[k,s[k]])),
      roles:s.access_list.split(',').filter(Boolean),replace:false})
  const [error,setErr]=useState(''),[busy,wait]=useState(false)
  const update=value=>set(old=>({...old,...value}))
  const submit=async e=>{
    e.preventDefault();wait(true)
    try{
      await api('docs/'+s.id,form);await onSave()
    }catch(e){setErr(e.message);wait(false)}
  }
  return <form className="metadata" onSubmit={submit}>
    <h3>Разметка для демонстрации</h3>
    <p>Проверьте статус, даты и круг читателей по первоисточнику. Смена редакции обновляет доступ сразу.</p>
    <label>Статус<select value={form.status} onChange={e=>update({status:e.target.value})}>{Object.entries(labels).map(([v,l])=><option key={v} value={v}>{l}</option>)}</select></label>
    {Object.entries({topic:'Тема',owner:'Владелец',family:'Код группы редакций',edition:'Редакция',starts:'Действует с',expires:'До даты, не включая её'}).map(([k,l])=>
      <label key={k}>{l}<input maxLength="100" type={['starts','expires'].includes(k)?'date':'text'} value={form[k]} onChange={e=>update({[k]:e.target.value})}/></label>)}
    <fieldset><legend>Разрешено читать</legend>
      {Object.entries(me.roles).filter(([id])=>id!=='dataset').map(([id,l])=><label key={id}><input type="checkbox" checked={form.roles.includes(id)} onChange={e=>update({roles:e.target.checked?[...form.roles,id]:form.roles.filter(r=>r!==id)})}/>{l}</label>)}
    </fieldset>
    {form.status==='live'&&<label className="check"><input type="checkbox" checked={form.replace} onChange={e=>update({replace:e.target.checked})}/>Убрать предыдущие редакции этой группы в архив</label>}
    <p>Поиск по словам доступен сразу. Смысловой поиск обновится после обработки новых разделов. Статус можно проверить в диагностике.</p>
    {error&&<div role="alert" className="warning">{error}</div>}
    <button className="primary" disabled={busy}>Сохранить изменения</button>
  </form>
}

export function Source({source:s,me,close,onSave,askDoc}){
  const ref=useRef(),active=useRef()
  const [mode,show]=useState('section')
  useEffect(()=>{const modal=ref.current;modal.showModal();return()=>modal.close()},[])
  useEffect(()=>{if(mode==='section'&&s.focus!==undefined)active.current?.scrollIntoView({block:'start'})},[s,mode])
  return <dialog ref={ref} onCancel={close} onClick={e=>{if(e.target===ref.current)close()}} aria-label="Исходный документ">
    <div className="drawer">
      <div className="row"><b><FileText size={18}/>Документ</b><button className="icon" aria-label="Закрыть" onClick={close}><X size={21}/></button></div>
      <h2>{s.title}</h2><small>{s.topic} · {labels[s.status]}{s.edition&&' · ред. '+s.edition}{s.starts&&' · с '+s.starts.split('-').reverse().join('.')}</small>
      {(me.role==='dataset'||s.available)&&<button className="primary askDoc" onClick={()=>askDoc(s)}><BookOpen size={16}/>Спросить по документу</button>}
      <div className="tabs">
        <button aria-pressed={mode==='section'} onClick={()=>show('section')}>Разделы</button>
        <button aria-pressed={mode==='raw'} onClick={()=>show('raw')}>Оригинал</button>
        {me.role==='editor'&&<button aria-pressed={mode==='edit'} onClick={()=>show('edit')}><Settings2 size={15}/>Доступ</button>}
      </div>
      <div className="reader" key={mode}>
        {mode==='section'?s.sections.map(r=><section key={r.num} ref={s.focus===r.num?active:null} className={s.focus===r.num?'focus':''}>
          <h3>{r.heading}</h3>
          <div>{r.content.replaceAll('**','').replace(/^\s*\* +/gm,'• ')}</div>
        </section>):mode==='raw'?<pre>{s.original}</pre>:<Metadata {...{source:s,me,onSave}}/>}
      </div>
    </div>
  </dialog>
}

function useData(kind,err){
  const [data,set]=useState()
  useEffect(()=>{api(kind).then(set).catch(e=>err(e.message))},[kind])
  return data
}

export function Stats({me,err}){
  const data=useData('stats',err)
  if(!data)return <div className="skeleton"/>
  const {rows,queue}=data,n=rows.length
  const times=rows.map(r=>r.ms).sort((a,b)=>a-b)
  const pct=p=>n?fmt(Math.round(times[Math.ceil(n*p)-1]/10)/100)+' с':'—'
  return <><h1>Качество ответов</h1><p>{me.role==='editor'?'Все сессии локального демо':'Текущая сессия'} · Время до полного ответа</p>
    <div className="metrics">{[['Вопросов',n],['Медиана',pct(.5)],['95-й процентиль',pct(.95)],['Помогло',rows.filter(r=>r.feedback==='Помогло').length]].map(([l,v])=><div key={l}><small>{l}</small><strong>{v}</strong></div>)}</div>
    {!n?<p>После первого вопроса появятся результаты и время ответа.</p>:<><h2>Результаты запросов</h2>
      {Object.entries({answer:'Ответ с источниками',clarify:'Уточнение',links_only:'Только ссылки',conflict:'Конфликт',abstain:'Нет оснований',expired:'Изменение базы'}).map(([key,l])=>{
        const count=rows.filter(r=>r.mode===key).length
        return <div key={key} className="bar"><span>{l}</span><progress max={n} value={count} aria-label={l}/><b>{count}</b></div>
      })}</>}
    {me.role==='editor'&&<><h2>Очередь поддержки и отзывы</h2>
      {!queue.length&&<p>Пока нет обращений и замечаний.</p>}
      {queue.map((r,i)=><div className="record" key={i}><small>{dt(r.created)} · {me.roles[r.profile]} · {r.ticket} {r.feedback}</small>{r.query}</div>)}</>}
  </>
}

export function System({me,err}){
  const [d,setData]=useState(null), [busy,setBusy]=useState(false)
  useEffect(()=>{
    let active=true,timer
    async function check(){
      try{
        const info=await api('system')
        if(!active)return
        setData(info)
        if(info.indexing)timer=setTimeout(check,1500)
      }catch(e){if(active)err(e.message)}
    }
    timer=setTimeout(check,busy?600:0)
    return()=>{active=false;clearTimeout(timer)}
  },[busy])
  async function index(){
    try{setBusy(true);await api('reindex',{});await new Promise(r=>setTimeout(r,500))}
    catch(e){err(e.message)}
    finally{setBusy(false)}
  }
  if(!d)return <div className="skeleton"/>
  return <><h1>Диагностика</h1><p>Параметры локального приложения. В профиле методолога под каждым ответом доступна выдача поиска.</p>
    <h2>Конфигурация</h2>
    {Object.entries({'Документов в каталоге':fmt(me.total),'Документов с векторами':fmt(d.indexed_docs),'Опубликовано для профиля':me.count,'Проиндексировано разделов':fmt(d.vectors)+' из '+fmt(d.sections),
     'Векторный поиск':'Qdrant · '+d.embed,'Лексический поиск':'BM25 · русский язык','Повторное ранжирование':d.rank?'Qwen3 Reranker · 6 кандидатов':'Отключено','Выбор оснований':d.engine+' · '+d.model}).map(([k,v])=><div className="row property" key={k}>{k}<b>{v}</b></div>)}
    {d.engine!=='off'&&<>
      {d.index_error&&!d.indexing&&<p role="alert">Не удалось обновить векторы. Проверьте локальную модель. Поиск по словам доступен.</p>}
      {(d.index_error||d.indexing||busy||d.vectors<d.sections)&&<button className="primary" onClick={index} disabled={busy||d.indexing}>
        {busy||d.indexing?'Обновляем индекс…':'Обновить индекс'}</button>}
    </>}
    <h2>Изменения публикаций</h2>
    {!d.recent.length&&<p>После импорта изменений ещё не было.</p>}
    {d.recent.map((r,i)=><div key={i} className="record"><small>{dt(r.created)} · {labels[r.action]||r.action}</small>{r.title}</div>)}
  </>
}
