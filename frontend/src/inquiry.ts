/** 个人问题只使用当前本机资料库。临时查阅、留话和解释不写入正式阅读与作答。 */
import {computed, onScopeDispose, ref, shallowRef, triggerRef} from 'vue'
import {api, ApiError} from './api'
import {time} from './course'
import './inquiry.css'

export interface InquirySource {
  kind:string; title:string; quote?:string; section?:string; block?:number; seconds?:number; page?:number
  date?:string; issue?:string; channel?:string; version?:string; contentVersion?:string; fields?:string; domain?:string
  courseId?:string; lessonId?:string; courseTitle?:string; lessonTitle?:string; resourceId?:string
  videoId?:string; handoutId?:string; videoKey?:string; handoutKey?:string; materialId?:string; bookId?:string; questionId?:string
  noteId?:string; clipId?:string; labId?:string; bankId?:string; practiceId?:string; fileId?:string; inquiryId?:string
  author?:string; url?:string; mark?:string; question?:number; position?:number; offset?:number
}
export const inquiryStates={new:'刚刚记下',exploring:'正在探索',explained:'已有解释',verified:'已经验证'}
export const inquiryViews={all:'全部问题',recent:'最近探索',clues:'有新线索',explained:'已有解释',verify:'尚待验证',paused:'暂时放下',archived:'已归档'}
export const relations=['暂时无法判断','支持','质疑','提供反例','补充背景','说明前提','给出其他解释']
export const natures=['未知','原始研究','官方资料','教材','课程讲解','教学演示','二次转述','个人观察','个人实验','他人观点','AI 辅助解释']
export const sourceKinds:Record<string,string>={daily:'每日阅读',lesson:'课堂',lab:'实验',material:'学习资料',book:'教材',
  practice:'练习',quiz:'随堂练习',note:'个人笔记',assistant:'本地问答',personal:'个人记录',demo:'教学演示',external:'外部来源'}
export interface InquirySummary {
  id:string; title:string; initial:string; draft:string; draftReason:string; draftUncertain:string; draftEvidenceIds:string[]
  next:string; nextDone:boolean; status:keyof typeof inquiryStates; pinned:boolean; paused:boolean; archived:boolean
  source:InquirySource|null; createdAt:string; updatedAt:string; revision:number; evidenceCount:number; clueCount:number
  current:string; snippet:string
}
export interface InquiryEvidence {
  id:string; source:InquirySource; relation:string; nature:string; note:string; upstream:string; createdAt:string; removed:boolean
}
export interface InquiryVersion {
  id:string; text:string; reason:string; uncertain:string; evidenceIds:string[]; createdAt:string; kind:'explain'|'recall'
}
export interface InquiryCheck {
  id:string; text:string; basis:string; verified:boolean; evidenceIds:string[]; createdAt:string
}
export interface InquiryClue {
  id:string; inquiryId:string; title:string; source:InquirySource; reason:string; kind:string; level:'strong'|'candidate'
  state:'new'|'seen'|'later'|'dismissed'|'muted'|'added'; createdAt:string; updatedAt:string
  current:string; initial:string; origin:InquirySource|null
}
export interface InquiryDetail extends InquirySummary {
  generation:string; evidence:InquiryEvidence[]; versions:InquiryVersion[]; checks:InquiryCheck[]; clues:InquiryClue[]
  related:{id:string;title:string;revision:number;relation:'parent'|'child'|'related'|'merged'|'mergedInto'}[]; trail:InquirySource[]
}
export interface InquiryPreferences {
  revision:number; enabled:boolean; home:boolean; daily:boolean; history:boolean; solved:boolean; hideInFocus:boolean; encounters:boolean
}
export interface InquiryReminder {
  id:string; source:InquirySource; next:string; nextDone:boolean; revision:number; createdAt:string; updatedAt:string
}
export type InquiryMode='list'|'detail'|'recall'|'compare'
export type CaptureMode='new'|'evidence'|'note'
export interface CaptureOptions {
  // 只控制课堂摘录的呈现，保存在问题中的精确位置仍来自 InquirySource。
  classroom?:{unit:number;lesson:number;pdf:boolean}
  title?:string; questionId?:string; thought?:string; onClose?:()=>void; parentId?:string; relatedId?:string
  relation?:string; nature?:string; onSaved?:(detail:InquiryDetail)=>void
}
interface Capture {source?:InquirySource; mode:CaptureMode; options:CaptureOptions; instant?:boolean}
interface Preview {source:InquirySource; clue?:InquiryClue; questionId?:string}
export interface InquiryPreview {
  source:InquirySource; available:boolean; changed:boolean; notice:string; before:string; paragraph:string; after:string; body:string
}
type Params=Record<string,string|number|boolean|undefined>
type Session={generation:string; blocked:boolean; open:(id:string,mode:InquiryMode)=>void; source:(s:InquirySource)=>void; message:(text:string)=>void}
const session=shallowRef<Session>()
export const inquiryUpdates=ref(0)
export const inquiryClueUpdates=ref(0)
export const inquiryReady=computed(()=>!!session.value?.generation&&!session.value.blocked)
export const inquiryGeneration=computed(()=>session.value?.generation||'')
export const inquiryFocus=shallowRef<{id:string;title:string}>()
export const inquiryCapture=shallowRef<Capture>()
export const inquiryPreview=shallowRef<Preview>()
export const inquiryDialogOpen=computed(()=>!!inquiryCapture.value||!!inquiryPreview.value)
export const inquiryListState=shallowRef<{filters:Params;scroll:number;page:number;compact:boolean;advanced:boolean;selected:string}>()
export const recallSelection=ref<{day:string;keys:string[];cursor:number;reviewed:string[];scope:string;drafts?:Record<string,string>}>()
type EvidencePosition={drawer?:boolean;sideTop?:number}
export const inquiryBack=shallowRef<({id:string;mode:InquiryMode;scroll:number}&EvidencePosition)[]>([])
export const inquiryJournalState=shallowRef<{fromDay:string;toDay:string;period:'week'|'month'|'custom';scroll:number;view:'journal'|'works'|'reminders';limit:number;query?:string;selected?:string[];includeLearning?:boolean;includeNotes?:boolean;activityLimit?:number}>()
export type ComparisonView={
  candidate?:InquirySource;selections:Record<string,string>;offsets:Record<string,number>
  trail:InquirySource[];returnTop:number;fromExplore:boolean
}
export const inquiryPosition=shallowRef<{id:string;scroll:number;panel:string;left:string;right:string;side:number;comparison?:ComparisonView}&EvidencePosition>()
export const inquiryUndo=shallowRef<{detail:InquiryDetail;evidenceId:string}>()
export const inquirySaved=shallowRef<InquiryDetail>()
export const endInquiryFocus=()=>{inquiryFocus.value=undefined}

