import React,{useEffect,useRef,useState} from 'react'
import {createRoot} from 'react-dom/client'
import {Plus,PanelLeft,BookOpen,ChartNoAxesColumn,MessagesSquare,ChevronsUpDown,Check,ArrowUp,ArrowUpRight,ArrowLeft,ArrowRight,FileText,PackageOpen,ClipboardList,ScanLine,ShieldCheck,ThumbsUp,ThumbsDown,Headphones,ChevronRight,ChevronLeft,X,Search,Activity,SlidersHorizontal,Upload,ChevronDown,Menu,Box,BookMarked,MessageSquare,NotebookTabs,Calendar,Warehouse} from 'lucide-react'
import './app.css'
import {Library,Source,Stats,System} from './panels'

export async function api(url,data){
  const res=await fetch('/api/'+url,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-Retail-Client':'web'},body:JSON.stringify(data)})
  const out=await res.json().catch(()=>({}))
  if(!res.ok)throw Object.assign(new Error(typeof out.detail==='string'?out.detail:'Не удалось выполнить запрос. Проверьте данные.'),{code:res.status})
  return out
}
export const dt=t=>new Date(t*1000).toLocaleString('ru-RU',{day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'})
const nav={chat:['Ассистент',MessagesSquare],docs:['База знаний',BookOpen],stats:['Аналитика',ChartNoAxesColumn],system:['Диагностика',Activity]}
const questions=[
  [PackageOpen,'По накладной 40 коробок, привезли 37, из них две с боем. Как оформить расхождение?'],
  [ClipboardList,'Кто подписывает акт расхождений в ЭДО?'],
  [ScanLine,'Можно ли принять обувь без УПД?'],
  [Warehouse,'Как назначить транспортное средство на ворота?']
]
const cashQuestions=[
  [Box,'Можно ли вскрывать блок сигарет при приёмке?'],
  [ClipboardList,'Как подтвердить выкладку в день старта акции?'],
  [BookMarked,'Кому нужно пройти вводный инструктаж?']
]
const demoQuestions=[
  [Box,'Сколько хранится заказ самовывоза?'],
  [Warehouse,'Как оформить возврат многооборотной тары?'],
  [ScanLine,'Как проверить ценник после печати?']
]
const datasetQuestions=[
  questions[0],
  [BookMarked,'Как начисляют и списывают бонусы в программе лояльности «Программа А»?'],
  [Box,'Сколько хранится заказ самовывоза в ЗВЗ до прихода клиента?'],
  questions[3]
]

function Illustration(){
  return <svg className="art" viewBox="0 0 168 120" aria-hidden="true">
    <g fill="none" stroke="currentColor" strokeLinejoin="round" strokeLinecap="round" strokeWidth="2.1">
      <path d="M24 89h12m95 0h8M11 96h144" stroke="var(--line)"/>
      <path d="m55 50 35-12 36 11-35 15z" fill="var(--ink)"/>
      <path d="m54 51-19-9 37-12 18 8zM91 39l17-10 34 10-16 11z" fill="var(--tint)"/>
      <path d="m72 67-8-51 38-5 12 9 6 46" fill="var(--white)"/>
      <path d="m102 11 2 11 10-2m-39 6 17-2m-14 11 26-4M79 43l18-3m-17 11 23-3" />
      <path d="M55 50v38l36 17V64Z" fill="var(--lime)"/>
      <path d="m91 64 35-15v40l-35 16Z" fill="var(--shade)"/>
      <path d="m55 50-17 13 37 15 16-14zm36 14 14 11 35-16-14-10Z" fill="var(--tint)"/>
      <path d="m65 86 12 5" />
      <circle cx="125" cy="88" r="15" fill="var(--white)"/>
      <path d="m118 88 5 5 9-11" strokeWidth="3" />
      <g stroke="var(--olive)"><path d="M29 33v-9m-5 5h10m94-11v8m-4-4h8m-91-8 4 5m99 58h6"/></g>
    </g>
  </svg>
}

function Profile({me,login,disabled}){
  const [open,set]=useState(false)
  const wrap=useRef()
  useEffect(()=>{
    const outside=e=>{if(!wrap.current?.contains(e.target)||e.key==='Escape')set(false)}
    document.addEventListener('pointerdown',outside);document.addEventListener('keydown',outside)
    return ()=>{document.removeEventListener('pointerdown',outside);document.removeEventListener('keydown',outside)}
  },[])
  return <div ref={wrap} className="profile">
    {open&&<div className="popover"><small>Демо-профили</small>{Object.entries(me.roles).map(([id,label])=>
      <button key={id} onClick={()=>{set(false);if(id!==me.role)login(id)}}>{label}{id===me.role&&<Check size={16}/>}</button>)}
      <p>Смена профиля начнёт новую сессию.</p></div>}
    <button disabled={disabled} aria-expanded={open} aria-label="Сменить профиль" onClick={()=>set(!open)}>
      <span className="avatar">{me.roles[me.role].split(' ').map(w=>w[0]).join('').toUpperCase()}</span>
      <span>{me.roles[me.role]}<small>Демо-профиль</small></span><ChevronsUpDown size={16}/>
    </button>
  </div>
}

function Composer({send,busy,me,draft,setDraft,empty,scope,reset}){
  const ref=useRef()
  const noun={one:'документ',few:'документа',many:'документов',other:'документа'}[new Intl.PluralRules('ru').select(me.count)]
  useEffect(()=>{const t=ref.current;t.style.height='auto';t.style.height=Math.min(175,t.scrollHeight)+'px'},[draft,empty])
  return <form className={'compose '+(empty?'large':'')} onSubmit={e=>{e.preventDefault();send(draft)}}>
    {scope&&<button type="button" className="scopeDoc" disabled={busy} onClick={reset} title="Искать по всей базе"><FileText size={16}/><span>{scope.title}</span><X size={15}/></button>}
    <textarea aria-label="Вопрос" ref={ref} maxLength={5000} rows="1" value={draft} placeholder={scope?"Задайте вопрос по этому документу…":"Задайте вопрос о работе магазина…"}
      onChange={e=>setDraft(e.target.value)}
      onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();send(draft)}}}/>
    <div><span className="muted"><BookOpen size={16}/> {scope?'Поиск в одном документе':me.count.toLocaleString('ru-RU')+' '+noun+' в доступе'}</span>
      {draft.length>4400&&<small>{draft.length} / 5000</small>}
      <button className="send" disabled={busy||!draft.trim()} aria-label="Отправить" title="Отправить"><ArrowUp size={21}/></button>
    </div>
  </form>
}

