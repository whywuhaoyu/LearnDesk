import type {Answer,Question} from './types'

export const playbackRates=[.5,.75,1,1.25,1.5,1.75,2]
export function playbackRate(){
  const rate=Number(localStorage.getItem('learndesk.playback-rate'))
  return playbackRates.includes(rate)?rate:1
}

export const templates={video:'视频课程',practice:'技术实战',reading:'阅读研习',exam:'题库备考',custom:'自定义'}
export type Template=keyof typeof templates
export type View='today'|'courses'|'practice'|'library'|'history'|'settings'|'edit'|'import'|'class'|'daily'|'inquiry'
export type Tool='guide'|'notes'|'quiz'|'lab'|'outline'
export interface Subject{id:string;title:string;template:Template;position:number;archived:number}
export interface Resource {
  id:string;title:string;kind:'video'|'article'|'pdf'|'text'|'material'|'book'
  ref_version?:string;media_url?:string;media_error?:string
  url?:string;file?:string;ref?:string;text?:string;page?:number;author?:string;access?:string;primary?:boolean
}
export interface Lesson {
  id:string;title:string;goal:string;prerequisite?:string;guide:string;example:string;minutes:number
  code?:string;lab:boolean;action:string;expected?:string;hints:string[];check:string;mistake?:string
  resources:Resource[];questions:Question[];bank_ids:string[];question_ids:string[]
  diagram?:{left:string;right:string;label:string}
}
export interface Unit {id:string;title:string;stage:string;lessons:Lesson[]}
export interface Course {id:string;title:string;subject:string;subject_id:string;author:string;version:number;template:Template;units:Unit[];archived:boolean;revision:number}
export interface Target {course_id:string;lesson_id:string}
export interface Point extends Target {
  tab?:Tool;resource?:string;suggested?:boolean;question?:string;note?:string;bookmark?:boolean;review?:boolean
  context?:{panel:boolean;expanded:boolean;filter:string;scroll:number;selection?:[number,number]}
  revisit?:{videoId?:string;videoKey?:string;handoutKey?:string;seconds?:number;handoutId?:string;page?:number}
}
export interface StudyPosition {
  resource_id:string;seconds:number;handout_id:string;page:number
}
export interface DraftAnchor extends StudyPosition {
  id:string;resource_id_key?:string;handout_id_key?:string;handout_kind?:Resource['kind']
}
export interface LessonNote extends DraftAnchor {
  body:string;updated_at:string
}
export interface Attempt {
  id?:string;submitted?:boolean;review?:boolean;answer?:Answer;question?:Question;correct?:boolean|null
  source?:string;handout?:string;seconds?:number;bookmarks?:Record<string,number>
  mastery?:'learning'|'familiar'|'mastered'|null;created_at?:string
  hint_count?:number;viewed_reference?:boolean;attempt_number?:number;self_rated?:boolean
}
export interface Result{result:string;reflection:string;completed:boolean;updated_at?:string}
export interface LessonState {
  done:boolean;starred:boolean;note_draft?:string;note_draft_anchor?:DraftAnchor;revision:number;tab:Tool;source:string;handout?:string
  positions:Record<string,number>;bookmarks:Record<string,number>;pages?:Record<string,number>
  notes:LessonNote[];practice:Record<string,Attempt>;lab?:Result;cursor?:string
}
export interface RecordRow extends Target,LessonState{title:string;updated_at:string;resource_keys:Record<string,string>}
export interface ResumeMaterial {
  kind:'document'|'note'|'video'|'book';id:string;title:string;page:number|null;seconds:number|null
}
export interface DeskData {
  generation:string;subjects:Subject[];courses:Course[];records:RecordRow[]
  last_material?:ResumeMaterial|null
  active:Target|null;exam:{id:string;bank_id:string}|null
}
export interface Detail {lesson:Lesson;course_revision:number;record:LessonState;questions:Record<string,Question>;resource_keys:Record<string,string>}
export const emptyData=():DeskData=>({generation:'',subjects:[],courses:[],records:[],active:null,exam:null})
export const uid=()=>crypto.randomUUID()
export const lessons=(course?:Course)=>course?.units.flatMap(u=>u.lessons)||[]
export const activeCourses=(data:DeskData)=>data.courses.filter(c=>!c.archived&&data.subjects.some(s=>!s.archived&&s.id===c.subject_id))
export const time=(s=0)=>[...(s>=3600?[Math.floor(s/3600)]:[]),Math.floor(s/60)%60,Math.floor(s%60)].map(n=>String(n).padStart(2,'0')).join(':')
export function noteLocation(note:DraftAnchor){
  return {videoId:note.resource_id||undefined,videoKey:note.resource_id_key,seconds:note.resource_id?note.seconds:undefined,
    handoutId:note.handout_id||undefined,handoutKey:note.handout_id_key,page:note.handout_id?note.page:undefined}
}
export function notePoint(target:Target,note:LessonNote):Point{
  return {course_id:target.course_id,lesson_id:target.lesson_id,note:note.id,tab:'guide',revisit:noteLocation(note)}
}
export function notePlace(note:DraftAnchor,lesson?:Lesson){
  const kind=note.handout_kind||lesson?.resources.find(r=>r.id===note.handout_id)?.kind
  const place=kind==='pdf'?'第 '+note.page+' 页':kind==='article'||kind==='text'?'原文位置':'本节资料'
  return [note.resource_id?time(note.seconds):'',note.handout_id?place:''].filter(Boolean).join(' · ')||'本节笔记'
}
export function attemptContext(a:Attempt){
  const items=[]
  if(a.attempt_number)items.push(a.attempt_number===1?'首答':'第 '+a.attempt_number+' 次作答')
  if(a.hint_count)items.push('看过 '+a.hint_count+' 条提示')
  if(a.viewed_reference)items.push('看过参考')
  if(a.self_rated)items.push('已自评')
  return items.join(' · ')
}
export function parseTime(t:string){
  const parts=t.trim().split(/[:：]/)
  if(parts.length>3||parts.some((n,i)=>!/^\d+$/.test(n)||i>0&&Number(n)>59))return null
  const seconds=parts.reduce((total,n)=>total*60+Number(n),0)
  return seconds<=864000?seconds:null
}
export const position=(data:DeskData,c?:Course,l?:Lesson)=>data.records.find(r=>r.course_id===c?.id&&r.lesson_id===l?.id)
export const entry=(course:Course,lesson:Lesson,tab?:Tool):Point=>({course_id:course.id,lesson_id:lesson.id,tab})
/** 主卡与按时长建议进入同一处未完成的作答或实验。手动选定的工具优先。 */
export function continueLesson(course:Course,lesson:Lesson,record?:RecordRow):Point{
  const draft=Object.entries(record?.practice||{}).find(([,v])=>v.answer&&!v.submitted)
  if(draft)return {...entry(course,lesson,'quiz'),question:draft[0]}
  if(lesson.lab&&record?.lab&&!record.lab.completed&&record.tab==='lab')return entry(course,lesson,'lab')
  return entry(course,lesson)
}
/** 从课程记录中选择续学小节。每日阅读单独保存，不占用课程续学位置。
 * @param data 当前课程与学习记录
 * @param c 正在进入的课程
 * @return 最近未完成的小节，全部完成后优先重开上次的小节
 * @author why
 * @date 2026/12/25
 */
