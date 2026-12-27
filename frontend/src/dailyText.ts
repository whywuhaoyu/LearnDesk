/** 从已安全渲染的可见正文建立页内索引。只保存当前页面的文本节点，不另存文章副本。 */
import type {DailyLocator} from './daily'

type Position={node:Text;offset:number;end:number;block:number}
export type DailyHit={start:number;end:number;block:number}
const clean=(value:string)=>value.normalize('NFKC').toLowerCase().replace(/[\s\u200b\ufeff]+/g,'')
const heading=(text:string)=>clean(text.replace(/^#{1,6}\s+/,''))
const highlightKey='learndesk-daily-match'
// 项目使用 DOM，不依赖 DOM.Iterable。旧版 WebView 仍可定位到段落。
const registry=()=>globalThis.CSS?.highlights as (HighlightRegistry&Map<string,Highlight>)|undefined
export function clearDailyHighlight(){registry()?.delete(highlightKey)}

export function indexDailyText(blocks:HTMLElement[],section:(block:number)=>{label:string}|undefined){
  const points:Position[]=[]
  let text=''
  for(const [block,element] of blocks.entries()){
    if(!element.parentElement?.classList.contains('daily-markdown'))continue
    const walk=document.createTreeWalker(element,NodeFilter.SHOW_TEXT)
    while(walk.nextNode()){
      const node=walk.currentNode as Text
      let offset=0
      for(const char of node.data){
        const fragment=clean(char)
        const end=offset+char.length
        if(fragment){
          const point={node,offset,end,block}
          for(let i=0;i<fragment.length;i++)points.push(point)
          text+=fragment
        }
        offset=end
      }
    }
  }
  function find(value:string){
    const needle=clean(value),hits:DailyHit[]=[]
    if(!needle)return hits
    let start=0
    while((start=text.indexOf(needle,start))>=0){
      const end=start+needle.length
      hits.push({start,end,block:points[start].block})
      // 允许交叠，避免把两个能够匹配的来源误判成唯一出处。
      start++
    }
    return hits
  }
  function unique(locator:DailyLocator){
    // 原段移动可以依原句重定位。同一句出现多次时必须再由原章节消歧，不能按旧段号猜。
    const hits=find(locator.quote||'')
    if(hits.length===1)return hits[0]
    const name=heading(locator.section||'')
    if(!name)return
    const same=hits.filter(hit=>heading(section(hit.block)?.label||'')===name)
    if(same.length===1)return same[0]
  }
  function highlight(hit:DailyHit){
    const first=points[hit.start],last=points[hit.end-1]
    if(!first?.node.isConnected||!last?.node.isConnected)return
    const range=document.createRange()
    range.setStart(first.node,first.offset)
    range.setEnd(last.node,last.end)
    if(typeof Highlight!=='undefined')registry()?.set(highlightKey,new Highlight(range))
    return range
  }
  return {find,unique,highlight}
}

/** 用归档标注的整篇估时按正文长度分配。优先在完整小节后停留，过长时只选已结束的自然段。 */
export function readingStop(blocks:HTMLElement[],start:number,minutes:string,budget:number){
  const duration=Number(minutes.match(/^(?:约\s*)?(\d{1,4})\s*分钟?$/)?.[1])
  if(!duration||!budget||budget>=duration)return
  const end=blocks.findIndex(el=>/^H[1-6]$/.test(el.tagName)&&/参考资料|资料来源|参考文献|原文与资料|延伸阅读/.test(el.textContent||''))
  const sizes=blocks.map((el,i)=>(end<0||i<end)&&el.parentElement?.classList.contains('daily-markdown')
    &&!/^(H[1-6]|HR)$/.test(el.tagName)?clean(el.textContent||'').length:0)
  const total=sizes.reduce((a,b)=>a+b,0),max=total*budget/duration
  let spent=0,last=-1,chapter=-1
  for(let i=start;i<sizes.length;i++){
    if(/^H[1-4]$/.test(blocks[i].tagName)&&last>=0)chapter=last
    if(!sizes[i])continue
    if(spent+sizes[i]>max){
      const block=chapter>=0?chapter:last
      if(block<0)return
      return {block,minutes:Math.ceil(sizes.slice(start,block+1).reduce((a,b)=>a+b,0)*duration/total),
        chapter:chapter>=0}
    }
    spent+=sizes[i];last=i
  }
}