function Trace({trace,openSource}){
  if(!trace?.ranking)return null
  return <details className="trace"><summary>Как найден ответ</summary>
    <p>{trace.search} · {trace.reranked?'Qwen3 Reranker':'Без реранкера'} · {trace.search_ms} мс</p>
    <p>Поиск в {trace.sections} разделах. Ответ — {trace.generator}.</p>
    {trace.ranking.map(r=><button key={r.doc+r.num} onClick={()=>openSource(r)}>{r.title} / {r.heading}
      <small>{r.workflow&&'Этап инструкции · '}BM25 {r.bm} · Близость {r.dense} · RRF {r.rrf} {r.cross!==undefined&&' · Реранкер '+r.cross}</small></button>)}
  </details>
}

function Reply({m,openSource,send,busy,patch,err,latest}){
  const [reasons,setReasons]=useState(false)
  const [confirm,setConfirm]=useState(false)
  const vote=async reason=>{try{patch(await api('feedback',{id:m.id,reason}));setReasons(false)}catch(e){err(e.message)}}
  const ticket=async()=>{try{patch(await api('support',{id:m.id}));setConfirm(false)}catch(e){err(e.message)}}
  return <article>
    <div className="mine">{m.question}</div>
    <div className="aiHead"><img src="/static/mark.svg" width="27" height="27" alt=""/>Инфоцентр
      <small>{(m.ms/1000).toLocaleString('ru-RU',{maximumFractionDigits:1})} с</small></div>
    <div className="answer">
      {m.notice&&<p className="reviewNotice">{m.notice}</p>}
      <div className={m.mode==='conflict'||m.mode==='expired'?'warning':''}>{m.summary}</div>
      {!!m.steps.length&&<ol className={'steps '+(m.steps.length===1?'only':'')}>{m.steps.map((s,i)=><li key={i}>
        <div>{s.text} <button title={m.sources[s.ref].heading} className="cite" aria-label={'Источник '+(s.ref+1)} onClick={()=>openSource(m.sources[s.ref])}>{s.ref+1}</button>
          {s.excerpt&&<details className="excerpt"><summary>Текст этапа</summary>{s.excerpt.replaceAll('**','')}</details>}
        </div>
      </li>)}</ol>}
      {m.choices.length>0&&latest&&<div className="choices">{m.choices.map(ch=><button disabled={busy} key={ch} onClick={()=>send(ch)}>{ch}</button>)}</div>}
      {m.sources.length>0&&<details className="refs" open={m.sources.length<=3||m.mode==='conflict'}><summary><BookOpen size={16}/>Источники · {m.sources.length}<ChevronDown size={15}/></summary>
        {m.sources.map((s,i)=><button className="ref" key={i} onClick={()=>openSource(s)}><span className="num">{i+1}</span><span>{s.heading}<small>{s.title}{s.edition&&' · ред. '+s.edition}{{review:' · На проверке',retired:' · В архиве',inactive:' · Не действует'}[s.status]}</small></span><ArrowUpRight size={17}/></button>)}
      </details>}
      <Trace trace={m.trace} openSource={openSource}/>
      <div className="controls">
        <button className="icon" aria-label="Ответ помог" aria-pressed={m.feedback==='Помогло'} onClick={()=>vote(m.feedback==='Помогло'?'':'Помогло')}><ThumbsUp size={16}/></button>
        <button className="icon" aria-label="Сообщить о проблеме" aria-pressed={!!m.feedback&&m.feedback!=='Помогло'} onClick={()=>setReasons(!reasons)}><ThumbsDown size={16}/></button>
        {m.feedback&&<small>{m.feedback}</small>}
        {m.ticket?<small>В очереди · {m.ticket}</small>:<button className="flat" onClick={()=>setConfirm(!confirm)}><Headphones size={16}/>В поддержку</button>}
      </div>
      {reasons&&<div className="choices">{['Неверно','Устарело','Неполно','Не для моей роли','Долго'].map(x=><button key={x} onClick={()=>vote(x)}>{x}</button>)}</div>}
      {confirm&&<div className="confirm">Сохранить вопрос в локальной очереди поддержки? Его увидит методолог.<div className="choices"><button onClick={ticket}>Сохранить</button><button onClick={()=>setConfirm(false)}>Отмена</button></div></div>}
      {m.mode==='expired'&&<button className="flat" onClick={()=>send(m.question)}>Повторить вопрос <ArrowRight size={16}/></button>}
    </div>
  </article>
}

