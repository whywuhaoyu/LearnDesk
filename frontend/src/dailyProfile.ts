/** 认知档案只汇总本机已有记录。播放位置、文章预计时长都不是实际学习时长。 */
import {activeCourses,lessons,type Attempt,type DeskData,type Point} from './course'
import {dimensions,domains,target,type DailyItem,type DailyTarget} from './daily'
import {ratings} from './types'

export function profileRange(today:string,days:number){
  const [year,month]=today.split('-').map(Number)
  const term=month>=3&&month<9?year+'-03-01':(month<3?year-1:year)+'-09-01'
  const start=days===-1?term:days?new Date(Date.parse(today+'T00:00:00Z')-(days-1)*86400000).toISOString().slice(0,10):''
  const from=Date.parse(start+'T00:00:00+08:00'),end=Date.parse(today+'T00:00:00+08:00')+86400000
  const includes=(stamp?:string)=>{
    // 没有时间戳的旧记录只在「全部时间」显示。
    if(!start)return true
    const instant=Date.parse(stamp||'')
    return instant>=from&&instant<end
  }
  return {start,today,includes}
}
type Range=ReturnType<typeof profileRange>
type SubjectCard={
  id:string;title:string;category:string;stamp:number;metrics:{label:string;value:string}[]
  field?:string;point?:Point
}
type RecordLine={
  id:string;title:string;stamp:number;method:string;tone:'assisted'|'independent'|'neutral'
  link:string;entry?:DailyTarget;point?:Point
}
export function profileCourses(data:DeskData){
  const active=new Set(activeCourses(data).map(course=>course.id))
  const groups=new Map<string,DeskData['records']>()
  for(const row of data.records){
    if(!groups.has(row.course_id))groups.set(row.course_id,[])
    groups.get(row.course_id)!.push(row)
  }
  return data.courses.flatMap(course=>{
    const rows=groups.get(course.id)
    const available=new Set(active.has(course.id)?lessons(course).map(l=>l.id):[])
    return rows?[{course,rows,available}]:[]
  })
}
type CourseGroups=ReturnType<typeof profileCourses>

const timestamp=(value?:string)=>Date.parse(value||'')||0
export function profileSubjects(recent:DailyItem[],courses:CourseGroups,range:Range){
  const cards:SubjectCard[]=[]
  const articles=new Map<string,DailyItem[]>()
  for(const item of recent){
    const name=item.disciplines[0]||item.fields.split('×')[0].trim()||domains[item.domain]
    if(!item.available||!name)continue
    if(!articles.has(name))articles.set(name,[])
    articles.get(name)!.push(item)
  }
  for(const [title,group] of articles){
    const domain=group.every(item=>item.domain===group[0].domain)&&domains[group[0].domain]
    cards.push({id:'daily-'+title,title,category:domain&&domain!==title?domain:'每日阅读',
      stamp:timestamp(group[0].updatedAt),field:title,metrics:[
        {label:'打开文章',value:group.length+' 篇'},
        {label:'已读文章',value:group.filter(item=>item.read).length+' 篇'},
        // 同一问题可能关联多篇文章，不能把各篇的关联数相加称为问题总数。
        {label:'问题关联',value:group.reduce((n,item)=>n+(item.inquiryCount||0),0)+' 处'}
      ]})
  }
  type Subject={title:string;rows:DeskData['records'];point?:Point;latest:number}
  const subjects=new Map<string,Subject>()
  for(const {course,rows,available} of courses){
    const id=course.subject_id
    const group:Subject=subjects.get(id)||{title:course.subject,rows:[],latest:-1}
    for(const row of rows){
      if(!range.includes(row.updated_at))continue
      group.rows.push(row)
      if(available.has(row.lesson_id)&&timestamp(row.updated_at)>group.latest){
        group.latest=timestamp(row.updated_at)
        group.point={course_id:course.id,lesson_id:row.lesson_id}
      }
    }
    if(group.rows.length)subjects.set(id,group)
  }
  for(const [id,{title,rows,point}] of subjects){
    cards.push({id:'course-'+id,title,category:'系统课程',point,
      stamp:rows.reduce((last,r)=>Math.max(last,timestamp(r.updated_at)),0),metrics:[
        {label:'有记录',value:rows.length+' 节'},
        {label:'已学完',value:rows.filter(row=>row.done).length+' 节'},
        {label:'已交练习',value:rows.reduce((n,r)=>n+Object.values(r.practice||{}).filter(a=>a.submitted&&range.includes(a.created_at)).length,0)+' 题'}
      ]})
  }
  return cards.sort((a,b)=>b.stamp-a.stamp)
}

function courseMethod(a:Attempt):Pick<RecordLine,'method'|'tone'>{
  const help=[a.hint_count&&'看过 '+a.hint_count+' 条提示',a.viewed_reference&&'看过参考'].filter(Boolean)
  if(help.length)return {method:help.join(' · '),tone:'assisted'}
  if(a.self_rated&&a.mastery)return {method:'自评 · '+ratings[a.mastery],tone:'neutral'}
  if(a.correct===true&&a.attempt_number===1&&a.hint_count===0&&a.viewed_reference===false)
    return {method:'独立答对',tone:'independent'}
  const result=a.correct===true?'答对':a.correct===false?'答错':'已提交'
  return {method:(a.attempt_number&&a.attempt_number>1?'第 '+a.attempt_number+' 次':'')+result,tone:'neutral'}
}

export function profileRecords(items:DailyItem[],courses:CourseGroups,range:Range){
  const rows:RecordLine[]=[]
  for(const item of items){
    if(!item.opened)continue
    item.evidence.forEach((e,i)=>{
      if(!range.includes(e.lastAt)||!e.attempts&&!e.hints&&!e.revealed&&!e.lastAt)return
      const help=[e.hints&&'看过 '+e.hints+' 级提示',e.revealed&&'看过解析'].filter(Boolean)
      // 有新草稿时，保留上一条实际作答或跳过记录，不能把草稿当成一次提交。
      const result=item.judgments[i]==='草稿'?(e.attempts?e.correct?'已答对':'上次答错':'暂时不会'):item.judgments[i]
      const method=help.join(' · ')||(e.first==='previous'?'恢复前已接触':result)
      rows.push({id:item.date+'-'+item.issue+'-'+i,title:e.title||dimensions[i],stamp:timestamp(e.lastAt),method,
        tone:help.length?'assisted':e.first==='correct'?'independent':'neutral',
        link:'《'+item.title+'》 · 第 '+String(i+1).padStart(2,'0')+' 题',
        entry:item.ready?{...target(item,'read'),preview:true,locate:{question:i+1,quote:e.title,version:item.version}}:undefined})
    })
  }
  for(const {course,rows:records,available} of courses){
    for(const record of records){
      for(const [key,a] of Object.entries(record.practice||{})){
        if(!a.submitted||!range.includes(a.created_at))continue
        rows.push({id:JSON.stringify([course.id,record.lesson_id,key]),title:a.question?.title||'随堂练习',
          stamp:timestamp(a.created_at),...courseMethod(a),link:course.title+' · '+record.title,
          point:available.has(record.lesson_id)?{course_id:course.id,lesson_id:record.lesson_id,tab:'quiz',
            question:key,review:!!a.review,revisit:{}}:undefined})
      }
    }
  }
  return rows.sort((a,b)=>b.stamp-a.stamp)
}
