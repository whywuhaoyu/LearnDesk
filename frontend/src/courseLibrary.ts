import {api} from './api'
import {uid,type Resource} from './course'
import type {MaterialKind,MaterialList} from './material_types'

type Entry={id:string;title:string;category_path?:string[]}
type Source=Entry&{kind:Exclude<MaterialKind,'bank'>|'book'}
export type LibraryItem=Source|(Entry&{kind:'bank'})

export async function librarySources(query=''){
  const books=await api<{items:Entry[]}>('/books')
  const items:Source[]=books.items.filter(x=>x.title.toLowerCase().includes(query.toLowerCase()))
    .map(x=>({id:x.id,title:x.title,kind:'book'}))
  for(let page=1;;page++){
    const result=await api<MaterialList>('/materials?page_size=100&page='+page+'&q='+encodeURIComponent(query))
    for(const {removed,kind,id,title,category_path} of result.items){
      if(!removed&&kind!=='bank')items.push({id,title,kind,category_path})
    }
    if(page*result.page_size>=result.total||!result.items.length)break
  }
  return items
}

export function libraryResource(item:Source):Resource{
  const kind=item.kind==='document'?'pdf':item.kind==='note'?'material':item.kind
  return {id:uid(),kind,ref:item.id,title:item.title.slice(0,250),page:1}
}

export const collator=new Intl.Collator('zh-CN',{numeric:true,sensitivity:'base'})
export function stem(title:string){
  return title.normalize('NFKC').replace(/\.(pdf|docx?|mp4|m4v|mkv|webm|mov|avi|wmv|ogv|md|txt|epub)$/i,'')
    .replace(/[-_.\s【(]*(视频|课程录像|讲义|课件|讲解|课堂笔记|题库|练习题|习题)[)】\s]*$/,'').trim()||title
}

function match(a:LibraryItem,b:LibraryItem){
  if(a.kind===b.kind)return 0
  const left=stem(a.title),right=stem(b.title)
  if(collator.compare(left,right)===0)return 2
  if(a.kind!=='video'&&b.kind!=='video')return 0
  const prefix=/^(?:第\s*)?(\d{1,4})(?:\s*[节课章讲]|[.、_ -]|$)[.、_ -]*(.*)$/u
  const x=left.match(prefix),y=right.match(prefix)
  if(!x||!y||Number(x[1])!==Number(y[1]))return 0
  if(!x[2]||!y[2])return 1
  return collator.compare(x[2],y[2])===0?2:0
}

/** 同号不同主题分开。同名候选不唯一时让用户选归属，不按勾选先后猜测。 */
export function pairs(a:LibraryItem,b:LibraryItem,all:LibraryItem[]){
  const score=match(a,b)
  return score>0&&!all.some(x=>
    x.kind===a.kind&&x.id!==a.id&&match(x,b)>=score||
    x.kind===b.kind&&x.id!==b.id&&match(x,a)>=score)
}