export function firstLesson(data:DeskData,c:Course){
  const ordered=lessons(c)
  const last=data.active?.course_id===c.id?data.active:data.records.find(r=>r.course_id===c.id)
  const previous=ordered.find(x=>last?.lesson_id===x.id)
  if(previous&&!position(data,c,previous)?.done)return previous
  return ordered.find(x=>!position(data,c,x)?.done)||previous||ordered[0]
}
export const studyTime=(row?:RecordRow)=>row&&Object.values(row.resource_keys).includes(row.source)?row.positions[row.source]||0:0
export const reviewList=(data:DeskData)=>data.records.flatMap(r=>Object.entries(r.practice||{}).filter(([,item])=>item.review)
  .map(([key,item])=>({record:r,question_id:key,item})))
export const fileUrl=(r:Resource)=>r.file?'/api/courses/attachments/'+encodeURIComponent(r.file):r.media_url||r.url||''
export function freshLesson():Lesson{
  return {id:uid(),title:'',minutes:20,goal:'',guide:'',example:'',action:'',lab:false,hints:[],check:'',resources:[],questions:[],bank_ids:[],question_ids:[]}
}
export function freshUnit():Unit{return {id:uid(),title:'基础单元',stage:'',lessons:[freshLesson()]}}
export function freshCourse(subject?:Subject):Course{
  return {id:uid(),subject:subject?.title||'',subject_id:subject?.id||'',title:'',author:'',template:subject?.template||'custom',version:1,revision:0,archived:false,units:[freshUnit()]}
}
