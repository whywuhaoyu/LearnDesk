/** 每日文章、逐题作答和基于真实记录的学习反馈。未提交的内容不推断为错误。
 * @author why
 */
import {api,ApiError} from './api'
import {renderMaterialMarkdown} from './materials'
import type {InquirySource} from './inquiry'

export type DailyTab='read'|'quiz'|'result'|'recall'
export type DailyMatch={
  kind:'body'|'note'|'clip'|'thought'|'metadata';snippet:string;section?:string;quote?:string;clipId?:string
  version?:string;contentVersion?:string;block?:number
}
export type DailyLocator=Partial<DailyMatch>&{query?:string;question?:number}
export type DailyTarget={
  date:string;issue:string;channel:string;tab:DailyTab;question?:number;panel?:'notes'|'outline'|'display'
  locate?:DailyLocator;preview?:boolean;focused?:boolean;minutes?:number
  // 仅用于返回临时查阅的位置。不作为正式进度，也不写入浏览器存储。
  temporary?:{anchor:Anchor|null;offset:number;percent:number;contentVersion?:string}
  trail?:DailyTarget[]
}
export type Reflection=''|'understood'|'deeper'|'unsure'
export type RecallResult='again'|'effort'|'easy'
export type Review={due:string;last:string;result:RecallResult|'';count:number}
export type Anchor={section:string;block:number;ratio:number}
export type Clip=Omit<Anchor,'ratio'>&{id:string;quote:string;thought:string;version?:string;contentVersion?:string}
type Evidence={first:'correct'|'wrong'|'assisted'|'previous'|'';hints:number;revealed:boolean;attempts:number;correct:boolean|null;lastAt?:string;title?:string;skipped?:boolean}
type Connection={date:string;issue:string;title:string;text:string;backlink?:boolean}
type Publication={
  principle:string;disciplines:string[];domain:string;lead:string;words:number;related:Connection[]
}
type Personal={percent:number;favorite:boolean;reflection:Reflection;review?:Review;recall?:string}
export type ShelfFilters={configure?:boolean;query:string;field:string;state:string;month:string;limit:number;profileView:string;profileDays:number;profileLimit:number;profileEntry?:string;profileReturn?:{record:string;recordLimit:number;subjectLimit:number};returnIssue:string;returnDate:string;returnTop?:number;channel?:string}
export const emptyFilters=():ShelfFilters=>({query:'',field:'',state:'',month:'',limit:24,profileView:'recent',profileDays:30,profileLimit:12,profileEntry:'',profileReturn:undefined,returnIssue:'',returnDate:'',returnTop:undefined,channel:undefined})
export const domains=Object.fromEntries(Array.from('ABCDEFGHIJKLMNOPQRST',(code,i)=>[code,[
  '宇宙与基础科学','地球与自然环境','生命与自然世界','人体与大脑','数学与形式思维','历史与文明','考古与人类学',
  '哲学与思想','心理与行为','社会与制度','经济与商业','艺术与审美','文学与语言','工程与工业文明','日常生活中的知识',
  '地理与世界文化','科学方法与知识如何产生','复杂系统与交叉学科','计算机与数字文明','尚未解决的问题与人类认知边界'
][i]])) as Record<string,string>
export const recallLabels={again:'还想再看',effort:'有些费力',easy:'独立想起'}
export const reflections={unsure:'还有疑问',deeper:'想深入',understood:'我理解了'}
export const fieldNames=(item:DailyItem)=>[...new Set([domains[item.domain],...(item.disciplines||[]),...(item.fields||'').split('×').map(f=>f.trim())].filter(Boolean))]
export type Cover='rings'|'sound'|'book'
export type DailyItem=Publication&Personal&{
  date:string;issue:string;channel:string;title:string;fields:string;minutes:string;cover?:Cover
  available:boolean;ready:boolean;read:boolean;opened:boolean;started:boolean;done:boolean
  answered:number;noted:boolean;note?:string;clips?:Clip[];clipCount:number;updatedAt:string;judgments:string[];evidence:Evidence[]
  match?:DailyMatch;inquiryCount?:number;revision?:number;version?:string;contentVersion?:string
}
export type DailyIndex={
  generation?:string
  today:string;source:string;feedback:boolean;notice:string;items:DailyItem[]
  resume?:DailyItem;due?:DailyItem;short?:DailyItem
  connection?:{first:string;second:string;text:string}
  practice?:{issue:string;steps:Attempt[]}
}
export type Step='submit'|'hint'|'pass'|'reveal'
export type Fact={
  id:string;action:Step;answer:string;correct:boolean|null;attempt:number;at:string
  hints:number;revealed:boolean;shared:boolean;previous?:boolean
}
type Attempt={draft:string;events:Fact[]}
export type DailyQuestion=Attempt&{
  title:string;options:string[];hints:string[];answer?:string;explanation?:string
}
export type Progress=Personal&{
  anchor:Anchor|null;clips:Clip[]
  revision:number;questions:DailyQuestion[];cursor:number;feedback:boolean
  delivery:'local'|'pending'|'received'|'failed'|'conflict';note:string;offset:number;read:boolean;unfolded:boolean;guess:number|null
}
export type DailyArticle=Progress&Publication&{
  version:string;contentVersion?:string;channel:string;date:string;issue:string;title:string;fields:string;minutes:string;cover?:Cover
  generation:string;difficulty:number|null;intro:string;pause:string;guesses:string[];body:string;original:string;links:Record<string,string>
  images:Record<string,string>;navigation?:Record<string,{date:string;issue:string}>
}

