<script setup lang="ts">
import AssetPreview from './AssetPreview.vue'
import SourcePreview from './SourcePreview.vue'
import MasteryPicker from './MasteryPicker.vue'
import SpeechInput from './SpeechInput.vue'
import {speechAnswerLimit,type SpeechContext} from '../speech'
import {computed,nextTick,onMounted,onUnmounted,ref,watch,type UnwrapNestedRefs} from 'vue'
import {CircleCheck,AlertCircle,MessageCircleQuestion,Link2,ChevronLeft,ChevronRight,ChevronDown,Shuffle,RotateCcw,Check,Eye,EyeOff,Send,Search,SlidersHorizontal,MoreHorizontal,X,CheckCheck,BookOpen,LayoutGrid,PanelRight} from 'lucide-vue-next'
import {captureInquiry,markInquiry,inquiryDialogOpen} from '../inquiry'
import type {Desk} from '../desk'
import {api} from '../api'
import {kinds,ratings,sources,answerText,subjective,type Mastery} from '../types'
const props=defineProps<{d:UnwrapNestedRefs<Desk>;bankPickerOpen:boolean}>(),{d}=props
const emit=defineEmits<{manage:[];imports:[]}>()
const showPrevious=ref(false),referenceCollapsed=ref(true),search=ref(''),filterOpen=ref(false),chapterSelection=ref<string[]>([])
const layout=window.matchMedia('(max-width:950px)')
const rail=ref(!layout.matches)
function changeSize(){rail.value=!layout.matches}
onMounted(()=>layout.addEventListener('change',changeSize))
onUnmounted(()=>layout.removeEventListener('change',changeSize))
const extraOpen=ref(false),moreOpen=ref(false),ribbonRef=ref<HTMLElement|null>(null)
const extraSelection=ref({priority:d.session.priority,question_type:d.session.question_type,range:d.session.range,order:d.session.order})
const bank=computed(()=>d.banks.find(b=>b.id===d.bankId))
const recoverySaved=computed(()=>d.saveState==='已写入恢复日志，等待恢复')
const total=computed(()=>d.session.queue.length)
const answered=computed(()=>d.session.queue.filter(k=>!!d.progress[k]?.last_id&&!d.progress[k]?.editing).length)
const counter=(n:number)=>String(n).padStart(2,'0')
const chapterName=computed(()=>!d.session.chapters.length?'全部章节':d.session.chapters.length===1?d.session.chapters[0]:'已选 '+d.session.chapters.length+' 个章节')
function color(id:string){
  const p=d.progress[id]
  if(!p)return ''
  if(p.last_id&&!p.editing)return 'answered'
  if(p.draft?.text||p.draft?.choices?.length||Object.values(p.draft.parts||{}).some(v=>v.trim()))return 'draft'
  return ''
}
function saveDoubt(evidence=false){
  if(!q.value||!reference.value||d.examMode)return
  const source={kind:'practice',bankId:d.bankId,questionId:q.value.id,title:reference.value.title.slice(0,200),quote:reference.value.title.slice(0,20000)}
  if(evidence)captureInquiry(source,'evidence')
  else markInquiry(source)
}
const showNumberSearch=computed(()=>d.session.queue.length>15||!!search.value)
function keyboard(e:KeyboardEvent){
  if(e.defaultPrevented||e.isComposing||e.keyCode===229||inquiryDialogOpen.value||document.querySelector('[aria-modal="true"]')||props.bankPickerOpen||d.dialog||d.busy||document.querySelector('dialog[open]'))return
  if(e.key==='Escape'){closeMenus();return}
  if(filterOpen.value||extraOpen.value||moreOpen.value)return
  if(e.ctrlKey&&e.key==='Enter'&&q.value&&r.value.editing&&!d.session.completed){
    e.preventDefault();void d.run(()=>d.submit())
  }
  if(e.altKey&&['ArrowLeft','ArrowRight'].includes(e.key)){
    e.preventDefault();void d.run(()=>d.next(e.key==='ArrowLeft'?-1:1))
  }
}
onMounted(()=>window.addEventListener('keydown',keyboard))
onUnmounted(()=>window.removeEventListener('keydown',keyboard))
const extraCount=computed(()=>Number(d.session.priority!=='all')+Number(d.session.question_type!=='all')+Number(d.session.range!=='all')+Number(d.session.order!=='sequential'))
function closeMenus(){filterOpen.value=false;extraOpen.value=false;moreOpen.value=false}
function outside(event:PointerEvent){if(!ribbonRef.value?.contains(event.target as Node))closeMenus()}
function escape(event:KeyboardEvent){if(event.key!=='Escape')return;const active=ribbonRef.value?.querySelector<HTMLButtonElement>('button[aria-expanded="true"]');closeMenus();active?.focus({preventScroll:true})}
onMounted(()=>{document.addEventListener('pointerdown',outside);document.addEventListener('keydown',escape)})
onUnmounted(()=>{document.removeEventListener('pointerdown',outside);document.removeEventListener('keydown',escape)})
function toggleExtra(){const open=!extraOpen.value;closeMenus();extraSelection.value={priority:d.session.priority,question_type:d.session.question_type,range:d.session.range,order:d.session.order};extraOpen.value=open}
async function choose(field:'range'|'order',event:Event){const select=event.target as HTMLSelectElement;await d.run(()=>changeQueue({[field]:select.value}));select.value=d.session[field]}
const referenceExpandButton=ref<HTMLButtonElement|null>(null),referenceCollapseButton=ref<HTMLButtonElement|null>(null)
const q=computed(()=>d.current),r=computed(()=>d.record)
const contentRef=ref<HTMLElement|null>(null),headingRef=ref<HTMLElement|null>(null),directoryRef=ref<HTMLElement|null>(null)
// 展开状态只控制界面，不撤销已看答案记录或改动作答内容。
const shownReference=computed(()=>!referenceCollapsed.value&&(r.value.peeked||!r.value.editing))
const questionMap=computed(()=>new Map(d.questions.map(q=>[q.id,q])))
const directory=computed(()=>d.session.queue.map((id,index)=>({q:questionMap.value.get(id),index})).filter(v=>v.q&&(!search.value||[v.q.title,v.q.number,v.q.chapter].join(' ').includes(search.value))))
const reference=computed(()=>((!r.value.editing&&d.latest)?d.latest.question_snapshot:q.value))
const submittedOptions=computed(()=>{
  const question=reference.value,attempt=d.latest
  if(r.value.editing||!attempt||!question||subjective(question.question_type))return []
  const options=question.question_type==='true_false'?[{id:'true',text:'正确'},{id:'false',text:'错误'}]:question.options
  return options.map(option=>({...option,chosen:attempt.answer.choices.includes(option.id)}))
})
const points=computed(()=>reference.value?.reference.split('\n').map((text,index)=>({text,index})).filter(p=>p.text.trim())||[])
const checkedPoints=computed(()=>d.latest?.missed_points||[])
const choiceResult=computed(()=>submittedOptions.value.length&&d.latest?.evaluation?.kind==='objective'?d.latest.evaluation:null)
const reviewJob=computed(()=>d.jobs.find(j=>j.kind==='evaluation'&&j.data.attempt_id===d.latest?.id))
// 覆盖率支持中文字、英文词与数字（适配多学科），按提交快照计算；不依赖模型，也不写入掌握标记。
const answerMatch=computed(()=>{
  const attempt=d.latest
  if(r.value.editing||attempt?.question_snapshot.question_type!=='short_answer')return null
  const tokens=(text:string)=>new Set((text.replace(/【.*?】/g,'').toLowerCase().match(/[\u4e00-\u9fff]|[a-z0-9]+/g))||[])
  const expected=tokens(attempt.question_snapshot.reference),actual=tokens(attempt.answer.text)
  return expected.size?Math.round([...expected].filter(tok=>actual.has(tok)).length/expected.size*100):null
})
function toggleChapters(){const open=!filterOpen.value;closeMenus();chapterSelection.value=[...d.session.chapters];filterOpen.value=open}
async function applyChapters(){await changeQueue({chapters:[...chapterSelection.value]})}
function select(id:string){const choices=[...r.value.draft.choices];if(q.value?.question_type==='multiple_choice'){const i=choices.indexOf(id);i<0?choices.push(id):choices.splice(i,1);d.edit({text:'',choices})}else d.edit({text:'',choices:[id]})}
const longForm=computed(()=>q.value&&['essay','case_analysis'].includes(q.value.question_type))
const words=computed(()=>r.value.draft.text.length+Object.values(r.value.draft.parts||{}).join('').length)
watch([()=>q.value?.id,()=>r.value.editing,()=>r.value.last_id,()=>d.session.completed],([id,editing,last,completed],[previousId,,previousLast,wasCompleted])=>{
  showPrevious.value=false
  // 切题与返回练习先隐藏；只有当前题新提交成功才自动展开对照。
  if(id!==previousId||editing||completed!==wasCompleted)referenceCollapsed.value=true
  else if(last&&last!==previousLast)referenceCollapsed.value=false
})
async function recordReference(){
  if(!r.value.editing)return
  // 首次查看的写入失败时，peeked 已在本地更新。再次打开前仍需确认草稿已保存。
  if(r.value.peeked)await d.flush()
  else await d.peek()
}
async function togglePrevious(){
  if(showPrevious.value){showPrevious.value=false;return}
  await d.run(async()=>{
    await recordReference()
    showPrevious.value=true
  })
}
async function beforeSource(){
  if(!r.value.editing)return
  const saved=await d.run(async()=>{await recordReference();return true})
  if(!saved)throw new Error('查看记录尚未保存')
}
async function toggleReference(){
  if(d.busy)return
  await d.run(async()=>{
    if(shownReference.value){referenceCollapsed.value=true;return}
    await recordReference()
    referenceCollapsed.value=false
  })
  // 等待操作锁解除及按钮切换后再交接焦点，避免焦点落到隐藏或禁用元素上。
  await nextTick()
  ;(shownReference.value?referenceCollapseButton.value:referenceExpandButton.value)?.focus({preventScroll:true})
}
function speechContext(part_id=''):SpeechContext{return {generation:d.generation,mode:'practice',question_id:q.value?.id||'',part_id,answerLimit:()=>speechAnswerLimit(part_id,r.value.draft.parts)}}
function voiceEdit(value:string,part=''){if(part)d.edit({text:'',choices:[],parts:{...r.value.draft.parts,[part]:value}},r.value.peeked,true);else d.edit({text:value,choices:[]},r.value.peeked,true)}
function editPart(id:string,value:string){d.edit({text:'',choices:[],parts:{...r.value.draft.parts,[id]:value}})}
async function missed(index:number){if(!d.latest)return;let values=[...checkedPoints.value];values=values.includes(index)?values.filter(v=>v!==index):[...values,index];await api('/attempts/'+d.latest.id+'/missed',{generation:d.generation,points:values});await d.refreshProgress()}
async function repeat(){if(q.value&&await d.repeat([q.value.id])){showPrevious.value=false;referenceCollapsed.value=true}}
async function changeQueue(changes:Parameters<Desk['buildQueue']>[0]={}){await d.buildQueue(changes);showPrevious.value=false;referenceCollapsed.value=true;closeMenus()}
async function assess(value:Mastery){
  const moved=await d.run(()=>d.rateAndNext(value))
  if(!moved)return
  await nextTick()
  contentRef.value?.scrollTo({top:0})
  contentRef.value?.querySelectorAll<HTMLElement>('.reading-pane,.writing-pane').forEach(pane=>pane.scrollTo({top:0}))
  headingRef.value?.focus({preventScroll:true})
  directoryRef.value?.querySelector('.current')?.scrollIntoView({block:'nearest'})
}
async function resetFilters(){await changeQueue({chapters:[],priority:'all',range:'all',order:'sequential',question_type:'all'});search.value=''}
watch(()=>d.bankId,()=>{search.value='';closeMenus()})
watch(()=>q.value?.id,()=>{contentRef.value?.scrollTo({top:0})})
async function advance(index:number){await d.jump(index);if(layout.matches)rail.value=false}
watch(()=>[d.session.index,d.session.queue],async()=>{await nextTick();directoryRef.value?.querySelector('.current')?.scrollIntoView({block:'nearest'})},{immediate:true,flush:'post'})
</script>
<template>
  <div class="paper-desk" :class="{folded:!rail}">
    <main class="answer-desk">
      <section v-if="!total" class="ui blank">
        <template v-if="d.questions.some(x=>!x.archived)">
          <Search/><h2>没有符合条件的题目</h2>
          <p>{{bank?.title}} 有 {{d.questions.filter(x=>!x.archived).length}} 道可练题。可以换一个章节，或回到全部题目。</p>
          <button class="primary" @click="d.run(resetFilters)">查看全部题目</button>
        </template>
        <template v-else>
          <BookOpen/><h2>为「{{bank?.title}}」添加第一道题</h2>
          <p>手动录入一道题，或从文件中选择要练习的内容。</p>
          <div class="row"><button class="primary" @click="emit('manage')">添加题目</button><button @click="emit('imports')">从文件导入</button></div>
        </template>
      </section>
      <section class="ui blank" v-else-if="d.session.completed">
        <CheckCheck/><h2 ref="headingRef" tabindex="-1">本轮已到末尾</h2>
        <p>共 {{total}} 题，本轮提交 {{d.session.round_submitted.length}} 题。可以直接从答题卡回看。</p>
        <div class="row wrap"><button class="primary" @click="d.run(()=>d.repeatRound())">重练本轮</button>
          <button @click="d.run(()=>d.weakRound())">盲答待巩固题</button><button @click="d.run(()=>d.jump(0))">回看本轮</button></div>
      </section>
      <template v-else-if="q&&reference">
        <header class="ui row question-bar">
          <strong>第 {{counter(d.session.index+1)}} 题<span> / 共 {{total}} 题</span></strong>
          <span class="kind-mark">{{kinds[q.question_type]}}</span>
          <span class="muted clip grow">{{q.chapter==='未分章'?bank?.title:q.chapter}}</span>
          <template v-if="recoverySaved||d.saveState.includes('保存失败')">
            <small class="persist error-text" role="alert">{{recoverySaved?'未保存，已留本机副本':'保存失败，请勿关闭'}}</small>
            <button class="plain save-again" :disabled="d.busy" @click="d.run(d.flush)">重试保存</button>
          </template>
          <small v-else class="persist">{{d.saveState}}</small>
          <button class="compact" @click="rail=!rail" :aria-label="rail?'收起答题卡':'展开答题卡'" :title="rail?'收起答题卡':'展开答题卡'"><PanelRight/></button>
        </header>
        <section v-if="d.practiceConflict?.id===q.id" class="answer-conflict" role="alert">
          <strong>另一处已更新作答。本页输入仍保留，请核对后选择。</strong>
          <template v-if="d.practiceConflict.saved">
            <p>已存作答{{d.practiceConflict.saved.editing?'（草稿）':'（已提交）'}}{{d.practiceConflict.saved.peeked?' · 看过参考答案':''}}</p>
            <p class="preserve">{{answerText(q,d.practiceConflict.saved.draft)||'（空白）'}}</p>
            <div class="row wrap">
              <button :disabled="d.busy" @click="d.run(()=>d.resolvePracticeConflict(false))">采用已存作答</button>
              <button :disabled="d.busy" @click="d.run(()=>d.resolvePracticeConflict(true))">保存本页作答</button>
            </div>
          </template>
          <button v-else :disabled="d.busy" @click="d.run(()=>d.readPracticeConflict(q!.id))">重新核对作答</button>
        </section>
        <div class="solve" ref="contentRef">
          <div class="prompt-body">
            <h2 class="prompt" ref="headingRef" tabindex="-1">{{reference.title}}</h2>
            <div class="meta" v-if="reference.source||reference.source_label||reference.tags.length">
              <SourcePreview v-if="reference.source" :source="reference.source" :before-open="beforeSource"/>
              <span>{{reference.source_label}}</span>
              <span v-for="t in reference.tags" :key="t">{{t==='must'?'必须背':t==='key'?'重点背':t}}</span>
            </div>
            <div class="ui row wrap inquiry-actions">
              <button class="link" @click="saveDoubt()"><MessageCircleQuestion/>这里没懂</button>
              <button class="link" @click="saveDoubt(true)"><Link2/>用题面补充证据</button>
            </div>
            <p v-if="d.latest&&d.latest.question_snapshot.version!==q.version&&!r.editing" class="meta">题目已更新。此处显示提交时的第 {{d.latest.question_snapshot.version}} 版。</p>
            <p class="source-text" v-if="reference.material">{{reference.material}}</p>
            <div class="images" v-if="reference.attachments.length"><AssetPreview v-for="asset in reference.attachments" :key="asset" :path="asset" thumbnail/></div>
          </div>
          <div class="solutions" :class="{compare:shownReference&&!r.editing&&!submittedOptions.length,'choice-review':submittedOptions.length}">
            <article class="respond">
              <template v-if="r.editing">
                <template v-if="q.question_type==='case_analysis'">
                  <section v-for="(part,j) in q.parts" :key="part.id" class="case">
                    <h3>问题 {{j+1}}　{{part.title}}</h3>
                    <div class="written">
                      <textarea :readonly="d.busy||d.speech.matches(speechContext(part.id))" :aria-label="'问题 '+(j+1)+' 的答案'" :value="r.draft.parts?.[part.id]||''" @input="editPart(part.id,($event.target as HTMLTextAreaElement).value)" placeholder="写下你的分析…"/>
                      <div class="writing-tools">
                        <SpeechInput :d="d" :context="speechContext(part.id)" :value="r.draft.parts?.[part.id]||''" @text="value=>voiceEdit(value,part.id)"/>
                        <span>{{(r.draft.parts?.[part.id]||'').length}} 字</span>
                      </div>
                    </div>
                  </section>
                </template>
                <div v-else-if="subjective(q.question_type)" class="written">
                  <textarea :readonly="d.busy||d.speech.matches(speechContext())" :class="{essay:q.question_type==='essay'}" aria-label="我的答案"
                    :value="r.draft.text" @input="d.edit({text:($event.target as HTMLTextAreaElement).value,choices:[]})" placeholder="写下你的回答…"/>
                  <div class="writing-tools">
                    <SpeechInput :d="d" :context="speechContext()" :value="r.draft.text" @text="voiceEdit"/>
                    <span>{{words}} 字</span>
                  </div>
                </div>
                <div class="choices" v-else>
                  <label v-for="o in q.question_type==='true_false'?[{id:'true',text:'正确'},{id:'false',text:'错误'}]:q.options" :key="o.id"
                    :class="{picked:r.draft.choices.includes(o.id)}">
                    <input :type="q.question_type==='multiple_choice'?'checkbox':'radio'" name="answer-choice" :disabled="d.busy" :checked="r.draft.choices.includes(o.id)" @change="select(o.id)"/>
                    <b v-if="q.question_type!=='true_false'">{{o.id}}.</b><span>{{o.text}}</span>
                  </label>
                </div>
              </template>
              <template v-else-if="submittedOptions.length">
                <div class="choices submitted-options" role="list" aria-label="作答时的选项">
                  <div v-for="option in submittedOptions" :key="option.id" role="listitem" :class="{picked:option.chosen}">
                    <b v-if="reference.question_type!=='true_false'">{{option.id}}</b><span>{{option.text}}</span>
                    <small v-if="option.chosen">已选</small>
                  </div>
                </div>
                <small v-if="r.peeked">作答前查看过参考内容</small>
              </template>
              <template v-else>
                <h3>我的回答</h3>
                <p class="written-result">{{d.latest?answerText(d.latest.question_snapshot,d.latest.answer):answerText(q,r.draft)}}</p>
                <small v-if="r.peeked">作答前查看过参考内容</small>
              </template>
              <div class="ui row wrap reference-links" :class="{correct:choiceResult?.correct,incorrect:choiceResult?.correct===false}">
                <span v-if="choiceResult" class="choice-outcome" role="status">
                  <CircleCheck v-if="choiceResult.correct"/><AlertCircle v-else/>
                  {{choiceResult.summary}}<span v-if="choiceResult.mastery">· 建议标记为「{{ratings[choiceResult.mastery as Mastery]}}」</span>
                </span>
                <button v-if="!shownReference" ref="referenceExpandButton" class="plain" :disabled="d.busy" @click="toggleReference"><Eye/>查看参考{{q.question_type==='essay'?'范文':'答案'}}</button>
                <button v-else ref="referenceCollapseButton" class="plain" @click="toggleReference"><EyeOff/>收起参考</button>
                <button v-if="r.editing&&d.latest" class="plain" :disabled="d.busy" @click="togglePrevious">{{showPrevious?'隐藏':'查看'}}上次作答</button>
                <button v-if="!r.editing" class="plain" @click="d.run(repeat)"><RotateCcw/>再答一次</button>
              </div>
              <p v-if="r.editing&&d.latest&&showPrevious" class="written-result">{{answerText(d.latest.question_snapshot,d.latest.answer)}}</p>
            </article>
            <article class="key" v-if="shownReference">
              <h3>参考{{q.question_type==='essay'?'范文':'答案'}}</h3>
              <template v-if="reference.question_type==='short_answer'">
                <small v-if="d.latest&&!r.editing">可勾选本次遗漏的要点</small>
                <label class="point" v-for="p in points" :key="p.index">
                  <input type="checkbox" v-if="d.latest&&!r.editing&&!p.text.trim().startsWith('【')" :checked="checkedPoints.includes(p.index)" @change="d.run(()=>missed(p.index))"/>
                  <span>{{p.text}}</span>
                </label>
              </template>
              <template v-else-if="reference.question_type==='case_analysis'">
                <section v-for="(p,j) in reference.parts" :key="p.id">
                  <h4>问题 {{j+1}}　{{p.title}}</h4>
                  <p class="written-result">{{p.reference}}</p><small>{{p.explanation}}</small>
                </section>
              </template>
              <p class="written-result" v-else>{{subjective(reference.question_type)?reference.reference:answerText(reference,{text:'',choices:reference.correct})}}</p>
              <div v-if="reference.explanation" class="analysis"><h3>解析</h3><p class="written-result">{{reference.explanation}}</p></div>
            </article>
          </div>
          <template v-if="!r.editing&&d.latest">
            <div class="ui feedback-lead" v-if="answerMatch!==null"><small>文字重合度 {{answerMatch}}%，只用于辅助对照。</small></div>
            <article v-if="!choiceResult||choiceResult.points?.length||choiceResult.score!=null||reviewJob" class="evaluation-card compact-feedback">
                <div class="feedback-line"><strong>{{longForm?'本地写作反馈':subjective(q.question_type)?'本地要点评阅':'客观题判定'}}</strong><span class="feedback-status" :class="{'save-error':reviewJob?.status==='failed'}">{{['queued','running'].includes(reviewJob?.status||'')?'正在评阅，可继续下一题':reviewJob?.status==='failed'?'评阅失败：'+reviewJob.data.message:reviewJob?.status==='paused'?'评阅已暂停，答案已保存':d.latest.evaluation?d.latest.evaluation.summary:'暂未评阅，可对照答案自评'}}</span><button v-if="subjective(q.question_type)" :disabled="d.busy||!d.aiStatus.enabled||!d.aiStatus.ready||['queued','running'].includes(reviewJob?.status||'')" :data-tooltip="!d.aiStatus.enabled?'请先在「设置 → 评阅与语音」中启用 AI 评阅':''" @click="d.run(async()=>{await api('/attempts/'+d.latest!.id+'/evaluate',{});await d.poll()})">{{['queued','running'].includes(reviewJob?.status||'')?'评阅中…':reviewJob?.status==='failed'?'重试评阅':d.latest.evaluation?'重新评阅':'开始评阅'}}</button></div>
                <div v-if="d.latest.evaluation" class="feedback-conclusion"><span v-if="d.latest.evaluation.mastery" class="mastery-badge" :data-mastery="d.latest.evaluation.mastery">建议：{{ratings[d.latest.evaluation.mastery as Mastery]}}</span><p class="muted small">{{longForm?'提供思路和表达反馈，由你对照原文自评；案例中的选择、判断和计算不由模型判分。':'评阅仅供参考，由你确认本次掌握程度。'}}</p></div>
                <details v-if="d.latest.evaluation&&(d.latest.evaluation.points?.length||d.latest.evaluation.score!=null)" :key="d.latest.id" class="feedback-details"><summary>查看评阅详情<span v-if="d.latest.evaluation.score!=null"> · 要点覆盖参考 {{d.latest.evaluation.score}}%</span></summary><p v-if="['failed','paused','queued','running'].includes(reviewJob?.status||'')">上次结果：{{d.latest.evaluation.summary}}</p><div v-for="point in d.latest.evaluation.points" :key="point.index" class="evaluation-point"><b>{{point.criterion||(point.index+1)+'. '+({covered:'已覆盖',partial:'部分覆盖',missing:'遗漏',incorrect:'有误',uncertain:'待核对'} as Record<string,string>)[point.status]}}</b><span>{{point.reason||point.comment}}</span><q v-if="point.evidence">{{point.evidence}}</q></div></details>
              </article>
          </template>
        </div>
        <footer class="ui row wrap bottom-nav">
          <button :disabled="d.busy||!d.session.index" @click="d.run(()=>d.next(-1))"><ChevronLeft/>上一题</button>
          <button class="plain" v-if="!r.editing||d.session.index+1<total" :disabled="d.busy" @click="d.run(()=>d.next())">{{d.session.index+1===total?'本轮结果':'下一题'}}<ChevronRight/></button>
          <div class="grow"/>
          <template v-if="r.editing">
            <small>Ctrl + Enter</small>
            <button class="primary" :disabled="d.busy" @click="d.run(()=>d.submit())">提交答案</button>
          </template>
          <MasteryPicker v-else :value="r.mastery" :disabled="d.busy||!d.latest" hint="自评后继续" @choose="assess"/>
        </footer>
      </template>
      <button v-if="!rail&&(!total||d.session.completed)" class="ui reveal-side" @click="rail=true"><PanelRight/>答题卡</button>
    </main>
    <aside v-if="rail" class="ui rail" ref="ribbonRef">
      <header class="row between">
        <b>练习范围</b>
        <button class="link" aria-label="筛选与顺序" :class="{active:extraCount}" @click="toggleExtra"><SlidersHorizontal/>筛选{{extraCount?' · '+extraCount:''}}</button>
        <button class="compact rail-close" aria-label="关闭答题卡" @click="rail=false"><X/></button>
      </header>
      <label class="bank">
        <BookOpen/><select :value="d.bankId" aria-label="当前练习题库" @change="d.run(()=>d.switchBank(($event.target as HTMLSelectElement).value))">
          <option v-for="row in d.banks" :key="row.id" :value="row.id">{{row.title}}</option>
        </select><ChevronDown/>
      </label>
      <button class="chapter" :aria-expanded="filterOpen" @click="toggleChapters"><span class="grow clip">{{chapterName}}</span><ChevronDown/></button>
      <section v-if="filterOpen" class="filter-panel stack" role="dialog" aria-label="选择章节">
        <div class="row between"><b>按章节练习</b><button class="compact" aria-label="关闭章节" @click="closeMenus"><X/></button></div>
        <div class="stack selection">
          <label class="row"><input type="checkbox" :checked="!chapterSelection.length" @change="chapterSelection=[]"/>全部章节</label>
          <label v-for="v in d.chapters" :key="v" class="row"><input type="checkbox" v-model="chapterSelection" :value="v"/>{{v}}</label>
        </div>
        <div class="row"><button @click="closeMenus">取消</button><button class="primary grow" @click="d.run(applyChapters)">按所选章节练习</button></div>
      </section>
      <section class="filter-panel stack" role="dialog" aria-label="筛选条件" v-else-if="extraOpen">
        <div class="row between"><b>筛选与顺序</b><button class="compact" aria-label="关闭筛选" @click="closeMenus"><X/></button></div>
        <label>作答状态<select v-model="extraSelection.range"><option v-for="(v,k) in {all:'全部题目',unanswered:'未作答',answered:'已作答',pending:'待自评',weak:'待巩固',mastered:'已掌握'}" :value="k" :key="k">{{v}}</option></select></label>
        <label>出题顺序<select v-model="extraSelection.order"><option value="sequential">顺序练习</option><option value="random">随机练习</option></select></label>
        <label>题型<select v-model="extraSelection.question_type"><option value="all">全部题型</option><option v-for="(v,k) in d.availableKinds" :value="k" :key="k">{{v}}</option></select></label>
        <label>背诵重点<select v-model="extraSelection.priority"><option value="all">全部知识点</option><option value="must">必须背</option><option value="key">重点背</option></select></label>
        <div class="row"><button @click="d.run(resetFilters)">重置</button><button class="primary grow" @click="d.run(()=>changeQueue({...extraSelection}))">应用筛选</button></div>
      </section>
      <div class="row board-heading">
        <b class="grow">答题卡</b><small>已答 {{answered}} / {{total}}</small>
        <button class="compact" aria-label="更多练习操作" :aria-expanded="moreOpen" @click="()=>{const open=!moreOpen;closeMenus();moreOpen=open}"><MoreHorizontal/></button>
        <div v-if="moreOpen" class="more stack">
          <button v-if="d.session.order==='random'" class="plain" :disabled="total<2" @click="d.run(async()=>{await d.reshuffle();search='';closeMenus()})"><Shuffle/>重新打乱</button>
          <button v-if="d.session.chapters.length===1" class="plain" @click="d.run(async()=>{await d.repeatChapter(d.session.chapters[0]);closeMenus()})"><RotateCcw/>重练本章</button>
          <button class="plain" :disabled="!total" @click="d.run(async()=>{await d.repeatRound();closeMenus()})"><RotateCcw/>重练本轮</button>
          <button class="plain" @click="d.run(resetFilters)">清除筛选</button>
        </div>
      </div>
      <input v-if="showNumberSearch" class="find" aria-label="搜索本轮题目" v-model="search" placeholder="题号或关键词"/>
      <div ref="directoryRef" class="grid" v-if="directory.length">
        <button v-for="item in directory" :key="item.q!.id" :aria-label="'第 '+(item.index+1)+' 题'"
          :title="item.q!.title" :class="[color(item.q!.id),{current:item.index===d.session.index&&!d.session.completed}]"
          @click="d.run(()=>advance(item.index))">{{counter(item.index+1)}}</button>
      </div>
      <small v-else>{{search?'没有匹配的题目':'当前范围暂无题目'}}</small>
      <div v-if="total" class="row wrap legend"><span>已答</span><span>当前</span><span>未答</span></div>
      <button v-if="extraCount||d.session.chapters.length" class="link" @click="d.run(resetFilters)">恢复全部题目</button>
    </aside>
  </div>