function App(){
  const [scope,setScope]=useState(null)
  const [me,setMe]=useState(null), [page,setPage]=useState('chat'), [mobile,setMobile]=useState(false)
  const [busy,setBusy]=useState(false),[draft,setDraft]=useState(''),[threads,setThreads]=useState([]),[chat,setChat]=useState([])
  const [source,setSource]=useState(null),[error,err]=useState(''),[waiting,setWaiting]=useState(''),[refresh,tick]=useState(0)
  const list=useRef(null)
  const thread=chat[0]?.thread
  function go(p){setPage(p);setMobile(false);err('')}
  function clear(){go('chat');setChat([]);setDraft('');setSource(null);setScope(null)}
  function askDoc(doc){clear();setScope({id:doc.id,title:doc.title})}
  const reload=async()=>{setMe(await api('me'));setThreads(await api('threads'))}
  async function login(profile){
    try{setBusy(true);await api('login',{profile});clear();await reload()}catch(e){err(e.message)}finally{setBusy(false)}
  }
  useEffect(()=>{reload().catch(e=>e.code===401?login('dataset'):err(e.message))},[])
  useEffect(()=>{if(!error)return;const t=setTimeout(()=>err(''),5500);return()=>clearTimeout(t)},[error])
  useEffect(()=>{
    const pane=list.current
    if(!pane)return
    pane.scrollTop=pane.scrollHeight
    const reply=pane.querySelector('article:last-child .aiHead')
    if(!waiting&&reply){
      const gap=reply.getBoundingClientRect().top-pane.getBoundingClientRect().top
      if(gap<20)pane.scrollTop+=gap-20
    }
  },[chat.length,waiting,page,thread])
  async function history(id){
    if(busy)return
    try{setBusy(true);const data=await api('threads/'+id);setChat(data);setScope(data.at(-1)?.scope||null);setDraft('');go('chat')}catch(e){err(e.message)}finally{setBusy(false)}
  }
  async function send(question){
    if(busy||!question.trim())return
    setWaiting(question);setBusy(true);setDraft('');err('')
    try{
      const data=await api('chat',{thread:thread||'',question,scope:scope?.id||''})
      setChat(old=>[...old,data]);setThreads(await api('threads'))
    }catch(e){setDraft(question);err(e.message);if(e.code===401)setMe(null)}
    finally{setWaiting('');setBusy(false)}
  }
  async function openSource(r){
    try{const item=await api(r.doc?'sources/'+r.doc+'/'+r.num:'docs/'+r.id);setSource({...item,focus:r.num})}catch(e){err(e.message)}
  }
  if(!me)return <div className="startup">{error||'Загружаем Инфоцентр…'} <button className="flat" onClick={()=>login('director')}>Войти в демо</button></div>
  const empty=!chat.length&&!waiting
  const composer=<Composer {...{send,busy,me,draft,setDraft,empty,scope,reset:clear}}/>
  const shared={me,openSource,err,refresh}
  return <div className="shell">
    {mobile&&<button className="scrim" onClick={()=>setMobile(false)} aria-label="Скрыть меню"/>}
    <aside className={mobile?'shown':''}>
      <div className="brand"><img src="/static/mark.svg" alt="" width="34"/>Инфоцентр</div>
      <button className="primary new" onClick={clear} disabled={busy}><Plus size={19}/>Новый диалог</button>
      <nav>{Object.entries(nav).filter(([id])=>id!=='system'||me.role==='editor').map(([id,[label,I]])=>
        <button key={id} className={page===id?'active':''} onClick={()=>go(id)} disabled={busy}><I size={19}/>{label}</button>)}</nav>
      <div className="recents"><small>Недавние диалоги</small>
        {!threads.length&&<p>Здесь появятся Ваши вопросы за эту сессию.</p>}
        {threads.map(t=><button disabled={busy} title={t.query} className={thread===t.thread&&page==='chat'?'selected':''} key={t.thread} onClick={()=>history(t.thread)}><MessageSquare size={15}/><span>{t.query}</span></button>)}
      </div>
      <Profile me={me} login={login} disabled={busy}/>
    </aside>
    <main>
      <header><button className="icon menu" aria-label="Меню" onClick={()=>setMobile(!mobile)}><Menu size={20}/></button>
        <span>{nav[page][0]}</span>
        {me.role==='dataset'?<div className="local" title="Справочный поиск по исходному архиву"><BookOpen size={16}/> Весь датасет</div>:
          <button className="local scopeLink" disabled={busy} onClick={()=>login('dataset')} title="Перейти в демо-профиль со всем архивом"><BookOpen size={16}/> Весь датасет</button>}
        {page==='chat'&&<button className="icon menu" disabled={busy} aria-label="Новый чат" onClick={clear}><Plus size={20}/></button>}
      </header>
      {page==='chat'?(empty?<div className="welcome scroller"><div className="intro">
        <Illustration/>
        <h1>{scope?'Что найти в документе?':'Чем помочь на смене?'}</h1>
        <p>{scope?'Ответ будет основан только на выбранном источнике.':me.demo?'Учебный режим без моделей. Выберите вопрос и откройте найденный раздел.':me.role==='dataset'?'Поиск по всему архиву, включая материалы на проверке и старые редакции.':'Найду ответ в регламентах и покажу нужные пункты.'}</p>
        {composer}
        <div className="examples"><small>Примеры вопросов</small>
          {(scope?[[FileText,'О чём этот документ?'],[ClipboardList,'Кто отвечает за выполнение процедуры?']]:me.demo?demoQuestions:me.role==='dataset'?datasetQuestions:me.role==='cashier'?cashQuestions:questions).map(([I,t])=><button key={t} onClick={()=>send(t)}><I size={19}/><span>{t}</span><ArrowUpRight size={17}/></button>)}
        </div>
      </div></div>:<>
        <div className="scroller" ref={list}><div className="dialogue" aria-live="polite">
          {chat.map(m=><Reply key={m.id} {...{m,err,openSource,send,busy}} latest={chat.at(-1)?.id===m.id} patch={props=>setChat(old=>old.map(x=>x.id===m.id?{...x,...props}:x))}/>)}
          {waiting&&<div><div className="mine">{waiting}</div><div className="aiHead"><img src="/static/mark.svg" width="27" alt=""/>Проверяю документы…</div><div className="skeleton"/></div>}
        </div></div>
        <footer>{composer}<small>Учебная база. Сверяйте действия с оригиналом документа.</small></footer>
      </>):<div className="scroller"><div className="page">
        {page==='docs'?<Library {...shared}/>:page==='stats'?<Stats {...shared}/>:<System {...shared}/>}
      </div></div>}
    </main>
    {source&&<Source key={source.id} source={source} me={me} askDoc={askDoc} close={()=>setSource(null)} onSave={async()=>{clear();await reload();tick(x=>x+1);go('docs')}}/>}
    {error&&<div role="alert" className="toast" onClick={()=>err('')}>{error}</div>}
  </div>
}
createRoot(document.getElementById('root')).render(<App/>)
