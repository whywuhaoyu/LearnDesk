<script setup lang="ts">
import {computed,nextTick,onMounted,ref} from 'vue'
import {ArrowDown,ArrowRight,ArrowUp,BookOpen,Check,CirclePlay,Eye,FileText,GripVertical,ListChecks,LockKeyhole,NotebookPen,Plus,Search,Trash2,Video,X} from 'lucide-vue-next'
import {freshLesson,uid,type Lesson} from '../course'
import {collator,libraryResource,librarySources,pairs,stem,type LibraryItem as Item} from '../courseLibrary'
import {materialNames} from '../material_types'
import type {Bank} from '../types'
const props=defineProps<{banks:Bank[]}>()
const emit=defineEmits<{apply:[lessons:Lesson[]];back:[];library:[]}>()
type Group={id:string;title:string;items:Item[]}
const all=ref<Item[]>([]),groups=ref<Group[]>([]),query=ref(''),kind=ref(''),loading=ref(false),error=ref('')
const names={...materialNames,document:'讲义',book:'教材'}
const icons={book:BookOpen,video:Video,document:FileText,note:NotebookPen,bank:ListChecks}
const filters=[['','全部'],['video','视频'],['document','讲义']]
const extraKinds=computed(()=>(['book','note','bank'] as const).filter(k=>all.value.some(row=>row.kind===k)))
const discard=ref<HTMLDialogElement>(),preview=ref<HTMLDialogElement>(),previewing=ref<Group>()
const chapters=ref<HTMLElement>(),moving=ref<Group>(),over=ref('')
const key=(r:Item)=>r.kind+'/'+r.id
const number=(n:number)=>String(n).padStart(2,'0')
const selected=computed(()=>new Map(groups.value.flatMap((g,i)=>g.items.map(r=>[key(r),i+1] as const))))
const filtered=computed(()=>all.value.filter(i=>(!kind.value||kind.value===i.kind)&&i.title.toLowerCase().includes(query.value.toLowerCase().trim())))
const limit=ref(60)
const dirty=computed(()=>groups.value.length>0)
defineExpose({dirty})
function description(item:Item){
  const chapter=selected.value.get(key(item))
  return [item.kind==='document'?'PDF 讲义':names[item.kind],item.category_path?.join(' / '),
    chapter?'第 '+number(chapter)+' 节':''].filter(Boolean).join(' · ')
}
async function load(){
  loading.value=true;error.value=''
  try{
    const items:Item[]=await librarySources()
    items.push(...props.banks.map(b=>({id:b.id,title:b.title,kind:'bank' as const})))
    all.value=items.sort((a,b)=>collator.compare(a.title,b.title))
  }catch(e){error.value=String(e)}finally{loading.value=false}
}
onMounted(load)
function back(){
  groups.value=[]
  emit('back')
}
async function blank(){
  groups.value.push({id:uid(),title:'',items:[]})
  await nextTick()
  chapters.value?.querySelector<HTMLInputElement>('article:last-of-type .chapter-title')?.focus()
}
async function inspect(g:Group){
  previewing.value=g
  await nextTick()
  preview.value?.showModal()
}
function insert(r:Item,match=true){
  const targets=match?groups.value.filter(g=>!g.items.some(x=>x.kind===r.kind)&&g.items.some(x=>pairs(x,r,all.value))):[]
  if(targets.length===1){targets[0].items.push(r);return}
  const row={id:uid(),title:stem(r.title).slice(0,250),items:[r]}
  const idx=match?groups.value.findIndex(g=>collator.compare(g.title,row.title)>0):-1
  groups.value.splice(idx<0?groups.value.length:idx,0,row)
}
function remove(r:Item){
  const group=groups.value.find(g=>g.items.some(x=>key(x)===key(r)))
  if(!group)return
  group.items=group.items.filter(x=>key(x)!==key(r))
  if(!group.items.length)groups.value.splice(groups.value.indexOf(group),1)
}
function assign(r:Item,groupId:string){
  const dest=groups.value.find(g=>g.id===groupId)
  if(groupId&&!dest||dest?.items.some(item=>key(item)===key(r)))return
  remove(r)
  if(dest)dest.items.push(r)
  else insert(r,false)
}
function drag(event:DragEvent,g:Group){
  moving.value=g
  event.dataTransfer?.setData('text/plain',g.id)
}
function clearDrag(){
  moving.value=undefined;over.value=''
}
function move(g:Group|undefined,index:number){
  if(!g||index<0||index>=groups.value.length)return
  const old=groups.value.indexOf(g)
  if(old>=0)groups.value.splice(index,0,...groups.value.splice(old,1))
  clearDrag()
}
function apply(){
  emit('apply',groups.value.map(g=>{
    const resources=g.items.filter(r=>r.kind!=='bank').map(libraryResource)
    const video=resources.find(r=>r.kind==='video')
    if(video)video.primary=true
    return {...freshLesson(),title:g.title.trim(),resources,bank_ids:g.items.filter(i=>i.kind==='bank').map(i=>i.id)}
  }))
}
</script>
<template>
  <main class="ui panel collect-library">
    <header class="workflow">
      <ol aria-label="建课步骤">
        <li aria-current="step"><b>1</b><span><span class="step-index">第一步 · </span>选择并配对<span class="step-detail">视频与讲义</span></span></li>
        <li><ArrowRight aria-hidden="true"/><b>2</b><span><span class="step-index">第二步 · </span>课程编排</span></li>
      </ol>
      <div class="row">
        <button class="plain" @click="dirty?discard?.showModal():back()">返回</button>
        <button class="primary" :disabled="!dirty||groups.some(g=>!g.title.trim())" @click="apply">进入课程编排<ArrowRight/></button>
      </div>
    </header>
    <dialog ref="discard" aria-label="放弃本次选材">
      <h3>{{selected.size?'放弃已选的 '+selected.size+' 项资料？':'放弃本次分节？'}}</h3>
      <p>返回后将清空本次选择和分节，已编排的课程和原资料不受影响。</p>
      <div class="row"><button autofocus @click="discard?.close()">继续挑选</button><button @click="back">放弃选择并返回</button></div>
    </dialog>
    <dialog ref="preview" aria-label="预览配对" @close="previewing=undefined">
      <template v-if="previewing">
        <div class="row between"><h3>{{previewing.title||'未命名小节'}}</h3><button class="compact" autofocus aria-label="关闭预览" @click="preview?.close()"><X/></button></div>
        <div v-for="r in previewing.items" :key="key(r)" class="preview-resource">
          <component :is="icons[r.kind]"/><div><small>{{description(r)}}</small><div>{{r.title}}</div></div>
        </div>
        <p class="muted">保存课程后可在课堂中打开这些资料，原件保持不变。</p>
      </template>
    </dialog>
    <section class="intro">
      <h1>从已有资料建立课程</h1>
      <p>勾选资料后，系统会按名称和序号建议分节。你可以调整配对、顺序和小节标题，不会改动原件。</p>
    </section>
    <div class="columns">
      <section class="inventory" aria-labelledby="inventory-title">
        <header class="inventory-header">
          <div class="inventory-count">
            <h2 id="inventory-title">资料馆待选</h2><small aria-live="polite">已选 {{selected.size}} 项</small>
          </div>
          <div class="filters" role="group" aria-label="资料类型">
            <button v-for="[value,label] in filters" :key="value" :aria-pressed="kind===value" @click="kind=value">{{label}}</button>
            <select v-if="extraKinds.length" aria-label="其他资料类型" :class="{current:extraKinds.some(k=>k===kind)}"
              :value="extraKinds.some(k=>k===kind)?kind:''" @change="kind=($event.target as HTMLSelectElement).value">
              <option value="" disabled>更多</option>
              <option v-for="k in extraKinds" :key="k" :value="k">{{names[k]}}</option>
            </select>
          </div>
        </header>
        <div class="find-stock">
          <Search aria-hidden="true"/><input type="search" v-model="query" aria-label="查找已有资料" placeholder="按资料标题查找"/>
        </div>
        <div class="inventory-list">
          <p v-if="error" role="alert" class="error-text">{{error}}<button class="link" @click="load">重试</button></p>
          <p v-else-if="loading" role="status">正在读取本机资料…</p>
          <p v-else-if="!all.length">资料馆里还没有资料。可以先添加视频、讲义或笔记，也可以新建空白小节，在下一步直接添加文件。
            <button v-if="!dirty" class="link" @click="emit('library')">去学习资料</button>
          </p>
          <p v-else-if="!filtered.length">没有匹配的资料。<button class="link" @click="query='';kind=''">清除筛选</button></p>
          <label v-for="item in filtered.slice(0,limit)" :key="key(item)" class="stock candidate" :class="{chosen:selected.has(key(item))}">
            <span class="tick"><input type="checkbox" :checked="selected.has(key(item))" @change="selected.has(key(item))?remove(item):insert(item)"/><Check aria-hidden="true"/></span>
            <span class="candidate-copy">
              <span class="candidate-title"><component :is="icons[item.kind]" :data-kind="item.kind"/><span class="clip" :title="item.title">{{item.title}}</span></span>
              <small class="clip" :title="description(item)">{{description(item)}}</small>
            </span>
          </label>
          <button class="link" v-if="limit<filtered.length" @click="limit+=60">显示更多</button>
        </div>
      </section>
      <section class="matches" aria-labelledby="matches-title">
        <header class="matches-header">
          <h2 id="matches-title">章节配对与预览</h2>
          <small>共 {{groups.length}} 个小节<span v-if="groups.length>1"> · 拖动手柄调整顺序</span></small>
          <button class="link" @click="blank"><Plus/>新建空白小节</button>
        </header>
        <div class="chapter-list" ref="chapters">
          <div v-if="!dirty" class="empty">
            <div><Video/><Plus/><FileText/></div>
            <h3>勾选一项资料，开始分节</h3>
            <p>同名视频和讲义会放在一起。配对不明确时会分开列出，你可以手动合并。</p>
          </div>
          <article v-for="(g,i) in groups" :key="g.id" :class="{destination:over===g.id&&moving!==g}"
            @dragover.prevent="moving&&(over=g.id)" @drop.prevent="move(moving,i)">
            <header class="chapter-header">
              <span class="handle" draggable="true" title="拖动调整小节顺序" @dragstart="drag($event,g)" @dragend="clearDrag"><GripVertical/></span>
              <span class="section-number">第 {{number(i+1)}} 节</span>
              <input v-model="g.title" class="chapter-title" :aria-label="'第 '+(i+1)+' 节标题'" maxlength="250" placeholder="输入小节标题" :title="g.title||'输入小节标题'"/>
              <small class="safe"><LockKeyhole/>不改变原件</small>
            </header>
            <div v-if="g.items.length" class="pairs">
              <div class="stock paired" v-for="r in g.items" :key="key(r)" :data-kind="r.kind">
                <span class="type-icon"><component :is="r.kind==='video'?CirclePlay:icons[r.kind]"/></span>
                <div class="pair-info">
                  <small>关联{{names[r.kind]}}</small>
                  <span class="clip" :title="r.title">{{r.title}}</span>
                  <select aria-label="调整资料归属" :value="g.id" :disabled="groups.length===1&&g.items.length===1" @change="assign(r,($event.target as HTMLSelectElement).value)">
                    <option v-for="(h,n) in groups" :key="h.id" :value="h.id">第 {{n+1}} 节</option>
                    <option value="" v-if="g.items.length>1">单独成节</option>
                  </select>
                </div>
                <button class="compact unpair" aria-label="取消选择" :title="'取消选择 '+r.title" @click="remove(r)"><X/></button>
              </div>
            </div>
            <p v-else class="blank-hint">可从其他小节调整资料到这里，也可在下一步补充内容。</p>
            <footer class="chapter-actions">
              <div class="reorder" v-if="groups.length>1">
                <button class="compact" aria-label="上移小节" title="上移小节" :disabled="!i" @click="move(g,i-1)"><ArrowUp/></button>
                <button class="compact" aria-label="下移小节" title="下移小节" :disabled="i===groups.length-1" @click="move(g,i+1)"><ArrowDown/></button>
              </div>
              <button v-if="g.items.length" class="link" @click="inspect(g)"><Eye/>预览配对</button>
              <button class="plain" title="从本次编排中移除这一小节，不改动资料馆原件" @click="groups.splice(i,1)"><Trash2/>移除</button>
            </footer>
          </article>
        </div>
      </section>
    </div>
  </main>