</template>
<style scoped>
.paper-desk{min-width:0;min-height:0;flex:1;display:flex;position:relative;--gutter:clamp(24px,2.55vw,46px);color:var(--ui-ink);background:var(--ui-page)}
.answer-desk{padding-inline:var(--gutter);position:relative;flex:1;display:flex;flex-direction:column;min-width:0;overflow:hidden}
.answer-conflict{flex:none;max-height:32%;overflow:auto;padding:12px 16px;background:var(--ui-surface);border-inline-start:3px solid var(--ui-accent);font-size:14px;line-height:1.6;overflow-wrap:anywhere}
.answer-conflict p{margin:4px 0}
.question-bar{padding:19px 0;min-height:66px;gap:14px;flex:none;border-bottom:1px solid var(--ui-line)}
.question-bar .save-again{flex:none;white-space:nowrap;color:var(--ui-accent);padding-inline:9px}
.question-bar strong{font-weight:600;font-size:15px;white-space:nowrap;font-variant-numeric:tabular-nums}
.question-bar strong span{font-weight:400;color:var(--ui-muted)}
.kind-mark{background:var(--ui-surface);padding:3px 7px;color:var(--ui-muted);font-size:12px;white-space:nowrap;border-radius:5px}
.solve{overflow:auto;min-height:0;flex:1;padding:clamp(21px,3.8vh,42px) var(--gutter) 42px;margin:0 calc(-1 * var(--gutter))}
.ui .inquiry-actions{gap:15px;margin-top:9px}
.ui .inquiry-actions button{font-size:13px;padding:3px 0;color:var(--ui-muted)}
.ui .inquiry-actions button:hover{color:var(--ui-accent)}
.prompt-body{margin-bottom:clamp(21px,3.55vh,34px)}
.prompt{margin:0;font-size:clamp(18px,1.36vw,22px);line-height:1.85;letter-spacing:.005em;font-weight:600;color:var(--ui-ink);white-space:pre-wrap;overflow-wrap:anywhere;user-select:text}
.meta{display:flex;gap:9px;align-items:center;margin-top:10px;color:var(--ui-muted);font-size:13px}
.source-text{padding:16px 19px;margin-top:16px;background:var(--ui-surface);white-space:pre-wrap;line-height:1.9;font-size:15px;user-select:text}
.choices{display:flex;flex-direction:column;gap:13px}
.choices label{cursor:pointer;display:flex;flex-direction:row;align-items:baseline;gap:12px;min-height:59px;padding:15px 18px;border:1px solid var(--ui-line);color:var(--ui-ink);line-height:1.82;border-radius:7px;font-size:16px;font-weight:400;transition:border-color .12s,background .12s}
.choices label input{margin:0 1px 0 0;width:17px;height:17px;position:relative;top:3px;accent-color:var(--ui-accent);flex:none}
.choices label b{font-weight:500;min-width:17px;font-size:15px;font-family:var(--font-ui)}
.choices label:hover{background:var(--ui-surface);border-color:color-mix(in srgb,var(--ui-accent) 34%,var(--ui-line))}
.choices label.picked{border-color:var(--ui-accent);background:color-mix(in srgb,var(--chosen) 75%,var(--ui-page))}
.choices label.picked b{color:var(--ui-accent);font-weight:650}
.choices label:has(input:focus-visible){outline:2px solid color-mix(in srgb,var(--ui-accent) 20%,transparent);outline-offset:2px}
.choices label span,.written-result,.point span{white-space:pre-wrap;overflow-wrap:anywhere;user-select:text}
.submitted-options>div{display:flex;gap:13px;align-items:flex-start;background:var(--paper);border:1px solid var(--ui-line);padding:14px 17px;min-height:58px;border-radius:7px;font-size:16px;line-height:1.8}
.submitted-options b{flex:none;min-width:24px;text-align:center;line-height:22px;margin-top:2px;border:1px solid var(--ui-line);border-radius:50%;font-size:14px}
.submitted-options span{white-space:pre-wrap;min-width:0;overflow-wrap:anywhere}
.submitted-options .picked{border-color:var(--brand-ink);box-shadow:inset 0 0 0 1px var(--brand-ink)}
.submitted-options .picked b{color:var(--ui-on-accent);background:var(--brand-ink);border-color:transparent}
.submitted-options .picked small{margin-left:auto;white-space:nowrap;border-radius:4px;padding:2px 8px;color:var(--ui-accent);background:var(--chosen);font-size:13px}
.choice-review .reference-links{margin:20px 0;background:var(--ui-surface);border-radius:7px;padding:9px 14px}
.choice-review .reference-links.correct{--result:var(--pine);background:color-mix(in srgb,var(--pine) 9%,var(--paper))}
.choice-review .reference-links.incorrect{--result:var(--copper);background:color-mix(in srgb,var(--copper) 8%,var(--paper))}
.choice-outcome{display:inline-flex;align-items:center;flex-wrap:wrap;gap:6px;margin-right:auto;color:var(--result);font-weight:600;font-size:14px}
.choice-outcome span{font-weight:400}
.inquiry-actions{margin-top:6px;gap:12px}
.inquiry-actions .link{padding-inline:0;color:var(--ui-muted);font-size:13px}
.inquiry-actions .link:hover{color:var(--ui-accent)}
.inquiry-actions svg{width:15px;height:15px}
.choice-review .key{padding:20px 24px;border:1px solid var(--ui-line);border-radius:7px;background:var(--paper)}
.choice-review .key .analysis{padding-top:14px}
.solutions.compare{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:26px}
.key{padding-top:20px;border-top:1px solid var(--ui-line)}
.compare .key{padding:0 0 0 26px;border:0;border-left:1px solid var(--ui-line)}
.solutions h3{font-size:15px;font-weight:600;line-height:1.8;margin:0 0 13px}
.point{display:flex;flex-direction:row;align-items:baseline;gap:8px;font-size:15px;line-height:2}
.point input{accent-color:var(--ui-accent)}
.written{background:var(--ui-page);border:1px solid var(--ui-line);border-radius:7px;overflow:hidden}
.written:focus-within{border-color:var(--ui-accent)}
.written textarea{display:block;resize:vertical;border:0;outline:0;box-shadow:none;background:none;font:16px/1.9 var(--font-ui);width:100%;min-height:160px;height:clamp(160px,31vh,355px);padding:15px 19px;color:var(--ui-ink)}
.written .essay{height:40vh}
.writing-tools{display:flex;align-items:center;gap:16px;justify-content:space-between;border-top:1px solid var(--ui-line);padding:6px 14px;min-height:46px;color:var(--ui-muted);font-size:13px}
.case{margin-bottom:22px}.case textarea{height:165px}
.written-result{margin:0 0 18px;font-size:16px;line-height:1.95}
.solutions small{color:var(--ui-muted)}
.analysis{margin-top:24px}
.reference-links{margin:17px 0 14px -7px}
.reference-links button.plain{font-size:13px;color:var(--ui-muted)}
.feedback-lead{margin-top:20px}
.bottom-nav{border-top:1px solid var(--ui-line);padding:17px 0 19px;min-height:74px;flex:none}
.bottom-nav .primary{padding-inline:22px}.bottom-nav small{font-size:12px}
.bottom-nav :deep(.mastery-picker){min-width:0;display:flex;align-items:center;width:auto;flex:0 1 auto}
.bottom-nav :deep(.mastery-caption),.bottom-nav :deep(.mastery-option small){display:none}
.bottom-nav :deep(.mastery-options){display:flex;gap:6px;flex:1}
.bottom-nav :deep(.mastery-option){min-width:0;padding:7px 13px;height:auto;min-height:34px;color:var(--ui-ink);background:var(--ui-page);border-color:var(--ui-line)}
.bottom-nav :deep(.mastery-option[aria-pressed=true]){background:var(--chosen);color:var(--ui-accent);border-color:var(--ui-accent)}
.reveal-side{position:absolute;right:20px;top:20px}
.rail{width:clamp(275px,24.8vw,368px);flex:none;border-left:1px solid var(--ui-line);padding:20px clamp(19px,1.8vw,31px);display:flex;flex-direction:column;gap:12px;overflow:auto;position:relative}
.rail>*{flex-shrink:0}
.rail header{min-height:30px}
.rail b{font-weight:600;font-size:15px}
.rail .link{font-size:13px}
.rail .rail-close{display:none}
.rail .bank{display:flex;flex-direction:row;position:relative;color:var(--ui-ink);gap:10px;min-width:0}
.rail .bank svg{position:absolute;top:50%;transform:translateY(-50%);pointer-events:none;color:var(--ui-muted);width:16px}
.rail .bank svg:first-child{left:12px}
.rail .bank svg:last-child{right:13px}
.rail .bank select{min-width:0;padding:9px 37px 9px 38px;appearance:none;cursor:pointer;background:var(--ui-surface);text-overflow:ellipsis;border:1px solid transparent;font-size:14px}
.rail .chapter{justify-content:space-between;text-align:left;padding:9px 12px;gap:8px}
.rail .chapter svg{color:var(--ui-muted)}
.rail .board-heading{position:relative;border-top:1px solid var(--ui-line);margin-top:12px;padding-top:18px}
.rail .board-heading small{font-size:13px;font-variant-numeric:tabular-nums}
.rail .filter-panel,.rail .more{position:absolute;z-index:10;background:var(--ui-page);border:1px solid var(--ui-line);box-shadow:0 8px 24px #0e1d3d16;border-radius:9px;padding:15px;overflow:auto}
.rail .filter-panel{top:16px;left:12px;right:12px;max-height:calc(100% - 30px)}
.rail .selection label{flex-direction:row}
.rail .selection{min-height:60px;padding:5px 0;overflow:auto}
.rail .more{top:48px;right:0;gap:4px;padding:6px;min-width:150px}
.rail .more button{justify-content:flex-start}
.rail .grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:9px;flex:0 1 auto;min-height:40px;overflow:auto;align-content:start}
.rail .grid button{padding:8px 3px;min-height:38px;text-align:center;background:var(--ui-page);border:1px solid var(--ui-line);border-radius:5px;font-size:14px;font-variant-numeric:tabular-nums;font-weight:400}
.rail .grid button.answered{background:var(--nav-bg)}
.rail .grid button.draft{text-decoration:underline;text-underline-offset:4px}
.rail .grid button:hover{border-color:var(--ui-accent);background:var(--chosen);color:var(--ui-accent)}
.rail .grid button.current{border-color:var(--brand-ink);background:var(--brand-ink);color:var(--ui-on-accent);font-weight:600}
.rail .legend{border-top:1px solid var(--ui-line);padding-top:17px;margin-top:6px;gap:17px}
.rail .legend span{display:flex;align-items:center;gap:7px;font-size:12px;color:var(--ui-muted)}
.rail .legend span:before{content:"";width:12px;height:12px;border:1px solid var(--ui-line);border-radius:3px;background:var(--ui-page)}
.rail .legend span:first-child:before{background:var(--nav-bg)}
.rail .legend span:nth-child(2):before{background:var(--brand-ink);border-color:var(--brand-ink)}
@media(max-width:1120px){.paper-desk{--gutter:22px}.question-bar{padding-block:13px;gap:8px}.persist:not(.error-text){display:none}.question-bar:has(.error-text){flex-wrap:wrap}.question-bar .error-text{font-size:13px;white-space:nowrap}.choices label{padding:13px 14px;min-height:52px}.solutions.compare{display:block}.compare .key{padding:15px 0;border:0}}
@media(max-width:950px){.rail{position:absolute;inset:0 0 0 auto;z-index:5;width:min(355px,100%);background:var(--ui-page);box-shadow:-5px 0 22px #14203d12}.rail .rail-close{display:flex}.rail .link{margin-left:auto}}
@media(max-height:740px){.question-bar{padding-block:9px;min-height:51px}.bottom-nav{min-height:54px;padding-block:10px}.solve{padding-top:17px}.choices{gap:10px}.choices label{padding:11px 16px;min-height:50px}.prompt-body{margin-bottom:17px}.rail{padding-block:11px}.rail .board-heading{padding-top:10px}}
</style>
