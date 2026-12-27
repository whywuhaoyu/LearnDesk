import {computed,nextTick,onUnmounted,ref,type Ref} from 'vue'
import type {DailyArticle,DailyLocator,DailyTab} from './daily'
import {clearDailyHighlight,indexDailyText,readingStop,type DailyHit} from './dailyText'

/**
 * 总段号定位正文，段内比例适应重新换行。旧记录无锚点时沿用滚动像素。
 * @param doc 正在阅读的文章及其本机进度
 * @param tab 当前视图，只有阅读视图可以更新位置
 * @param changed 位置变更后的延迟保存入口
 * @return 正文容器、章节目录及定位操作
 * @author why
 * @date 2026/12/26
 */
export function dailyPosition(doc:Ref<DailyArticle|undefined>,tab:Ref<DailyTab>,changed:()=>void){
  const page=ref<HTMLElement>(),article=ref<HTMLElement>()
  const outline=ref<{label:string;block:number;level:number}[]>([])
  const active=ref(-1),current=ref(0),layout=ref(0)
  let blocks:HTMLElement[]=[],tops:number[]=[],observer:ResizeObserver|undefined
  let textIndex:ReturnType<typeof indexDailyText>|undefined
  let lastTop=-1,targetBlock:number|undefined,measured:DOMRect|undefined
  function selectBlock(block:number){
    current.value=block
    active.value=section(block)?.block??-1
  }
  const source=computed(()=>outline.value.find(x=>/资料与原文|原文与资料|参考资料|参考文献|延伸阅读|资料来源/.test(x.label)))
  function section(i:number){
    const headings=outline.value
    for(let h=headings.length-1;h>=0;h--)if(headings[h].block<=i)return headings[h]
  }
  const text=()=>textIndex??=indexDailyText(blocks,section)
  const locate=(location:DailyLocator)=>text().unique(location)
  const find=(query:string)=>text().find(query)
  function passage(block:number){
    const el=blocks[block]
    return el?.parentElement?.classList.contains('daily-markdown')?(el.textContent||'').trim():''
  }
  function markerTop(block:number,after=false){
    const el=blocks[block],root=article.value
    if(!el||!root)return
    const box=el.getBoundingClientRect()
    return (after?box.bottom:box.top)-root.getBoundingClientRect().top
  }
  const stoppingPoint=(budget:number)=>readingStop(blocks,current.value,doc.value?.minutes||'',budget)
  function measure(){
    const box=page.value
    if(!box)return
    measured=article.value?.getBoundingClientRect()
    const origin=box.getBoundingClientRect().top-box.scrollTop
    tops=blocks.map(el=>el.getBoundingClientRect().top-origin)
    layout.value++
  }
  function onScroll(){
    const box=page.value,d=doc.value
    if(!box||!d||tab.value!=='read'||!blocks.length||box.scrollTop===lastTop)return
    // 关掉目录后紧接着滚动，scroll 可早于 ResizeObserver。先按新的版心重测段落。
    const size=article.value?.getBoundingClientRect()
    if(size&&(measured?.width!==size.width||measured.height!==size.height))measure()
    const top=lastTop=box.scrollTop
    let low=0,high=tops.length
    while(low<high){
      const mid=(low+high)>>>1
      if(tops[mid]<=top+1)low=mid+1
      else high=mid
    }
    const block=Math.max(0,low-1),h=section(block)
    targetBlock=undefined
    selectBlock(block)
    const next=tops[block+1]??box.scrollHeight
    const ratio=Math.max(0,Math.min(1,(top-tops[block])/Math.max(1,next-tops[block])))
    d.anchor=top<2?null:{block,section:h?.label||'',ratio}
    d.offset=Math.max(0,Math.round(top))
    d.percent=Math.max(0,Math.min(100,Math.round(100*top/Math.max(1,box.scrollHeight-box.clientHeight))))
    changed()
  }
  function align(){
    const box=page.value,d=doc.value
    if(!box||!d||tab.value!=='read')return
    measure()
    const a=d.anchor
    let y=d.offset,where=a?.block??0
    if(a&&tops[a.block]!==undefined){
      const start=tops[a.block],end=tops[a.block+1]??box.scrollHeight
      if((section(a.block)?.label||'')===a.section)y=start+(end-start)*a.ratio
      else{
        const candidates=outline.value.filter(h=>h.label===a.section)
        if(candidates.length===1){where=candidates[0].block;y=tops[where]}
      }
    }
    box.scrollTop=y
    if(!a&&d.offset>0&&box.scrollTop>0){
      // 第一次打开仅有像素位置的旧记录时，就为下次改变版心建立定位。
      const finished=d.read&&d.percent===100
      lastTop=-1
      onScroll()
      if(finished)d.percent=100
      return
    }
    lastTop=box.scrollTop
    selectBlock(targetBlock??where)
  }
  function jump(block:number){
    if(!page.value||!blocks[block])return
    clearDailyHighlight()
    measure()
    page.value.scrollTop=block===0?0:tops[block]??0
    onScroll()
    selectBlock(targetBlock=block)
  }
  function showHit(hit:DailyHit){
    const box=page.value,range=text().highlight(hit)
    if(!box||!range)return
    const rect=range.getBoundingClientRect()
    const gap=Math.min(100,box.clientHeight*.19)
    box.scrollTop+=rect.top-box.getBoundingClientRect().top-gap
    onScroll()
    // 上方留有上下文。标题与快速记录指向命中段，续读锚点仍按实际滚动位置计算。
    selectBlock(targetBlock=hit.block)
  }
  function selectionBlock(){
    const range=window.getSelection()
    if(!range?.rangeCount)return 0
    const node=range.getRangeAt(0).startContainer
    return Math.max(0,blocks.findIndex(el=>el.contains(node)))
  }
  async function restore(){
    observer?.disconnect()
    clearDailyHighlight()
    blocks=[];tops=[];textIndex=undefined;lastTop=-1;targetBlock=undefined;current.value=0;active.value=-1
    await nextTick()
    if(!article.value||tab.value!=='read'){
      if(page.value)page.value.scrollTop=0
      return
    }
    // 预测行在有无题解时都只算一段。题解迟到不能让已有定位和摘录整体偏移。
    blocks=Array.from(article.value.querySelectorAll<HTMLElement>(
      ':scope > .article-heading, :scope > .daily-markdown > *, :scope > .daily-guess > .daily-markdown > *, :scope > .daily-end'))
    textIndex=undefined
    outline.value=blocks.flatMap((el,i)=>/^H[2-4]$/.test(el.tagName)?
      [{label:(el.textContent||'').trim().slice(0,500),block:i,level:Number(el.tagName[1])}]:[])
    align()
    observer=new ResizeObserver(align)
    observer.observe(article.value)
  }
  onUnmounted(()=>{observer?.disconnect();clearDailyHighlight()})
  return {page,article,outline,active,current,source,section,selectionBlock,jump,restore,onScroll,
    find,locate,showHit,passage,layout,markerTop,stoppingPoint}
}