/** 同一资料库的临时考试锁只暂停访问，保留未提交的输入和待核对的原请求。 */
export function bindInquirySession(next?:Session){
  if(next&&session.value&&next.generation===session.value.generation){
    session.value.blocked=next.blocked
    triggerRef(session)
    return
  }
  if(!next||next.generation!==session.value?.generation){
    inquiryCapture.value=undefined
    inquiryPreview.value=undefined
    inquiryListState.value=undefined
    recallSelection.value=undefined
    inquiryBack.value=[]
    inquiryJournalState.value=undefined
    inquiryPosition.value=undefined
    inquiryUndo.value=undefined
    inquirySaved.value=undefined
    endInquiryFocus()
  }
  session.value=next
}
export function inquiryMessage(message:string){session.value?.message(message)}
function allowed(){
  if(inquiryReady.value)return true
  inquiryMessage(session.value?.blocked?'考试进行中，交卷后可继续查看个人问题。':'正在连接本机资料库，请稍后再试。')
  return false
}
export function openInquiry(id='',mode:InquiryMode='detail'){
  if(allowed())session.value?.open(id,id?mode:'list')
}
export function openInquiryClues(id:string){
  if(!allowed())return
  inquiryPosition.value={id,scroll:0,panel:'clues',left:'',right:'',side:0}
  session.value?.open(id,'detail')
}
export function openInquirySource(source:InquirySource){
  if(allowed())session.value?.source(source)
}
export function captureInquiry(source?:InquirySource,mode:CaptureMode='new',options:CaptureOptions={}){
  if(!allowed()||inquiryCapture.value){options.onClose?.();return}
  inquiryCapture.value={source:source&&{...source},mode,options}
}
export function markInquiry(source:InquirySource,options:CaptureOptions={}){
  if(!allowed()||inquiryCapture.value){options.onClose?.();return}
  inquiryCapture.value={source:{...source},mode:'new',options,instant:true}
}
export function previewInquiryClue(clue:InquiryClue){
  if(allowed())inquiryPreview.value={source:clue.source,clue,questionId:clue.inquiryId}
}
export function previewInquirySource(source:InquirySource,questionId?:string){
  if(allowed())inquiryPreview.value={source,questionId}
}
export function sourcePlace(source?:InquirySource|null){
  if(!source)return '随手记下'
  return [...new Set([source.date,source.issue&&'第 '+source.issue+' 篇',source.courseTitle,source.title,source.section,
    source.clipId&&source.mark,
    source.seconds!=null?time(source.seconds):'',source.page?'第 '+source.page+' 页':'',source.question?'第 '+source.question+' 题':''].filter(Boolean))].join(' · ')
}
/** 与 App.followSource 的可打开目标一致。每日文章还需在预览中核对原段。 */
export function canOpenInquirySource(source:InquirySource){
  if(source.kind==='daily')return !!(source.channel&&source.date&&source.issue&&source.mark!=='随手记')
  return source.kind!=='personal'&&!!(source.kind==='demo'||source.courseId&&source.lessonId||
    source.kind==='assistant'&&source.questionId||source.materialId||source.bookId||source.bankId)
}
export function inquirySourceAction(source:InquirySource){
  if(!canOpenInquirySource(source))return '查看记录'
  return source.kind==='daily'?'查看原文':'打开来源'
}
export function sourceKey(source:InquirySource){
  if(source.kind==='daily')return JSON.stringify(['daily',source.channel,source.date,source.issue])
  if(source.courseId&&source.lessonId)return JSON.stringify(['lesson',source.courseId,source.lessonId])
  for(const key of ['inquiryId','materialId','bookId','questionId','noteId','fileId','url'] as const)
    if(source[key])return JSON.stringify([key,source[key]])
  return JSON.stringify([source.kind,source.title])
}
export function samePassage(a:InquirySource,b:InquirySource){
  const quote=(s:InquirySource)=>(s.quote||'').replace(/\s+/g,'')
  if(sourceKey(a)!==sourceKey(b)||quote(a)!==quote(b))return false
  const keys:(keyof InquirySource)[]=['noteId','clipId','questionId','question','resourceId','videoId','handoutId','videoKey','handoutKey','seconds','page']
  if(!quote(a))keys.push('section','block','position','offset')
  return keys.every(k=>(a[k]??'')===(b[k]??''))
}
const calendar=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'})
export const inquiryDay=(date:Date|string=new Date())=>calendar.format(new Date(date))
export const inquiryDate=(date:string)=>date?inquiryDay(date).replaceAll('-','.'):''
export function inquiryError(error:unknown){
  if(error instanceof ApiError){
    if(error.dataChanged)return '资料库已经切换。请重新打开知习，再查看当前资料。'
    if(error.status===409)return '这条记录已在别处更新。输入仍在这里，请先核对最新版。'
    if(!error.responseComplete||!error.status||error.status>=500)return '暂时无法核对本机数据，请检查本机服务后重试。'
    if(error.status===422)return '有内容超出允许范围，请检查文字长度和来源信息。'
    if(error.message.length<220&&/[\u4e00-\u9fff]/.test(error.message)&&!/[{}\n]/.test(error.message))return error.message
  }
  if(error instanceof InquiryNotice)return error.message
  return '暂时无法完成，请稍后重试。'
}
export class InquiryNotice extends Error {}
const guards=new Set<()=>Promise<void>>()
export function guardInquiryExit(fn:()=>Promise<void>){
  guards.add(fn)
  onScopeDispose(()=>guards.delete(fn))
}
export async function flushInquiries(){
  for(const guard of [...guards])await guard()
}
function queryString(params:Params){
  const query=new URLSearchParams()
  for(const [key,value] of Object.entries(params))if(value!==undefined&&value!=='')query.set(key,String(value))
  return query.size?'?'+query:''
}
async function request<T>(path:string,body?:object,signal?:AbortSignal){
  const owner=session.value
  if(!owner?.generation||owner.blocked)throw new InquiryNotice('当前暂时不能读取个人问题。')
  const value=await api<T>('/inquiries'+path,body===undefined?undefined:{...body,generation:owner.generation},signal)
  if(owner!==session.value||(value&&typeof value==='object'&&'generation' in value&&value.generation!==owner.generation))
    throw new InquiryNotice('资料库已切换，请重新打开当前页面。')
  return value
}
type InquiryPage={generation:string;total:number;items:InquirySummary[];preferences:InquiryPreferences}
export function listInquiries(params:Params={},signal?:AbortSignal){return request<InquiryPage>(queryString(params),undefined,signal)}
export interface Encounter {
  id:string;kind:'inquiry'|'clip'|'hint';title:string;date:string;source?:InquirySource;hasSource?:boolean;clues?:boolean
}
export function getEncounter(courseId:string|undefined,shown:string|undefined,signal:AbortSignal){
  return request<{generation:string;item:Encounter|null}>('/encounter'+queryString({courseId,shown}),undefined,signal)
}

