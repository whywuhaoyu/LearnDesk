<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,ref,shallowRef,watch} from 'vue'
import {ArrowDown,ArrowLeft,ArrowRight,ArrowUp,BookmarkPlus,ChevronDown,Compass,Plus,Search,X} from 'lucide-vue-next'
import {
  canOpenInquirySource,changeClue,endInquiryFocus,getInquiry,inquiryClueUpdates,inquiryError,inquiryFocus,
  listInquiryClues,openInquirySource,previewInquiryClue,previewInquirySource,samePassage,
  searchInquirySources,sourceKinds,sourcePlace,type InquiryClue,type InquiryDetail,type InquirySource
} from '../inquiry'

const props=defineProps<{doc:InquiryDetail;locked:boolean;open:boolean}>()
const emit=defineEmits<{
  toggle:[open:boolean];trail:[items:InquirySource[]];compare:[source:InquirySource];capture:[source:InquirySource]
}>()
const clues=shallowRef<InquiryClue[]>(props.doc.clues),manual=ref(false),loading=ref(false),clueError=ref('')
const query=ref(''),searching=ref(false),results=shallowRef<InquirySource[]>([]),total=ref(0),error=ref('')
const searchBox=ref<HTMLInputElement>(),angle=ref(''),expanded=ref(false),manualCount=ref(6)
const pending=ref(false),lastHidden=shallowRef<InquiryClue>()
const sort=ref<'match'|'date'>('match'),folded=ref(false),showLater=ref(false)
let fetchClues:AbortController|undefined,fetchSources:AbortController|undefined,timer:ReturnType<typeof setTimeout>
const focus=computed(()=>inquiryFocus.value?.id===props.doc.id)
const active=computed(()=>clues.value.filter(c=>(['new','seen'].includes(c.state)||props.open&&showLater.value&&c.state==='later')&&
  !props.doc.evidence.some(e=>!e.removed&&samePassage(c.source,e.source))))