export function dailyIndex(history=false,q='',signal?:AbortSignal){
  const query=new URLSearchParams()
  if(history)query.set('history','true')
  if(q.trim())query.set('q',q.trim())
  return api<DailyIndex>('/daily'+(query.size?'?'+query:''),undefined,signal)
}
/**
 * 按归档时长和实际阅读位置估算余量，避免把范围、小时等不明确的值当成分钟。
 * @param item 当前归档及本机阅读摘要
 * @return 向上取整的剩余分钟数，无法估计时返回 null
 * @author why
 * @date 2026/12/26
 */
export function remainingMinutes(item:DailyItem){
  const minutes=Number(item.minutes?.match(/^(?:约\s*)?(\d{1,4})\s*分钟?$/)?.[1])
  return minutes>0?Math.max(1,Math.ceil(minutes*(1-(item.read?0:item.percent||0)/100))):null
}
export function dailyError(error:unknown){
  if(error instanceof ApiError){
    if(!error.responseComplete||!error.status||error.status>=500)return '暂时无法核对本机数据，请稍后再试。'
    if(error.status===422)return '有内容超出允许范围，请核对输入的长度。'
  }
  return error instanceof Error&&error.message.length<220&&/[\u4e00-\u9fff]/.test(error.message)&&!/[{}\n]/.test(error.message)
    ?error.message:'每日阅读暂时无法完成这一步，请稍后再试。'
}
export const dimensions=['辨别机制','陌生迁移','适用边界']
export const dateLabel=(day:string)=>day.slice(0,4)+' 年 '+Number(day.slice(5,7))+' 月 '+Number(day.slice(8))+' 日'
export const dailyState=(item:DailyItem)=>[
  item.read?'已读':item.opened?(item.percent?'读到 '+item.percent+'%':'已打开'):'未读',
  !item.ready?'仅原文':item.done?'可回看':item.answered?'已答 '+item.answered+'/3':item.started?'检验中':'未检验'
].filter(Boolean).join(' · ')
export const nextTab=(item:DailyItem):DailyTab=>item.ready&&item.started?item.done?'result':'quiz':'read'
export const homeTab=(item:DailyItem):DailyTab=>item.done&&!item.read?'read':nextTab(item)
export const nextLabel=(item:DailyItem,tab=nextTab(item))=>tab==='result'?'查看反馈':tab==='quiz'?'继续检验':item.read?'重读文章':item.opened?'继续阅读':'开始阅读'
export const dailyAction=(item:DailyItem,tab:DailyTarget['tab'])=>[item.channel,item.date,item.issue,tab].join('/')
export const target=(item:DailyItem,tab=nextTab(item)):DailyTarget=>({date:item.date,issue:item.issue,channel:item.channel,tab})
export const matchLabels={body:'正文',note:'随手记',clip:'摘录',thought:'个人想法',metadata:'标题与主题'}
export function clipMark(version?:string,current?:string){
  return !version?'旧摘录（原版本未知）':version===current?'文章摘录':'修订前的摘录'
}
export function clipLocator({id,quote,section,block,version,contentVersion}:Clip){
  return {clipId:id,quote,section,block,version,contentVersion}
}
/** 命中摘录或想法时沿用摘录的原句与版本。个人想法不能作为当前原文。 */
export function dailyMatchSource(item:DailyItem):InquirySource|undefined{
  if(!item.available||!item.version)return
  const {title,date,issue,channel,version,contentVersion,fields,domain,match}=item
  const base={kind:'daily',title,date,issue,channel,version,contentVersion,fields,domain}
  if(match?.clipId)return {...base,clipId:match.clipId,section:match.section,quote:match.quote,block:match.block,
    version:match.version,contentVersion:match.contentVersion,mark:clipMark(match.contentVersion,contentVersion)}
  return {...base,section:match?.section,quote:match?.kind==='body'?match.quote:undefined}
}
/** 搜索回查不覆盖正在阅读的段落。随手记和摘录另开笔记栏，检索文字不并入正式记录。 */
export function searchTarget(item:DailyItem,query:string):DailyTarget{
  const locate={version:item.version,contentVersion:item.contentVersion,...item.match,query:query.trim()}
  const notes=locate.kind==='note'||locate.kind==='clip'||locate.kind==='thought'
  return {...target(item,'read'),preview:true,locate,panel:notes?'notes':undefined}
}
export const durationLabel=(value:string)=>/^\d{1,4}\s*分钟?$/.test(value)?'约 '+value:value

