import {inquiryDay,sourcePlace,type InquiryDetail,type InquirySource,type InquiryReminder} from './inquiry'

export type Period='week'|'month'|'custom'
export function periodDates(period:Period,anchor:string,step=0){
  const day=new Date(anchor+'T00:00:00Z')
  if(period==='month'){
    day.setUTCMonth(day.getUTCMonth()+step,1)
    const first=inquiryDay(day)
    day.setUTCMonth(day.getUTCMonth()+1,0)
    return [first,inquiryDay(day)]
  }
  day.setUTCDate(day.getUTCDate()-(day.getUTCDay()+6)%7+7*step)
  const first=inquiryDay(day)
  day.setUTCDate(day.getUTCDate()+6)
  return [first,inquiryDay(day)]
}
export interface Moment {
  id:string; stamp:string; type:'question'|'evidence'|'explain'|'recall'|'check'
  label:string; text:string; context:string[]; sources:InquirySource[]
}
export interface LearningMoment {
  kind:'lesson'|'note'|'quiz'|'lab'|'daily'
  key:string; day:string; stamp:string; title:string; action:string; open?:()=>void
}
// 问题标题、初始想法和证据批注可以原地编辑。没有历史快照时不把后来的说明追记到旧周刊。
export const changedLater=(row:InquiryDetail,toDay:string)=>inquiryDay(row.updatedAt)>toDay
export function journalMoments(row:InquiryDetail,fromDay:string,toDay:string){
  const events:Moment[]=[]
  const changed=changedLater(row,toDay)
  const add=(event:Moment)=>{
    const created=inquiryDay(event.stamp)
    if(created>=fromDay&&created<=toDay)events.push(event)
  }
  const sources=new Map(row.evidence.filter(e=>!e.removed).map(e=>[e.id,e.source]))
  const refs=(ids:string[])=>{
    const linked=ids.flatMap(id=>sources.get(id)||[])
    return {sources:linked,missing:linked.length<ids.length?['部分引用已解除关联，原解释仍保留。']:[]}
  }
  add({id:row.id,stamp:row.createdAt,type:'question',label:'提出问题',text:(!changed&&row.initial)||row.source?.quote||'',
    context:[],sources:row.source?[row.source]:[]})
  for(const item of row.evidence){
    if(!item.removed)add({id:item.id,stamp:item.createdAt,type:'evidence',label:changed?'加入证据':'加入证据 · '+item.relation,
      text:(!changed&&item.note)||item.source.quote||item.source.title,context:[],sources:[item.source]})
  }
  for(const item of row.versions){
    const linked=refs(item.evidenceIds)
    add({id:item.id,stamp:item.createdAt,type:item.kind,label:item.kind==='recall'?'重新回想':'写下新解释',
      text:item.text,context:[item.reason&&'改变原因　'+item.reason,item.uncertain&&'仍有疑问　'+item.uncertain,...linked.missing].filter(Boolean),
      sources:linked.sources})
  }
  for(const item of row.checks){
    const linked=refs(item.evidenceIds)
    add({id:item.id,stamp:item.createdAt,type:'check',label:item.verified?'验证了一个判断':'记录了一次尝试',
      text:item.text,context:['实践依据　'+item.basis,...linked.missing],sources:linked.sources})
  }
  return events.sort((a,b)=>Date.parse(a.stamp)-Date.parse(b.stamp))
}
export const journalRevisionNote='本期之后问题有过更新。标题按现有记录显示，未保留旧版的初始想法和证据批注不在这里回填。'
export interface JournalEntry {row:InquiryDetail;events:Moment[]}
export function journalMarkdown(entries:JournalEntry[],reminders:InquiryReminder[],fromDay:string,toDay:string,learning:string){
  const lines=['# 我的学习成果册','',fromDay+' 至 '+toDay,'']
  if(learning.trim())lines.push(learning.trim(),'')
  for(const {row,events} of entries){
    lines.push('## '+row.title,'')
    if(changedLater(row,toDay))lines.push(journalRevisionNote,'')
    for(const event of events){
      lines.push('### '+inquiryDay(event.stamp)+'　'+event.label,'')
      if(event.text)lines.push(event.text,'')
      for(const line of event.context)lines.push(line,'')
      for(const source of event.sources){
        lines.push('来源　'+sourcePlace(source),'')
        if(source.quote&&source.quote!==event.text)lines.push(...source.quote.split('\n').map(line=>'> '+line),'')
      }
    }
  }
  if(reminders.length){
    lines.push('## 留给下次的思路','')
    for(const item of reminders)lines.push('- '+item.next+'（'+sourcePlace(item.source)+'）')
  }
  return lines.join('\n').trimEnd()+'\n'
}