</template>
<style scoped>
.ui.panel.collect-library{
  --ui-accent:var(--brand-ink);--line:1px solid var(--ui-line);
  container:library / inline-size;display:flex;flex-direction:column;align-self:center;
  width:100%;max-width:1480px;padding:24px clamp(16px,2.5vw,32px)
}
.workflow,.workflow ol,.workflow li,.inventory-header,.inventory-count,.filters,.matches-header,.chapter-header,.chapter-actions,.reorder,.safe{
  display:flex;align-items:center;gap:8px
}
.workflow{flex:none;justify-content:space-between;padding-bottom:16px;border-bottom:var(--line);gap:12px}
.workflow ol{padding:0;list-style:none;font-size:13px;color:var(--ui-muted);gap:12px}
.workflow li[aria-current]{color:var(--brand-ink);font-weight:600}
.workflow li b{display:grid;place-items:center;border-radius:50%;width:20px;height:20px;font-size:12px;font-weight:500;background:var(--nav-bg);border:var(--line)}
.workflow li[aria-current] b{color:var(--ui-on-accent);background:var(--brand-ink);border-color:transparent}
.workflow li svg{width:16px;color:var(--ui-ink);margin-right:4px}
.workflow button.primary{padding:7px 16px}
.intro{flex:none;margin:20px 0 24px}
.intro h1{font-size:25px;font-weight:700}
.intro p{margin-top:5px;color:var(--ui-muted);line-height:1.65}
.columns{flex:1;min-height:294px;display:grid;grid-template-columns:minmax(310px,37%) minmax(0,1fr);gap:clamp(18px,2.2vw,30px)}
.columns h2{font-size:15px;font-weight:700;white-space:nowrap}
.columns :is(.inventory,.matches){display:flex;flex-direction:column;min-width:0;min-height:0}
.inventory{container:inventory / inline-size;background:var(--paper);border:var(--line);border-radius:6px;overflow:hidden}
.inventory-header{padding:12px 16px;justify-content:space-between;flex-wrap:wrap;border-bottom:var(--line)}
.inventory-count small{font-size:12px;border-radius:12px;padding:2px 9px;background:var(--nav-bg);white-space:nowrap}
.filters{background:var(--nav-bg);border:var(--line);border-radius:7px;padding:2px;gap:0}
.filters :is(button,select){padding:4px 10px;background:transparent;border:0;border-radius:4px;color:var(--ui-muted);font-size:12px}
.filters select{width:auto;cursor:pointer;padding-inline:5px 0}
.filters button[aria-pressed=true],.filters select.current{background:var(--paper);color:var(--ui-ink);font-weight:600}
.find-stock{position:relative;margin:12px 12px 0}
.find-stock svg{position:absolute;left:10px;top:50%;transform:translateY(-50%);color:var(--ui-muted);pointer-events:none}
.find-stock input{padding:6px 10px 6px 34px;font-size:13px;background:var(--ui-page)}
.inventory-list,.chapter-list{flex:1;min-height:0;overflow:auto;overscroll-behavior:contain}
.inventory-list{padding:10px 12px 14px}
.inventory-list p{padding:15px 6px;color:var(--ui-muted);line-height:1.8}
.candidate{display:flex;align-items:flex-start;gap:12px;cursor:pointer;padding:11px 12px;border:var(--line);border-radius:6px}
.candidate+.candidate{margin-top:8px}
.candidate:hover{background:var(--ui-hover)}
.candidate.chosen{background:var(--ui-page);border-color:color-mix(in srgb,var(--brand-ink) 28%,var(--paper))}
.tick{position:relative;display:flex;margin-top:3px}
.tick input[type=checkbox]{appearance:none;padding:0;cursor:pointer;background:var(--ui-control);border:1px solid var(--ui-muted);border-radius:4px}
.tick input:checked{background:var(--brand-ink);border-color:var(--brand-ink)}
.tick svg{position:absolute;inset:1px;display:none;color:var(--ui-on-accent);width:14px;height:14px;stroke-width:3;pointer-events:none}
.tick input:checked+svg{display:block}
.candidate-copy,.pair-info{display:flex;flex:1;flex-direction:column;min-width:0}
.candidate-title{display:flex;align-items:center;gap:9px;min-height:22px;line-height:1.5}
.candidate-title svg{color:var(--ui-muted);width:16px;height:16px}
.chosen .candidate-title svg,.paired[data-kind=video] .type-icon{color:var(--brand-ink)}
.chosen .candidate-title svg[data-kind=document],.paired[data-kind=document] .type-icon{color:var(--copper)}
.candidate-copy small{margin-top:4px;font-size:12px}
.matches{container:matches / inline-size}
.matches-header{gap:10px;flex-wrap:wrap;margin:0 0 12px;min-height:23px}
.matches-header small{font-size:12px}
.matches-header .link{margin-left:auto;padding:0;font-size:13px;gap:4px}
.chapter-list{padding-right:4px}
.chapter-list article,.empty{border:var(--line);border-radius:6px;background:var(--paper)}
.chapter-list article{padding:15px 16px 12px;--inset:30px}
.chapter-list article+article{margin-top:16px}
.chapter-list article.destination{border-color:var(--ui-accent);box-shadow:inset 0 0 0 1px var(--ui-accent)}
.chapter-header{gap:5px;font-size:15px;font-weight:600}
.handle{display:grid;place-items:center;width:22px;height:30px;margin-right:4px;cursor:grab;flex:none}
.handle:active{cursor:grabbing}
.handle svg{pointer-events:none;stroke-width:2.8}
.section-number{flex:none;font-variant-numeric:tabular-nums}
.section-number::after{content:'·';margin-left:7px;color:var(--ui-muted)}
.chapter-header .chapter-title{flex:1;min-width:0;font-weight:600;padding:3px 5px;background:transparent;border-color:transparent;text-overflow:ellipsis}
.chapter-header .chapter-title:hover{border-color:var(--ui-line)}
.chapter-header .chapter-title:focus,.chapter-header .chapter-title:placeholder-shown{background:var(--ui-control);border-color:var(--ui-accent)}
.chapter-header .safe{flex:none;font-size:11px;gap:4px;background:var(--nav-bg);border-radius:4px;padding:2px 8px}
.safe svg{width:13px;height:13px}
.pairs,.blank-hint,.chapter-actions{margin-left:var(--inset)}
.pairs{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin-top:12px}
.paired{display:flex;align-items:center;gap:10px;padding:8px 8px 8px 10px;border:var(--line);background:var(--ui-page);border-radius:5px;min-width:0}
.paired:only-child{grid-column:1/-1}
.type-icon{display:grid;place-items:center;flex:none;width:40px;height:40px;border-radius:4px;color:var(--pine);background:color-mix(in srgb,currentColor 10%,transparent)}
.type-icon svg{font-size:18px;width:18px;height:18px;stroke-width:2}
.pair-info small{font-size:11px}
.pair-info .clip{font-size:13px;font-weight:500}
.pair-info select{width:max-content;font-size:12px;line-height:1.4;color:var(--ui-muted);background:transparent;border-color:transparent;padding:1px 0;margin:0 0 0 -4px;cursor:pointer}
.pair-info select:not(:disabled):hover{background:var(--ui-control);border-color:var(--ui-line)}
.pair-info select:disabled{appearance:none;cursor:default;padding-left:4px}
.paired .unpair{width:22px;height:22px;padding:2px;align-self:flex-start;color:var(--ui-muted)}
.paired .unpair svg,.chapter-actions svg,.matches-header svg{width:15px;height:15px}
.blank-hint{margin-top:10px;padding:13px;border:1px dashed var(--ui-line);border-radius:5px;color:var(--ui-muted);font-size:13px}
.chapter-actions{margin-top:12px;border-top:var(--line);padding-top:6px;justify-content:flex-end;gap:10px;flex-wrap:wrap}
.chapter-actions :is(.link,.plain){padding:3px 1px;gap:4px;font-size:13px}
.chapter-actions .plain,.reorder{color:var(--ui-muted)}
.reorder{margin-right:auto;gap:2px}
.reorder .compact{height:26px;width:28px}
.empty{padding:48px 22px;text-align:center;border-style:dashed}
.empty>div{display:flex;justify-content:center;align-items:center;gap:12px;color:var(--ui-accent);margin-bottom:16px}
.empty svg:not(:nth-child(2)){width:25px;height:25px}
.empty p{max-width:28em;margin:7px auto 0;color:var(--ui-muted);font-size:13px;line-height:1.8}
.collect-library dialog{width:min(460px,90%);margin:auto;padding:24px;color:inherit;overflow-wrap:anywhere;background:var(--paper);border:var(--line);border-radius:10px}
.collect-library dialog::backdrop{background:#11182866}
.collect-library dialog p{margin:12px 0;line-height:1.8}
.preview-resource{display:flex;align-items:flex-start;gap:12px;padding:14px 0;border-bottom:var(--line)}
.preview-resource svg{margin-top:2px;color:var(--ui-accent)}
@container inventory (max-width:374px){
  .inventory-header{padding:11px 10px;gap:6px}
  .inventory-count{gap:5px}.inventory-count small{padding-inline:6px}
  .filters button{padding-inline:7px}
}
@container matches (max-width:540px){
  .chapter-list article{--inset:0px;padding:12px}
  .pairs{grid-template-columns:minmax(0,1fr);gap:8px}
  .matches-header small span{display:none}
  .chapter-header .safe{display:none}
}
@container library (max-width:755px){
  .columns{display:flex;flex-direction:column;flex:none;gap:22px}
  .inventory{height:clamp(230px,42vh,390px)}
  .chapter-list{overflow:visible;padding:0}
  .step-detail{display:none}
  .workflow{position:sticky;top:-24px;z-index:2;background:var(--ui-page);padding-block:10px}
  .intro{margin:14px 0 18px}
  .intro h1{font-size:22px}
}
@container library (max-width:590px){
  .workflow{flex-wrap:wrap}
  .workflow .row{margin-left:auto}
  .step-index{display:none}
  .workflow ol{gap:7px}
  .workflow li{gap:5px}
}
</style>