export function verdict(q:Attempt){
  const e=q.events.at(-1)
  if(e?.correct){
    if(e.revealed)return '解析后答对'
    if(e.hints)return '提示后答对'
    if(e.previous)return '恢复后答对'
    return e.attempt===1&&q.events.length===1?'独立答对':'重试答对'
  }
  if(q.draft)return '草稿'
  if(!e)return '未作答'
  return {hint:'已看提示',pass:'暂时不会',reveal:'已看解析',submit:e.revealed?'解析后仍错':'再想想'}[e.action]
}

export function trail(q:DailyQuestion){
  const lines=q.events.map(e=>{
    if(e.action==='pass')return '暂时不会'
    if(e.action==='hint')return '查看提示 '+e.hints
    if(e.action==='reveal')return '查看解析'
    const how=e.revealed?'解析后':e.hints?'提示后':'无提示'
    return (e.previous?'恢复后作答 ':e.attempt===1?'首答 ':'第 '+e.attempt+' 次 ')+e.answer+'（'+how+'，'+(e.correct?'对':'错')+'）'
  })
  if(q.draft)lines.push('草稿 '+q.draft)
  return lines.join(' → ')||'还没有提交。'
}

export function advice(qs:Attempt[]){
  if(qs.every(q=>!q.events.length))return '有作答后，再根据独立完成和需要提示的部分，决定下次练什么。'
  if(qs.every(q=>verdict(q)==='独立答对'))return '下次在同一领域少给一步引导。等换个场景也能独立完成，再考虑增加难度。'
  const weak=qs.findIndex(q=>q.events.length&&verdict(q)!=='独立答对')
  if(weak<0)return '已有的独立首答都正确。其余题目暂不下结论，下一次继续探索不同领域。'
  if(qs[weak].events.at(-1)?.previous)return '恢复备份前已经接触过这道题。暂不判断能否独立完成，下次换个场景再试一次。'
  return [
    '先把观察到的现象和背后的解释分开，下次换个例子，再判断哪种证据能区分两种解释。',
    '下次换一个陌生场景，先自己找出哪些条件与原题相同，需要时再看提示。',
    '下次改变一个关键条件，先判断原来的结论是否仍然成立，再找支持判断的证据。'
  ][weak]+(qs[weak].events.some(e=>e.revealed)?' 看过解析的部分，换个例子独立再试一次。':' 先保持这个领域的难度。')
}

/** 只把已登记的同系列文章转换成内部跳转。其他链接沿用资料阅读器的限制。 */
export function renderDaily(text:string,links:Record<string,string>,images:Record<string,string>={}){
  const pictures:string[]=[]
  text=text.replace(/!\[([^\]\n]*)\]\(([^()\n]+)\)/g,(_,label:string,path:string)=>{
    let name:string
    try{name=decodeURIComponent(path)}catch{return label}
    const url=images[name]
    if(typeof url!=='string'||!url.startsWith('/api/daily/'))return label||'图片暂不可用'
    pictures.push(url)
    return '['+(label||'正文插图')+'](#daily-picture-'+pictures.length+')'
  })
  const safe=text.replace(/\]\(([^()\n]+\.md)\)/g,(match,path:string)=>{
    if(path==='../00-每日阅读.md')return '](#daily-index)'
    let name:string
    try{name=decodeURIComponent(path)}catch{return match}
    const issue=links[name]
    return typeof issue==='string'&&/^\d{3,6}$/.test(issue)?'](#daily-'+issue+')':match
  })
  const html=renderMaterialMarkdown(safe)
  if(!pictures.length)return html
  const root=document.createElement('template')
  root.innerHTML=html
  for(const a of Array.from(root.content.querySelectorAll<HTMLAnchorElement>('a[href^="#daily-picture-"]'))){
    const url=pictures[Number(a.hash.slice('#daily-picture-'.length))-1]
    if(!url)continue
    const image=document.createElement('img')
    image.src=url;image.alt=a.textContent||'正文插图';image.tabIndex=0
    image.setAttribute('role','button');image.setAttribute('aria-label','放大查看 · '+image.alt)
    image.decoding='async';image.loading='lazy'
    a.replaceWith(image)
  }
  return root.innerHTML
}