export function getInquiry(id:string,signal?:AbortSignal){return request<InquiryDetail>('/'+encodeURIComponent(id),undefined,signal)}
export async function searchInquiries(q:string,signal?:AbortSignal,offset=0,limit=40){
  return (await listInquiries({q,view:'any',offset,limit},signal)).items
}
export function searchInquirySources(q:string,signal?:AbortSignal,offset=0,limit=40){
  return request<{generation:string;total:number;items:InquirySource[]}>('/search'+queryString({q,offset,limit}),undefined,signal)
}
export function listInquiryClues(params:Params,signal?:AbortSignal){
  return request<{generation:string;items:InquiryClue[];preferences:InquiryPreferences}>('/clues'+queryString(params),undefined,signal)
}
export async function changeClue(clue:InquiryClue,state:'seen'|'later'|'dismissed'|'muted'|'new'){
  await request('/clues',{inquiryId:clue.inquiryId,id:clue.id,state})
  inquiryUpdates.value++
  inquiryClueUpdates.value++
}
export function readInquirySource(source:InquirySource,signal?:AbortSignal){
  return request<InquiryPreview>('/preview',{source},signal)
}
export function saveInquiryPreferences(preferences:InquiryPreferences){
  return request<InquiryPreferences>('/preferences',preferences)
}
export async function listInquiryReminders(signal?:AbortSignal){
  return (await request<{generation:string;items:InquiryReminder[]}>('/reminders',undefined,signal)).items
}
export type RecallBank={bankId:string;weak:number;roundId?:string;roundTotal:number;roundRemaining:number}
export async function recallBanks(signal?:AbortSignal){
  return (await request<{generation:string;banks:RecallBank[]}>('/recall',undefined,signal)).banks
}
export async function weeklyInquiries(fromDay:string,toDay:string,signal?:AbortSignal){
  return (await request<{generation:string;items:InquiryDetail[]}>('/weekly'+queryString({fromDay,toDay}),undefined,signal)).items
}
export function notifyInquirySaved(detail:InquiryDetail){
  // 后续修订已经改变记录的版本，旧提示不再持有可直接撤销的回执。
  const undo=inquiryUndo.value
  if(undo?.detail.id===detail.id&&undo.detail.revision<detail.revision)inquiryUndo.value=undefined
  inquirySaved.value=detail
  if(inquiryFocus.value?.id===detail.id)inquiryFocus.value={id:detail.id,title:detail.title}
  inquiryUpdates.value++
}

