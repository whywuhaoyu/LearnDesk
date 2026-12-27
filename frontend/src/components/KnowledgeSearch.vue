<script setup lang="ts">
import {computed,h,nextTick,onMounted,onUnmounted,ref,watch} from 'vue'
import {ArrowRight,BookOpen,CornerDownLeft,FileSearch,MessageCircleQuestion,Search,X} from 'lucide-vue-next'
import {activeCourses,lessons,notePlace,noteLocation,type DeskData} from '../course'
import {api} from '../api'
import {dailyIndex,dailyMatchSource,searchTarget,type DailyTarget} from '../daily'
import {listInquiries,searchInquirySources,sourcePlace,sourceKinds,type InquirySource} from '../inquiry'
import type {MaterialItem} from '../material_types'

export type SearchState={q:string;key:string;filter:string;top:number;limit:number}
export type SearchMatch={key:string;group:string;title:string;hint?:string;excerpt?:string;source?:InquirySource;article?:DailyTarget;inquiry?:string;course?:string;bank?:string}
type Match=SearchMatch
const props=defineProps<{
  desk:DeskData;banks:{id:string;title:string}[];state:SearchState;busy:boolean
}>()
const emit=defineEmits<{close:[];open:[item:Match];capture:[s:InquirySource]}>()
const field=ref<HTMLInputElement>(),body=ref<HTMLElement>()
const q=ref(props.state.q),filter=ref(props.state.filter),key=ref(props.state.key),limit=ref(props.state.limit||36)
const groupNames=['全部','文章','我的问题','课程','笔记','资料','练习']
const asyncHits=ref<Match[]>([]),waiting=ref(false),notice=ref(''),more=ref(false)
const composing=ref(false)
let restore=!!props.state.q
const pattern=computed(()=>{
  const terms=[...new Set(q.value.trim().split(/\s+/).filter(Boolean))].sort((a,b)=>b.length-a.length)
  if(!terms.length)return
  return new RegExp('('+terms.map(t=>t.replace(/[.*+?^${}()|[\]\\]/g,c=>'\\'+c)).join('|')+')','iu')
})
function MatchText({text}:{text:string}){
  return pattern.value?text.split(pattern.value).map((part,i)=>i%2?h('mark',part):part):text
}
function pickGroup(group:string){
  filter.value=group
  field.value?.focus({preventScroll:true})
}
function loadMore(){
  // 按钮在请求期间会禁用。先把焦点交还搜索框，让 Esc 和方向键仍然可用。
  const next=hits.value.length
  field.value?.focus({preventScroll:true})
  limit.value+=36
  if(hits.value[next]){key.value=hits.value[next].key;reveal()}
}
function capture(hit:Match){
  if(!hit.source||props.busy||composing.value)return
  key.value=hit.key;store();emit('capture',hit.source)
}
function excerpt(text:string){
  const pos=pattern.value?text.search(pattern.value):-1
  if(pos<0)return text.slice(0,140)
  const a=Math.max(0,pos-28),b=pos+Math.max(70,q.value.length+25)
  return (a?'…':'')+text.slice(a,b)+(b<text.length?'…':'')
}
const instant=computed(()=>{
  const list:Match[]=[],term=q.value.toLowerCase().trim()
  const has=(s:string)=>s.toLowerCase().includes(term)
  const courses=activeCourses(props.desk)
  for(const c of courses){
    if(has(c.title))list.push({key:'course/'+c.id,group:'课程',title:c.title,course:c.id,hint:c.subject})
    if(!term)continue
    for(const l of lessons(c)){
      const src={kind:'lesson',title:l.title,courseId:c.id,lessonId:l.id,courseTitle:c.title}
      if(has(l.title))list.push({key:c.id+'/'+l.id,group:'课程',title:l.title,hint:c.title,source:src})
      for(const r of l.resources)if(has(r.title))list.push({key:[c.id,l.id,r.id].join('/'),group:'课程',title:r.title,hint:c.title+' · '+l.title,source:{...src,title:r.title,resourceId:r.id}})
    }
  }
  if(term){
    const active=new Map(courses.map(c=>[c.id,c]))
    for(const r of props.desk.records){
      const c=active.get(r.course_id)
      if(!c)continue
      const matched=r.notes.filter(n=>has(n.body))
      if(!matched.length)continue
      const lesson=lessons(c).find(l=>l.id===r.lesson_id)
      for(const n of matched){
        list.push({key:['note',c.id,r.lesson_id,n.id].join('/'),group:'笔记',title:r.title,hint:c.title+' · '+notePlace(n,lesson),excerpt:excerpt(n.body),
          source:{kind:'note',title:r.title,courseTitle:c.title,quote:n.body,courseId:c.id,lessonId:r.lesson_id,noteId:n.id,...noteLocation(n)}})
      }
    }
    for(const b of props.banks)if(has(b.title))list.push({key:'bank/'+b.id,group:'练习',title:b.title,hint:'题库',bank:b.id})
  }
  return list
})
const filtered=computed(()=>{
  const known=new Set<string>()
  return [...instant.value,...asyncHits.value].filter(hit=>{
    if((filter.value!=='全部'&&hit.group!==filter.value)||known.has(hit.key))return false
    known.add(hit.key);return true
  })
})
const hits=computed(()=>filtered.value.slice(0,limit.value))
const index=computed(()=>Math.max(0,hits.value.findIndex(h=>h.key===key.value)))
function store(){
  Object.assign(props.state,{q:q.value,filter:filter.value,key:key.value,top:body.value?.scrollTop||0,limit:limit.value})
}
function reveal(){
  void nextTick(()=>body.value?.querySelector('.is-current')?.scrollIntoView({block:'nearest'}))
}
function choose(h?:Match){
  if(!h||props.busy||composing.value)return
  key.value=h.key;store();emit('open',h)
}
function keys(e:KeyboardEvent){
  if(e.defaultPrevented||e.isComposing||composing.value||e.keyCode===229)return
  if(e.ctrlKey&&!e.altKey&&e.key.toLowerCase()==='k'){
    e.preventDefault();field.value?.focus();field.value?.select();return
  }
  if(e.key==='Escape'){e.preventDefault();emit('close');return}
  if(e.target!==field.value)return
  if(e.key==='Enter'){e.preventDefault();choose(hits.value[index.value]);return}
  if(!['ArrowUp','ArrowDown'].includes(e.key)||!hits.value.length)return
  e.preventDefault()
  key.value=hits.value[(index.value+(e.key==='ArrowUp'?-1:1)+hits.value.length)%hits.value.length].key
  reveal()
}
watch(q,()=>{restore=false;key.value='';limit.value=36;if(body.value)body.value.scrollTop=0},{flush:'sync'})
watch(filter,()=>{restore=false;key.value='';if(body.value)body.value.scrollTop=0})
watch([q,limit],([value,count],_,invalidate)=>{
  const term=value.trim(),controller=new AbortController(),s=controller.signal
  if(count===36||!term)asyncHits.value=[]
  more.value=false;notice.value='';waiting.value=!!term
  if(!term)return
  const timer=setTimeout(async()=>{
    const r:Match[]=[]
    const enc=encodeURIComponent(term)
    const [questions,articles,materials,books,sources]=await Promise.allSettled([
      listInquiries({q:term,view:'any',limit:Math.min(count,80)},s),
      dailyIndex(true,term,s),
      api<{items:MaterialItem[]}>('/materials?q='+enc,undefined,s),
      api<{items:{id:string;title:string}[]}>('/books',undefined,s),
      searchInquirySources(term,s,0,Math.min(count,80))
    ])
    if(s.aborted)return
    if(questions.status==='fulfilled'){
      const all=questions.value.items
      for(let offset=all.length;offset<Math.min(count,questions.value.total);){
        try{
          const page=await listInquiries({q:term,view:'any',offset,limit:Math.min(count-offset,80)},s)
          if(!page.items.length)break
          all.push(...page.items);offset+=page.items.length
        }catch{if(!s.aborted)notice.value='暂时无法加载更多问题。';break}
      }
      if(s.aborted)return
      more.value=all.length<questions.value.total
      for(const item of all)r.push({key:'inquiry/'+item.id,group:'我的问题',title:item.title,excerpt:item.snippet&&item.snippet!==item.title?excerpt(item.snippet):'',hint:item.archived?'已归档':'',inquiry:item.id})
    }
    if(articles.status==='fulfilled'){
      for(const a of articles.value.items.filter(x=>x.available)){
        r.push({key:'daily/'+[a.channel,a.date,a.issue].join('/'),group:'文章',title:a.title,excerpt:a.match?.snippet,
          hint:[a.date,'第 '+a.issue+' 篇',a.match?.section].filter(Boolean).join(' · '),article:searchTarget(a,term),source:dailyMatchSource(a)})
      }
    }
    if(sources.status==='fulfilled'){
      const all=sources.value.items
      for(let offset=all.length;offset<Math.min(count,sources.value.total);){
        try{
          const page=await searchInquirySources(term,s,offset,Math.min(count-offset,80))
          if(!page.items.length)break
          all.push(...page.items);offset+=page.items.length
        }catch{if(!s.aborted)notice.value='暂时无法加载更多原文。';break}
      }
      if(s.aborted)return
      more.value||=all.length<sources.value.total
      for(const a of all){
        const isDaily=a.kind==='daily'
        const id=isDaily?'daily/'+[a.channel,a.date,a.issue].join('/'):a.noteId?['note',a.courseId,a.lessonId,a.noteId].join('/'):
          a.kind==='lesson'&&a.courseId&&a.lessonId&&!a.quote?[a.courseId,a.lessonId,a.resourceId||a.videoId||a.handoutId].filter(Boolean).join('/'):
          a.materialId&&!a.page&&a.offset==null&&a.seconds==null?'material/'+a.materialId:
          a.bookId&&!a.page&&a.offset==null?'book/'+a.bookId:[a.kind,a.courseId,a.lessonId,a.resourceId,a.materialId,a.bookId,a.bankId,a.questionId,a.block,a.quote?.slice(0,36)].join('/')
        r.push({key:id,group:isDaily?'文章':a.kind==='note'?'笔记':a.courseId?'课程':a.kind==='practice'?'练习':'资料',
          title:a.title,excerpt:a.quote?excerpt(a.quote):'',hint:sourcePlace(a)||sourceKinds[a.kind],source:a})
      }
    }
    if(materials.status==='fulfilled')for(const item of materials.value.items)if(item.kind!=='bank')
      r.push({key:'material/'+item.id,group:'资料',title:item.title,hint:'学习资料',source:{kind:'material',title:item.title,materialId:item.id}})
    if(books.status==='fulfilled')for(const b of books.value.items)if(b.title.toLowerCase().includes(term.toLowerCase()))
      r.push({key:'book/'+b.id,group:'资料',title:b.title,hint:'教材',source:{kind:'book',title:b.title,bookId:b.id}})
    if(s.aborted)return
    if([questions,articles,materials,books,sources].some(p=>p.status==='rejected')||articles.status==='fulfilled'&&articles.value.notice)
      notice.value='部分内容暂时无法检索，已显示可用结果。'
    asyncHits.value=r;waiting.value=false
    if(restore){await nextTick();if(body.value)body.value.scrollTop=props.state.top;restore=false}
  },150)
  invalidate(()=>{controller.abort();clearTimeout(timer)})
},{immediate:true})
onMounted(()=>field.value?.focus())
onUnmounted(()=>{restore=false})
</script>
<template>
  <div class="ui window-layer search knowledge-search" @click.self="emit('close')" @keydown="keys">
    <div class="sheet" role="dialog" aria-modal="true" aria-label="搜索所有学习内容">
      <header class="sheet-top"><Search/>
        <input ref="field" v-model="q" aria-label="搜索内容" placeholder="搜一句原文、一道疑问，或上次的笔记" class="grow"
          role="combobox" aria-expanded="true" aria-controls="knowledge-results" :aria-activedescendant="hits.length?'result-'+index:undefined"
          @compositionstart="composing=true" @compositionend="composing=false" maxlength="120"/>
        <button class="compact" aria-label="关闭搜索" @click="emit('close')"><X/></button>
      </header>
      <nav class="search-groups" aria-label="筛选结果"><button class="plain" v-for="g in groupNames" :key="g" :aria-pressed="filter===g" @click="pickGroup(g)">{{g}}</button></nav>
      <div ref="body" class="sheet-body" id="knowledge-results" role="listbox" aria-label="搜索结果">
        <div v-for="(h,n) in hits" :key="h.key" class="result-line" :class="{'is-current':n===index}">
          <button class="list-row" :id="'result-'+n" role="option" :aria-selected="n===index" @focus="key=h.key" @click="choose(h)">
            <component :is="h.inquiry?MessageCircleQuestion:h.course?BookOpen:FileSearch"/>
            <span class="grow"><small>{{h.group}}{{h.hint?'　'+h.hint:''}}</small><b><MatchText :text="h.title"/></b><span v-if="h.excerpt"><MatchText :text="h.excerpt"/></span></span>
            <CornerDownLeft v-if="n===index"/><ArrowRight v-else/>
          </button>
          <button v-if="h.source" class="compact ask" aria-label="从这条结果记问题" title="记问题" @click="capture(h)"><MessageCircleQuestion/></button>
        </div>
        <button class="link" v-if="more||filtered.length>limit" :disabled="waiting" @click="loadMore">查看更多结果</button>
        <p role="status" v-if="waiting">正在查找文章、问题和资料…</p>
        <p v-else-if="!hits.length">{{q?'没有找到匹配的内容，试试更短的一句话。':'输入文字查找问题、原文和笔记。'}}</p>
        <p v-if="notice" role="status">{{notice}}</p>
      </div>
      <footer><span>↑ ↓ 选择　 Enter 打开　 Esc 返回</span><span>{{waiting?'查找中':(more||filtered.length>limit?'已显示 '+hits.length+' 条':'共 '+hits.length+' 条')}} · 仅搜索本机资料</span></footer>
    </div>
  </div>
