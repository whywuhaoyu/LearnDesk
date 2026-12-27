<script setup lang="ts">
import {computed,watch,type Directive} from 'vue'
import {ArrowLeftRight,BookOpen,Check,ChevronLeft,Highlighter,NotebookPen,Save} from 'lucide-vue-next'
import {inquiryDate,inquirySourceAction,previewInquirySource,samePassage,sourcePlace,type ComparisonView,type InquiryDetail,type InquirySource} from '../inquiry'

type Side={id:string;label:string;text:string;context?:string;source?:InquirySource;evidenceId?:string}
const props=defineProps<{doc:InquiryDetail;locked:boolean;view:ComparisonView;saved:string}>()
const left=defineModel<string>('left',{required:true}),right=defineModel<string>('right',{required:true})
const visible=defineModel<number>('side',{required:true})
const text=defineModel<string>('text',{required:true}),reason=defineModel<string>('reason',{required:true})
const emit=defineEmits<{back:[];save:[evidenceIds:string[]];note:[body:string];reference:[source:InquirySource]}>()
const selections=props.view.selections
const vPanePosition:Directive<HTMLElement,string>={
  mounted(el,{value}){el.scrollTop=props.view.offsets[value]||0}
}
// 串读顺序可以更改。保留本次对照中每个来源的位置，绝不按新的下标替换它。
const slot=(s:InquirySource)=>props.view.trail.findIndex(t=>samePassage(t,s)&&t.version===s.version&&t.contentVersion===s.contentVersion)
watch(()=>props.doc.trail,items=>{
  for(const s of items)if(slot(s)<0)props.view.trail.push(s)
},{immediate:true,flush:'sync'})
const linked=computed(()=>{
  const source=props.view.candidate
  return source&&props.doc.evidence.find(e=>!e.removed&&samePassage(e.source,source))?.id
})
const options=computed<Side[]>(()=>{
  const doc=props.doc
  const list:Side[]=[]
  const addSource=(id:string,label:string,source:InquirySource,context?:string,evidenceId?:string)=>{
    list.push({id,label:label+' · '+source.title,source,text:source.quote||source.section||source.title,context,evidenceId})
  }
  if(doc.initial.trim())list.push({id:'initial',label:'最初的想法',text:doc.initial})
  for(const v of doc.versions)list.push({id:v.id,label:(v.kind==='explain'?'个人解释':'主动回忆')+' · '+inquiryDate(v.createdAt),
    text:v.text,context:[v.reason,v.uncertain].filter(Boolean).join('\n')})
  for(const check of doc.checks)list.push({id:check.id,label:'实践验证 · '+inquiryDate(check.createdAt),text:check.text,context:check.basis})
  if(doc.source)addSource('original','提问出处',doc.source)
  for(const e of doc.evidence)if(!e.removed)addSource(e.id,e.relation,e.source,e.note,e.id)
  for(const [i,item] of doc.trail.entries())addSource('trail-'+slot(item),'串读 '+(i+1),item)
  if(props.view.candidate&&!linked.value)addSource('candidate','待核对的资料',props.view.candidate)
  list.push({id:'question',label:'我的问题',text:doc.title})
  return list
})
const selected=computed(()=>[left.value,right.value].map(id=>options.value.find(o=>o.id===id)))
const paired=computed(()=>selected.value.every(Boolean)&&left.value!==right.value)
const evidenceIds=computed(()=>selected.value.flatMap(item=>item?.evidenceId?[item.evidenceId]:[]))
const note=computed(()=>{
  const lines=[props.doc.title,'']
  selected.value.forEach((item,index)=>{
    if(!item)return
    lines.push((index?'乙　':'甲　')+(item.source?sourcePlace(item.source):item.label),selections[item.id]||item.text,'')
  })
  if(reason.value.trim())lines.push('共同点与差异',reason.value.trim(),'')
  if(text.value.trim())lines.push('我的判断',text.value.trim())
  return lines.join('\n').trim()
})
const noteSaved=computed(()=>props.doc.evidence.some(e=>!e.removed&&e.source.kind==='note'&&e.source.quote===note.value))
watch(options,list=>{
  if(!left.value&&!right.value&&!props.view.candidate){
    const pair=list.filter(item=>item.evidenceId)
    if(pair.length>=2){left.value=pair[0].id;right.value=pair[1].id;return}
  }
  // 用户可能先交换两侧，或在弹窗中把证据加到别的问题。只替换本题中确实对应的那一侧。
  const target=linked.value||'candidate'
  const resolve=(id:string)=>id==='candidate'?target:id
  if(linked.value){
    if(selections.candidate)selections[linked.value]=selections.candidate
    if(props.view.offsets.candidate)props.view.offsets[linked.value]=props.view.offsets.candidate
    delete selections.candidate
    delete props.view.offsets.candidate
  }
  const latest=props.doc.versions.filter(v=>v.kind==='explain').at(-1)
  const preferred=latest?.id||(props.doc.initial.trim()?'initial':props.doc.source?'original':'question')
  const second=resolve(right.value)
  // 仅初始化空侧。原证据被解除时保留输入，要求用户核对后重选。
  const first=resolve(left.value)||(preferred!==second?preferred:list.find(o=>o.id!==second)?.id||'')
  left.value=first
  right.value=second||(props.view.candidate&&first!==target?target:
    [...props.doc.evidence].reverse().find(e=>!e.removed&&e.id!==first)?.id)||list.find(o=>o.id!==first)?.id||''
},{immediate:true})
function sideSelection(event:MouseEvent,item?:Side){
  if(!item)return
  const selection=window.getSelection(),pane=event.currentTarget as HTMLElement
  if(!selection?.rangeCount||selection.isCollapsed||!pane.contains(selection.anchorNode)||!pane.contains(selection.focusNode))return
  const quote=selection.toString().trim()
  if(quote)selections[item.id]=quote
}
function swap(){
  const old=left.value;left.value=right.value;right.value=old
}
</script>
<template>
  <section class="iq-column iq-compare">
    <header class="iq-line">
      <button class="link" @click="emit('back')"><ChevronLeft/>回到问题</button>
      <h2>证据对照</h2>
      <button class="plain" :disabled="!right" @click="swap"><ArrowLeftRight/>交换两侧</button>
    </header>
    <h1>{{doc.title}}</h1>
    <div v-if="options.length<2&&!right" class="iq-hint">
      目前只有问题本身。可先补充一条资料或自己的想法，再进行对照。
    </div>
    <template v-else>
      <p v-if="!paired" class="iq-hint" role="alert">原来的对照资料已变化。文字仍在，请重新选择两侧内容再保存。</p>
      <div class="iq-row iq-compare-tabs">
        <button :class="{active:visible===0}" @click="visible=0">左侧内容</button>
        <button :class="{active:visible===1}" @click="visible=1">右侧内容</button>
      </div>
      <div class="iq-panes">
        <article v-for="(item,i) in selected" :key="i" class="iq-pane" :class="{inactive:visible!==i}">
          <div class="iq-row">
            <span class="iq-caption">{{i?'乙':'甲'}}</span>
            <select class="iq-stretch" :aria-label="i?'右侧对照内容':'左侧对照内容'" :value="i?right:left"
              @change="i?right=($event.target as HTMLSelectElement).value:left=($event.target as HTMLSelectElement).value">
              <option v-if="!item" :value="i?right:left" disabled>原来源不可用，请重选</option>
              <option v-for="option in options" :key="option.id" :value="option.id" :disabled="option.id===(i?left:right)">{{option.label}}</option>
            </select>
          </div>
          <section v-if="item" :key="item.id" v-pane-position="item.id" class="iq-pane-body iq-column"
            @scroll="view.offsets[item.id]=($event.currentTarget as HTMLElement).scrollTop" @mouseup="sideSelection($event,item)">
            <div v-if="item.source" class="iq-metadata">{{sourcePlace(item.source)}}</div>
            <p class="iq-prose">{{item.text}}</p>
            <blockquote v-if="item.context" class="iq-quote">{{item.context}}</blockquote>
          </section>
          <footer v-if="item" class="iq-line">
            <button v-if="item.source" class="link" @click="previewInquirySource(item.source,doc.id)"><BookOpen/>{{item.source.kind==='daily'?inquirySourceAction(item.source):'查看记录'}}</button>
            <button v-if="item.source&&item.id==='candidate'" class="link" :disabled="locked" @click="emit('reference',item.source)">加入证据</button>
            <button v-if="selections[item.id]" class="link" @click="delete selections[item.id]"><Check/>已选 {{selections[item.id].length}} 字 · 清除</button>
            <small v-else><Highlighter/>可选取片段写入笔记</small>
          </footer>
        </article>
      </div>
      <section class="iq-column iq-writing">
        <div class="iq-line"><h2>我的判断</h2><small>两边的前提、样本和结论范围一致吗？</small></div>
        <label>共同点与差异<textarea v-model="reason" rows="2" :disabled="locked" maxlength="10000" placeholder="记录两条资料分别说明了什么，哪些地方还不能直接比较。"/></label>
        <label>现在怎样理解<textarea v-model="text" rows="3" :disabled="locked" maxlength="20000" placeholder="写下你的判断，或指出区分这两种解释还需要什么。"/></label>
        <div class="iq-line">
          <small v-if="note.length>20000">笔记超过两万字。请在两侧选取较短的原文片段。</small>
          <small v-else-if="saved" role="status" class="iq-confirmed">{{saved}}</small>
          <small v-else>文字会保存为问题草稿。确认后才建立新版本。</small>
          <div class="iq-controls">
            <button :disabled="locked||!paired||noteSaved||note.length>20000||!reason.trim()&&!text.trim()" @click="emit('note',note)"><NotebookPen/>{{noteSaved?'已另存为笔记':'另存为笔记'}}</button>
            <button class="primary" :disabled="locked||!paired||!text.trim()" @click="emit('save',evidenceIds)"><Save/>保存新解释</button>
          </div>
        </div>
      </section>
    </template>
  </section>