/** 未收到回执时冻结原请求。重试沿用原操作标识，防止多建解释或重复存证。 */
export function inquiryWriter<T extends InquiryDetail|InquiryReminder=InquiryDetail>(path:''|'/reminders'=''){
  const busy=ref(false),unknown=ref(false),conflict=ref(false),error=ref('')
  let pending:Record<string,unknown>|undefined,owner:Session|undefined
  let running:Promise<T>|undefined
  function run(body?:Record<string,unknown>):Promise<T>{
    if(running)return Promise.reject(new InquiryNotice('上一项操作仍在保存。'))
    if(!inquiryReady.value)return Promise.reject(new InquiryNotice('当前已暂停编辑，原来的输入仍保留。'))
    if(body){
      if(pending)return Promise.reject(new InquiryNotice('上次保存的结果还未确认，请先核对。'))
      owner=session.value
      pending=JSON.parse(JSON.stringify({...body,requestId:crypto.randomUUID()}))
    }
    if(!pending||owner!==session.value)return Promise.reject(new InquiryNotice('资料库已切换，请重新打开当前页面。'))
    error.value='';busy.value=true;conflict.value=false
    running=request<T>(path,pending).then(value=>{
      pending=undefined;unknown.value=false
      if('evidence' in value)notifyInquirySaved(value)
      else inquiryUpdates.value++
      return value
    }).catch((cause:unknown)=>{
      unknown.value=cause instanceof ApiError&&(!cause.responseComplete||!cause.status||cause.status>=500)
      conflict.value=cause instanceof ApiError&&cause.status===409
      if(!unknown.value)pending=undefined
      error.value=unknown.value?'未收到完整的保存回执。请核对本次保存，重试不会重复记录。':inquiryError(cause)
      throw new InquiryNotice(error.value)
    }).finally(()=>{busy.value=false;running=undefined})
    return running
  }
  async function settled(){
    if(running)await running
    if(unknown.value||conflict.value)throw new InquiryNotice(error.value)
  }
  return {busy,unknown,conflict,error,run,settled}
}
