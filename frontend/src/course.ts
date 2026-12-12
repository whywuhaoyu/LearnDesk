import type {Answer,Question} from './types'

export const templates={video:'视频课程',practice:'技术实战',reading:'阅读研习',exam:'题库备考',custom:'自定义'}
export type Template=keyof typeof templates
export type View='today'|'courses'|'practice'|'library'|'history'|'settings'|'edit'|'import'|'class'
export type Tool='guide'|'notes'|'quiz'|'lab'|'outline'
export interface Subject{id:string;title:string;template:Template;position:number;archived:number}
export interface Resource {
  id:string;title:string;kind:'video'|'article'|'pdf'|'text'|'material'|'book'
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
export interface Point extends Target {tab?:Tool;resource?:string;suggested?:boolean;question?:string;note?:string;bookmark?:boolean;review?:boolean}
export interface LessonNote {
  id:string;body:string;resource_id:string;resource_id_key:string;handout_id:string;handout_id_key:string
  seconds:number;page:number;updated_at:string
}
export interface Attempt {
  id?:string;submitted?:boolean;review?:boolean;answer?:Answer;question?:Question;correct?:boolean|null
  source?:string;handout?:string;seconds?:number;bookmarks?:Record<string,number>
  mastery?:'learning'|'familiar'|'mastered'|null;created_at?:string
}
export interface Result{result:string;reflection:string;completed:boolean;updated_at?:string}
export interface LessonState {
  done:boolean;starred:boolean;note_draft?:string;revision:number;tab:Tool;source:string;handout?:string
  positions:Record<string,number>;bookmarks:Record<string,number>;pages?:Record<string,number>
  notes:LessonNote[];practice:Record<string,Attempt>;lab?:Result;cursor?:string
}
export interface RecordRow extends Target,LessonState{title:string;updated_at:string}
export interface DeskData {
  generation:string;subjects:Subject[];courses:Course[];records:RecordRow[]
  active:Target|null;exam:{id:string;bank_id:string}|null
}
export interface Detail {lesson:Lesson;course_revision:number;record:LessonState;questions:Record<string,Question>;resource_keys:Record<string,string>}
export const emptyData=():DeskData=>({generation:'',subjects:[],courses:[],records:[],active:null,exam:null})
export const uid=()=>crypto.randomUUID()
export const lessons=(course?:Course)=>course?.units.flatMap(u=>u.lessons)||[]
export const activeCourses=(data:DeskData)=>data.courses.filter(c=>!c.archived&&data.subjects.some(s=>!s.archived&&s.id===c.subject_id))
export const time=(s=0)=>[...(s>=3600?[Math.floor(s/3600)]:[]),Math.floor(s/60)%60,Math.floor(s%60)].map(n=>String(n).padStart(2,'0')).join(':')
export function parseTime(t:string){
  const parts=t.trim().split(/[:：]/)
  if(parts.length>3||parts.some((n,i)=>!/^\d+$/.test(n)||i>0&&Number(n)>59))return null
  const seconds=parts.reduce((total,n)=>total*60+Number(n),0)
  return seconds<=864000?seconds:null
}
export const position=(data:DeskData,c?:Course,l?:Lesson)=>data.records.find(r=>r.course_id===c?.id&&r.lesson_id===l?.id)
export const entry=(course:Course,lesson:Lesson,tab?:Tool):Point=>({course_id:course.id,lesson_id:lesson.id,tab})
export function firstLesson(data:DeskData,c:Course){
  const ordered=lessons(c)
  const last=data.active?.course_id===c.id?data.active:data.records.find(r=>r.course_id===c.id)
  const previous=ordered.find(x=>last?.lesson_id===x.id)
  if(previous&&!position(data,c,previous)?.done)return previous
  return ordered.find(x=>!position(data,c,x)?.done)||previous||ordered[0]
}
export const studyTime=(row?:RecordRow)=>row?.positions?.[row.source]||0
export const reviewList=(data:DeskData)=>data.records.flatMap(r=>Object.entries(r.practice||{}).filter(([,item])=>item.review)
  .map(([key,item])=>({record:r,question_id:key,item})))
export const fileUrl=(r:Resource)=>r.file?'/api/courses/attachments/'+encodeURIComponent(r.file):r.url||''
export function freshLesson():Lesson{
  return {id:uid(),title:'',minutes:20,goal:'',guide:'',example:'',action:'',lab:false,hints:[],check:'',resources:[],questions:[],bank_ids:[],question_ids:[]}
}
export function freshUnit():Unit{return {id:uid(),title:'基础单元',stage:'',lessons:[freshLesson()]}}
export function freshCourse(subject?:Subject):Course{
  return {id:uid(),subject:subject?.title||'',subject_id:subject?.id||'',title:'',author:'',template:subject?.template||'custom',version:1,revision:0,archived:false,units:[freshUnit()]}
}