</template>
<style scoped>
.iq-compare{width:min(1180px,100%);margin:0 auto;container-type:inline-size}
.iq-compare h1{font:700 clamp(22px,2.05vw,29px)/1.55 var(--font-ui)}
.iq-compare header{border-bottom:1px solid var(--ui-line);padding-bottom:13px}
.iq-compare .iq-compare-tabs{display:none}
.iq-compare .iq-panes{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:22px}
.iq-compare .iq-pane{display:flex;flex-direction:column;background:var(--iq-paper);border:1px solid var(--ui-line);border-radius:7px;padding:18px 22px 12px;gap:12px;min-width:0}
.iq-compare .iq-pane-body{min-height:clamp(122px,17vh,240px);max-height:clamp(190px,30vh,370px);overflow:auto;user-select:text;padding-right:5px;border-top:1px solid var(--ui-line);padding-top:12px}
.iq-compare .iq-pane-body .iq-prose{font-size:16px;line-height:1.9}
.iq-compare .iq-pane footer{margin-top:auto;border-top:1px solid var(--ui-line);padding-top:7px;min-height:42px}
.iq-compare .iq-pane footer small svg{vertical-align:middle;width:14px}
.iq-compare .iq-writing{padding:20px 24px;border:1px solid var(--ui-line);border-radius:7px;background:var(--iq-paper);gap:12px}
.iq-compare .iq-writing textarea{min-height:4.5em;font-size:15px}
@container(max-width:770px){
  .iq-compare .iq-compare-tabs{display:flex}
  .iq-compare .iq-panes{display:block}
  .iq-compare .iq-pane.inactive{display:none}
}
</style>