function subjects(source:InquirySource){
  const fields=source.fields?.split(/[×、]/).map(v=>v.trim()).filter(Boolean)
  return fields?.length?fields:[source.domain||source.courseTitle||sourceKinds[source.kind]||'其他资料']
}
const kept=computed(()=>{
  const rows:{source:InquirySource;relation:string;note:string}[]=[]
  function include(source:InquirySource,relation:string,note=''){
    if(!rows.some(row=>samePassage(row.source,source)))rows.push({source,relation,note})
  }
  for(const evidence of props.doc.evidence)if(!evidence.removed)include(evidence.source,evidence.relation,evidence.note)
  if(props.doc.source)include(props.doc.source,'提问出处')
  for(const source of props.doc.trail)if(!active.value.some(c=>samePassage(c.source,source)))include(source,'专题串读')
  return rows
})
const angles=computed(()=>[...new Set([...active.value,...kept.value].flatMap(row=>subjects(row.source)))])
const keptGroups=computed(()=>{
  const buckets=new Map<string,typeof kept.value>()
  for(const row of kept.value){
    const fields=subjects(row.source)
    if(angle.value&&!fields.includes(angle.value))continue
    const key=angle.value||fields[0]
    if(!buckets.has(key))buckets.set(key,[])
    buckets.get(key)!.push(row)
  }
  return [...buckets.entries()]
})
const filtered=computed(()=>{
  const rows=active.value.filter(c=>!props.open||!angle.value||subjects(c.source).includes(angle.value))
  if(props.open&&sort.value==='date')rows.sort((a,b)=>(b.source.date||'').localeCompare(a.source.date||''))
  return rows
})
const groups=computed(()=>{
  const buckets=new Map<string,InquiryClue[]>()
  for(const clue of filtered.value.slice(0,props.open?manualCount.value:expanded.value?filtered.value.length:1)){
    const key=props.open?(sort.value==='date'?clue.source.date:angle.value||subjects(clue.source)[0])||'相关段落':''
    if(!buckets.has(key))buckets.set(key,[])
    buckets.get(key)!.push(clue)
  }
  return [...buckets.entries()]
})
const inTrail=(source:InquirySource)=>props.doc.trail.some(s=>samePassage(s,source))
const suggested=computed(()=>{
  const items:InquirySource[]=[]
  for(const {source} of filtered.value){
    if(!inTrail(source)&&!items.some(item=>samePassage(item,source)))items.push(source)
  }
  return items.sort((a,b)=>(a.date||'').localeCompare(b.date||'')||Number(a.issue||0)-Number(b.issue||0))
})
watch(angles,values=>{if(angle.value&&!values.includes(angle.value))angle.value=''})
async function refresh(direct=false){
  if(direct)manual.value=true
  fetchClues?.abort()
  const request=fetchClues=new AbortController()
  loading.value=true;clueError.value=''
  try{
    const items=manual.value?(await listInquiryClues({id:props.doc.id,scope:'manual'},request.signal)).items:
      (await getInquiry(props.doc.id,request.signal)).clues
    if(request.signal.aborted)return
    clues.value=items
  }catch(e){if(!request.signal.aborted)clueError.value=inquiryError(e)}
  finally{if(!request.signal.aborted)loading.value=false}
}
watch(inquiryClueUpdates,()=>refresh())
watch(()=>[props.doc.title,props.doc.initial,props.doc.current,props.doc.evidenceCount,props.doc.archived,props.doc.paused,props.doc.status].join('\n'),()=>refresh())
watch(()=>props.open,open=>{
  if(open&&!manual.value)void refresh(true)
  if(!open&&manual.value){manual.value=false;showLater.value=false;angle.value='';void refresh()}
},{immediate:true})
async function respond(clue:InquiryClue,state:'later'|'dismissed'|'muted'|'new'){
  if(pending.value)return
  pending.value=true
  try{
    await changeClue(clue,state)
    lastHidden.value=state==='new'?undefined:clue
  }catch(e){clueError.value=inquiryError(e)}
  finally{pending.value=false}
}
function search(more=false){
  clearTimeout(timer);fetchSources?.abort();error.value=''
  if(!more){results.value=[];total.value=0}
  const q=query.value.trim()
  if(!q){searching.value=false;return}
  const request=fetchSources=new AbortController()
  searching.value=true
  timer=setTimeout(async()=>{
    try{
      const found=await searchInquirySources(q,request.signal,results.value.length,16)
      if(request.signal.aborted)return
      results.value=[...results.value,...found.items];total.value=found.total
    }catch(e){if(!request.signal.aborted)error.value=inquiryError(e)}
    finally{if(!request.signal.aborted)searching.value=false}
  },more?0:230)
}
watch(query,()=>search())
onBeforeUnmount(()=>{clearTimeout(timer);fetchSources?.abort();fetchClues?.abort()})
function move(index:number,by:number){
  const order=[...props.doc.trail]
  const [item]=order.splice(index,1)
  order.splice(index+by,0,item);emit('trail',order)
}
function add(source:InquirySource){
  if(!inTrail(source))emit('trail',[...props.doc.trail,source])
}
function begin(source:InquirySource){
  inquiryFocus.value={id:props.doc.id,title:props.doc.title}
  if(source.kind==='daily'||!canOpenInquirySource(source))previewInquirySource(source,props.doc.id)
  else openInquirySource(source)
}
function toggleFocus(){
  if(focus.value)endInquiryFocus()
  else{
    inquiryFocus.value={id:props.doc.id,title:props.doc.title}
    void nextTick(()=>searchBox.value?.focus())
  }
}
</script>
<template>
  <section class="iq-column iq-explore" :class="{unfolded:open}">
    <header v-if="open" class="iq-column">
      <div class="iq-line">
        <button class="link" @click="emit('toggle',false)"><ArrowLeft/>回到问题</button>
        <div class="iq-controls">
          <div class="switcher">
            <button :class="{active:sort==='match'}" @click="sort='match'">按关联度</button>
            <button :class="{active:sort==='date'}" @click="sort='date'">按时间</button>
          </div>
          <button :class="focus?'plain':'primary'" @click="toggleFocus"><Compass/>{{focus?'结束本次探索':'带着问题学习'}}</button>
        </div>
      </div>
      <span class="iq-caption">专题探索</span>
      <h1>从「{{doc.title}}」出发探索</h1>
      <div class="iq-row">
        <div class="iq-search iq-stretch"><Search/><input ref="searchBox" v-model="query" type="search" maxlength="1000"
          aria-label="查找相关资料" placeholder="检索文章原句、课程、笔记或实验记录"></div>
        <button :disabled="loading" @click="refresh(true)">重新查找线索</button>
      </div>
    </header>
    <div v-if="active.length||open&&kept.length||lastHidden||clueError||manual||loading" class="iq-column">
      <div v-if="!open" class="iq-line iq-discovery">
        <h2>最近发现</h2>
        <button class="plain" :aria-expanded="!folded" :aria-label="folded?'展开线索':'收起线索'" @click="folded=!folded"><ChevronDown/></button>
      </div>
      <template v-if="open||!folded">
      <div v-if="angles.length>1&&open" class="iq-row">
        <button class="link" :class="{active:!angle}" :aria-pressed="!angle" @click="angle=''">不同角度</button>
        <button v-for="name in angles" :key="name" class="link" :class="{active:angle===name}" :aria-pressed="angle===name" @click="angle=name">{{name}}</button>
      </div>
      <label v-if="open&&clues.some(c=>c.state==='later')" class="iq-option"><input type="checkbox" v-model="showLater">也看暂时放下的线索</label>
      <div v-for="[key,items] of groups" :key="key" class="iq-topic">
        <div v-if="open" class="iq-column">
          <h2>{{key}}</h2><small>{{items.length}} 条线索</small>
        </div>
        <div class="iq-column">
      <article v-for="(clue,i) in items" :key="clue.id" class="iq-suggestion">
        <span v-if="open" class="iq-caption">{{String(i+1).padStart(2,'0')}}</span>
        <div>
          <div class="iq-line">
            <button class="iq-inline iq-stretch" @click="previewInquiryClue(clue)">{{clue.source.title}}</button>
            <button v-if="open" class="link" @click="begin(clue.source)">打开阅读 <ArrowRight/></button>
          </div>
          <p class="iq-metadata">{{clue.source.date}} · 第 {{clue.source.issue}} 篇 {{clue.source.section?' · '+clue.source.section:''}}</p>
          <p class="iq-subtle"><span class="iq-confirmed" v-if="open">关联理由　</span>{{clue.reason}}</p>
          <div class="iq-row">
            <button class="link" @click="previewInquiryClue(clue)">查看原段</button>
            <button class="link" @click="emit('compare',clue.source)">对照理解</button>
            <button class="link" :disabled="locked" @click="emit('capture',clue.source)">加入证据</button>
            <button v-if="open" class="link" :disabled="locked||inTrail(clue.source)" @click="add(clue.source)">{{inTrail(clue.source)?'已在串读中':'加入串读'}}</button>
            <button v-if="clue.state!=='later'" class="plain" :disabled="pending" @click="respond(clue,'later')">暂时放下</button>
            <button v-else class="plain" :disabled="pending" @click="respond(clue,'new')">恢复提示</button>
            <button class="plain" :disabled="pending" @click="respond(clue,'dismissed')">不相关</button>
          </div>
        </div>
      </article>
        </div>
      </div>
      <button v-if="!open&&filtered.length>1" class="link" @click="expanded=!expanded">{{expanded?'收起':'再看 '+(filtered.length-1)+' 条线索'}}</button>
      <button v-if="open&&filtered.length>manualCount" class="link" @click="manualCount+=6">查看更多线索</button>
      <div v-if="lastHidden" class="iq-row"><small>已收起这条建议。</small><button class="link" :disabled="pending" @click="respond(lastHidden,'new')">撤销</button></div>
      <small v-if="loading" role="status">正在核对文章原段…</small>
      <div v-else-if="clueError" class="iq-row"><span class="error-text" role="alert">{{clueError}}</span><button @click="refresh()">重试</button></div>
      <p v-else-if="manual&&!active.length&&!kept.length" class="iq-subtle">目前没有找到足以直接关联的新段落。可以换个关键词查资料，或先记下还需要什么证据。</p>
      <template v-if="open">
        <div v-for="[name,items] in keptGroups" :key="'kept-'+name" class="iq-topic iq-kept">
          <div class="iq-column"><h2>{{name}}</h2><small>已有资料 · {{items.length}} 条</small></div>
          <div class="iq-column">
            <article v-for="({source,relation,note},index) in items" :key="index" class="iq-suggestion">
              <span class="iq-caption">{{String(index+1).padStart(2,'0')}}</span>
              <div>
                <button class="iq-inline" @click="previewInquirySource(source,doc.id)">{{source.title}}</button>
                <p class="iq-metadata">{{relation}} · {{subjects(source).join(' × ')}}</p>
                <p v-if="source.quote" class="iq-overflow">{{source.quote}}</p>
                <p v-if="note" class="iq-subtle iq-overflow">{{note}}</p>
                <div class="iq-row">
                  <button class="link" @click="begin(source)">回到出处</button>
                  <button class="link" @click="emit('compare',source)">对照理解</button>
                  <button class="link" :disabled="locked||inTrail(source)" @click="add(source)">{{inTrail(source)?'已在串读中':'加入串读'}}</button>
                </div>
              </div>
            </article>
          </div>
        </div>
      </template>
      </template>
    </div>
    <template v-if="open">
      <div v-if="query.trim()" class="iq-column iq-search-results">
      <article v-for="(source,i) in results" :key="i" class="iq-result">
        <span class="iq-metadata">{{sourceKinds[source.kind]||'资料'}} · {{sourcePlace(source)}}</span>
        <p v-if="source.quote" class="iq-overflow">{{source.quote}}</p>
        <div class="iq-row">
          <button class="link" @click="begin(source)">带着问题查看</button>
          <button class="link" @click="emit('compare',source)">临时对照</button>
          <button class="link" :disabled="locked" @click="emit('capture',source)"><BookmarkPlus/>加入证据</button>
          <button class="link" :disabled="locked||inTrail(source)" @click="add(source)">{{inTrail(source)?'已在串读中':'加入串读'}}</button>
        </div>
      </article>
      <p v-if="searching" class="iq-subtle">正在本机查找…</p>
      <div v-else-if="error" class="iq-row"><span class="error-text">{{error}}</span><button @click="search()">重试</button></div>
      <p v-else-if="query.trim()&&!results.length" class="iq-subtle">没有匹配的内容。可缩短词组，或用空格分开关键词。</p>
      <button v-else-if="results.length<total" class="link" @click="search(true)">查看更多（{{results.length}} / {{total}}）</button>
      </div>
      <section v-if="doc.trail.length||suggested.length" class="iq-column">
        <div class="iq-line">
          <h3>专题串读</h3>
          <button v-if="suggested.length" :disabled="locked||loading||pending" @click="emit('trail',[...doc.trail,...suggested])"><Plus/>按归档时间加入 {{suggested.length}} 条线索</button>
        </div>
        <p v-if="!doc.trail.length" class="iq-subtle">按文章归档先后整理当前线索。串读顺序可以调整，不计入课程进度。</p>
        <div v-for="(source,i) of doc.trail" :key="i" class="iq-line">
          <span class="iq-caption">{{String(i+1).padStart(2,'0')}}</span>
          <button class="iq-inline iq-stretch" @click="begin(source)">{{sourcePlace(source)}}</button>
          <div class="iq-controls">
            <button class="compact" aria-label="向前移动" :disabled="locked||i===0" @click="move(i,-1)"><ArrowUp/></button>
            <button class="compact" aria-label="向后移动" :disabled="locked||i===doc.trail.length-1" @click="move(i,1)"><ArrowDown/></button>
            <button class="compact" aria-label="从串读中移除" :disabled="locked" @click="emit('trail',doc.trail.filter((_,n)=>n!==i))"><X/></button>
          </div>
        </div>
      </section>
    </template>
  </section>