</template>
<style scoped>
.ui.window-layer.knowledge-search{align-items:start;padding:clamp(14px,11vh,116px) 24px 16px}
.knowledge-search .sheet{max-width:min(780px,90vw);width:100%;max-height:82vh;background:var(--ui-page);overflow:hidden;border-radius:12px;box-shadow:0 18px 60px #15243a28}
.ui.knowledge-search .sheet>.sheet-top{padding:12px 20px;border:0;gap:12px;flex-wrap:nowrap}
.knowledge-search input{font-size:17px;background:transparent;border:0;padding:7px 3px;box-shadow:none;outline:none}
.search-groups,footer{display:flex;flex:none;overflow-y:hidden;gap:5px;align-items:center;padding:0 18px 10px;border-bottom:1px solid var(--ui-line);overflow-x:auto}
.search-groups button{font-size:13px;white-space:nowrap;min-height:30px;padding:5px 10px}
.search-groups [aria-pressed=true],.result-line.is-current{background:var(--chosen);color:var(--ui-accent)}
.ui.knowledge-search .sheet>.sheet-body{gap:0;padding:7px;min-height:96px;overflow:auto}
.result-line{border-bottom:1px solid var(--ui-line);display:flex;align-items:center;gap:5px;border-radius:6px;padding-right:8px;flex:none}
.ui.knowledge-search .result-line .list-row{min-width:0;flex:1;text-align:left;border:0;padding:11px 13px;gap:14px;white-space:normal;background:none}
.list-row .grow{display:grid;gap:3px;overflow-wrap:anywhere}
.list-row b{font-size:15px;font-weight:600;color:var(--ui-ink)}
.list-row span span{color:var(--ui-muted);font-size:14px;line-height:1.55}
.list-row :deep(mark){color:#3c300c;background:#f6e093;border-radius:2px}
.list-row svg{color:var(--ui-muted);flex:none}
.ask:not(:focus){opacity:.64}
footer,.sheet-body p{justify-content:space-between;color:var(--ui-muted);font-size:13px;border:0;padding:13px 20px}
footer{border-top:1px solid var(--ui-line)}
</style>