</template>
<style scoped>
.iq-explore:empty{display:none}
.iq-explore .iq-discovery{border-bottom:1px solid var(--ui-line);padding-bottom:11px}
.iq-explore .iq-discovery h2{font:600 16px/1.55 var(--font-ui)}
.iq-explore .iq-discovery h2::before,.iq-explore .iq-topic h2::before{content:'';display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--iq-green);vertical-align:2px;margin-right:10px}
.iq-explore .iq-discovery button[aria-expanded=false] svg{transform:rotate(-90deg)}
.iq-explore.unfolded{container-type:inline-size}
.iq-explore.unfolded header{order:-2;border-bottom:1px solid var(--ui-line);padding-bottom:26px}
.iq-explore.unfolded header h1{font:600 clamp(23px,2.15vw,31px)/1.55 var(--iq-serif)}
.iq-explore.unfolded .iq-topic{display:grid;grid-template-columns:minmax(165px,1fr) minmax(0,3fr);gap:26px;padding-block:14px 26px;border-bottom:1px solid var(--ui-line)}
.iq-explore.unfolded .iq-topic h2{font-size:19px}
.iq-explore.unfolded .iq-topic:nth-child(even) h2::before{background:var(--iq-brass)}
.iq-explore.unfolded .iq-suggestion{display:grid;grid-template-columns:28px minmax(0,1fr);gap:12px;padding:19px 22px;background:var(--iq-paper);border:1px solid var(--ui-line);border-radius:6px}
.iq-explore.unfolded .iq-suggestion button.iq-inline{font:600 18px/1.7 var(--iq-serif);color:var(--ui-ink)}
.iq-explore.unfolded .iq-suggestion .iq-subtle{border-top:1px solid var(--ui-line);padding:12px 0 5px;margin-top:11px}
.iq-explore .iq-search-results{order:-1}
.iq-explore .iq-suggestion .iq-caption{font-size:17px;font-variant-numeric:tabular-nums}
.iq-explore .iq-suggestion .iq-inline{font-weight:600;font-size:16px}
.iq-explore .iq-suggestion p,.iq-explore .iq-result p{margin:5px 0}
.iq-explore .iq-result{padding-bottom:12px;border-bottom:1px solid var(--ui-line)}
.iq-explore .link,.iq-explore .plain{font-size:13px;padding:3px 1px}
.iq-explore .iq-search{min-width:min(100%,220px)}
@container(max-width:680px){.iq-explore.unfolded .iq-topic{grid-template-columns:minmax(0,1fr);gap:10px}.iq-explore.unfolded .iq-suggestion{padding:14px 11px;gap:6px}}
</style>
