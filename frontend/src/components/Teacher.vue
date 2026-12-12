<script setup lang="ts">
import AppSelect from './AppSelect.vue'
import {computed,nextTick,onMounted,onUnmounted,ref,watch,type UnwrapNestedRefs} from 'vue'
import {BookOpen,Check,CheckCircle2,ChevronRight,Eye,History,Mic,Pause,Play,Plus,RotateCcw,Search,Send,SkipForward,Square,Volume2,X} from 'lucide-vue-next'
import type {Desk} from '../desk'
import type {TeacherConfig,TeacherPreview,TeacherAttempt} from '../teacher-types'
import {date,kinds} from '../types'

const props=defineProps<{d:UnwrapNestedRefs<Desk>;bankPickerOpen:boolean}>(),{d}=props,t=d.teacher
const emit=defineEmits<{bankTarget:[target:HTMLElement|null]}>()
const bankPickerHost=ref<HTMLElement|null>(null)
watch(bankPickerHost,target=>emit('bankTarget',target),{flush:'post'})
onUnmounted(()=>emit('bankTarget',null))
const setup=ref(true),settingsTab=ref<'new'|'history'>('new'),preview=ref<TeacherPreview|null>(null),previewBusy=ref(false),previewError=ref(''),query=ref(''),selectedId=ref(''),referenceOpen=ref(false),correction=ref<{attemptId:string;itemId:string;roundId:string;answerEpoch:number;text:string}|null>(null),creating=ref(false)
const chapters=ref<string[]>([]),kind=ref<TeacherConfig['question_type']>('all'),order=ref<TeacherConfig['order']>('sequential'),voice=ref<TeacherConfig['voice']>('zf_001'),speed=ref(1),confirmed=ref<string[]>([])
const correctionPanel=ref<HTMLElement|null>(null)
let mounted=true,previewToken=0,interval:ReturnType<typeof setInterval>|undefined,previewTimer:ReturnType<typeof setTimeout>|undefined,correctionReturn:HTMLElement|null=null
const config=computed<TeacherConfig>(()=>({generation:d.generation,bank_id:d.bankId,chapters:chapters.value,question_type:kind.value,order:order.value,voice:voice.value,speed:speed.value,confirmed_parts:confirmed.value.map(key=>{const [question_id,part_id]=JSON.parse(key) as [string,string];return {question_id,part_id}})}))
const shown=computed(()=>t.detail?.items.find(item=>item.id===selectedId.value)||t.current)
const isCurrent=computed(()=>!!shown.value&&shown.value.id===t.current?.id)
const canEdit=computed(()=>isCurrent.value&&t.round?.status==='paused'&&!t.finished&&!t.working&&!t.pausing&&!t.preparing)
const phaseLabels:Record<string,string>={paused:'已暂停',speaking:'教师正在读题',listening:'现在请回答',evaluating:'正在核对要点',feedback:'教师正在反馈',completed:'本轮已结束'}
const phase=computed(()=>t.preparing?'正在准备模型':phaseLabels[t.round?.phase||'paused']||'已暂停')
const itemLabels:Record<string,string>={pending:'待回答',passed:'已通过',skipped:'已跳过',uncertain:'待核对'}
const pointLabels:Record<string,string>={covered:'已覆盖',partial:'部分覆盖',missing:'遗漏',incorrect:'有误',uncertain:'待核对'}
const directory=computed(()=>(t.detail?.items||[]).filter(item=>!query.value||(item.prompt+' '+item.question_snapshot.title).includes(query.value)))
const latest=computed(()=>[...(shown.value?.attempts||[])].reverse().find(attempt=>attempt.answer_epoch===shown.value?.answer_epoch&&!attempt.replaced_by))
const summary=computed(()=>t.detail?.summary)
const stageHint=computed(()=>t.round?.phase==='listening'?'说“回答完毕”后自动评判；思考停顿不会提交。':['speaking','feedback'].includes(t.round?.phase||'')?'朗读时麦克风关闭，播放结束后自动收音。':t.round?.phase==='evaluating'?'依据本轮固定核对清单逐项检查，同义表达同样认可。':'点击继续后才会朗读或收音。可以先修改识别错字。')
function partKey(question:string,part:string){return JSON.stringify([question,part])}
async function refreshPreview(){
  const token=++previewToken;previewBusy.value=true;previewError.value=''
  try{const value=await t.preview(config.value);if(token===previewToken)preview.value=value}
  catch(error){if(token===previewToken){preview.value=null;previewError.value=error instanceof Error?error.message:String(error)}}
  finally{if(token===previewToken)previewBusy.value=false}
}
watch([chapters,kind,order,voice,speed,confirmed],()=>{previewToken++;clearTimeout(previewTimer);previewTimer=setTimeout(()=>void refreshPreview(),150)},{deep:true})
watch(()=>d.bankId,()=>{chapters.value=[];confirmed.value=[];preview.value=null;setup.value=true;selectedId.value='';void d.safe(async()=>{await t.load();await refreshPreview()})})
watch(()=>t.current?.id,()=>{selectedId.value='';referenceOpen.value=false;correction.value=null})
watch(correction,async value=>{if(value){correctionReturn=document.activeElement as HTMLElement;await nextTick();correctionPanel.value?.querySelector<HTMLTextAreaElement>('textarea')?.focus()}else{await nextTick();if(correctionReturn?.isConnected)correctionReturn.focus()}})
function correctionKeys(event:KeyboardEvent){
  if(!correction.value)return
  if(event.key==='Escape'){event.preventDefault();event.stopImmediatePropagation();if(!t.working)correction.value=null;return}
  if(event.key!=='Tab')return
  const controls=correctionPanel.value?.querySelectorAll<HTMLElement>('button:not(:disabled),textarea:not(:disabled)')
  if(!controls?.length)return
  const first=controls[0],last=controls[controls.length-1]
  if(!correctionPanel.value?.contains(document.activeElement)){event.preventDefault();(event.shiftKey?last:first).focus()}
  else if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus()}
  else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus()}
}
async function openSettings(tab:'new'|'history'){
  await t.pauseAndFlush();settingsTab.value=tab;setup.value=true;await t.load();if(tab==='new')await refreshPreview()
}
async function openRound(id:string){if(await t.open(id)!==id)return;setup.value=false;selectedId.value='';referenceOpen.value=false;correction.value=null}
async function create(){
  if(!preview.value?.eligible_units||creating.value)return
  creating.value=true;const bank=d.bankId,generation=d.generation
  try{const id=await t.create(config.value);if(!id||t.round?.id!==id||!mounted||!d.teacherMode||d.page!=='practice'||bank!==d.bankId||generation!==d.generation)return;setup.value=false;selectedId.value='';await t.start()}finally{creating.value=false}
}
async function pause(){await t.pauseAndFlush()}
async function submit(){await t.submit()}
async function restart(){if(await d.ask('重新回答当前问题','本题之前的回答和评判会保留在历史中。本次重新回答将从空白答案开始。','重新回答')){await t.action('restart');correction.value=null}}
async function finish(){if(await d.ask('结束本轮背诵','未通过的题目会保留为待回答或待核对，跳过不会计为通过。已启用的模型继续保留。','结束本轮'))await t.action('finish')}
async function correct(attempt:TeacherAttempt){
  await t.pauseAndFlush()
  if(!t.current||!t.round||attempt.answer_epoch!==t.current.answer_epoch)return
  selectedId.value='';correction.value={attemptId:attempt.id,itemId:t.current.id,roundId:t.round.id,answerEpoch:t.current.answer_epoch,text:attempt.text}
}
async function saveCorrection(){
  const edit=correction.value
  if(!edit||!edit.text.trim())return
  if(edit.roundId!==t.round?.id||edit.itemId!==t.current?.id||edit.answerEpoch!==t.current?.answer_epoch)throw new Error('当前问题已变化，请重新打开对应回答进行修订。')
  await t.submit(edit.attemptId,edit.text);correction.value=null
}
async function showItem(id:string){if(id===t.current?.id){selectedId.value='';return}await t.pauseAndFlush();selectedId.value=id;referenceOpen.value=false;correction.value=null}
onMounted(()=>{window.addEventListener('keydown',correctionKeys,true);void d.safe(async()=>{await t.load();if(t.round)setup.value=false;await refreshPreview()});interval=setInterval(()=>{if(!setup.value&&t.round)void t.poll()},500)})
onUnmounted(()=>{mounted=false;previewToken++;clearInterval(interval);clearTimeout(previewTimer);t.cancelPreparation();window.removeEventListener('keydown',correctionKeys,true)})
</script>

<template>

<section class="teacher-page session-page" :class="{'teacher-setup':setup}">
  <template v-if="setup">
    <header class="plan-head">
      <h1>{{settingsTab==='new'?'新建背诵':'背诵记录'}}</h1>
      <button v-if="t.round" @click="setup=false"><ChevronRight/>返回本轮</button>
      <button v-if="settingsTab==='new'" @click="settingsTab='history';d.safe(t.load)"><History/>轮次记录 <small>{{t.rounds.length}}</small></button>
      <button v-else @click="settingsTab='new'"><Plus/>新建轮次</button>
    </header>
    <div v-if="settingsTab==='new'" class="plan-body">
      <section class="plan-range">
        <div class="range-label"><h2>选题预览</h2><span>{{previewBusy?'正在更新…':(preview?.eligible_units||0)+' 个可考问题'}}</span></div>
        <details class="teacher-chapters"><summary><BookOpen/>{{chapters.length?'已选 '+chapters.length+' 个章节':'全部章节'}}<span>选择范围</span></summary><div><label class="inline"><input type="checkbox" :checked="!chapters.length" @change="chapters=[]"/>全部章节</label><label v-for="chapter in d.chapters" :key="chapter" class="inline"><input type="checkbox" v-model="chapters" :value="chapter"/>{{chapter}}</label></div></details>
      <p v-if="previewError" class="teacher-error" role="alert">{{previewError}}</p>
      <div class="teacher-preview-list">
        <article v-for="question in preview?.questions" :key="question.question_id" class="teacher-preview-question" :class="{excluded:!question.eligible&&!question.parts.length}">
          <div><span class="teacher-status" :class="{passed:question.eligible}">{{question.eligible?'可考核':question.parts.length?'确认小问':'不纳入'}}</span><span class="muted">{{question.chapter}} · {{kinds[question.question_type as keyof typeof kinds]||question.question_type}}</span></div><h3>{{question.title}}</h3><p v-if="question.reason" class="muted">{{question.reason}}</p>
          <label v-for="part in question.parts" :key="part.part_id" class="teacher-preview-part"><input type="checkbox" v-model="confirmed" :value="partKey(question.question_id,part.part_id)" :disabled="!part.eligible&&!part.requires_confirmation"/><span><b>{{part.title}}</b><small>{{part.reason||'确认该小问属于文字分析，可依据参考答案逐项核对。'}}</small></span></label>
        </article>
        <p v-if="preview&&!preview.questions.length" class="empty-small">当前范围没有题目，请调整章节或题型。</p>
      </div>

      </section>
      <section class="plan-side">
        <h2>听题与作答</h2>
        <div class="voice-settings"><label>题型<AppSelect v-model="kind" label="教师题型" :options="[{'value':'all','label':'简答与文字案例'},{'value':'short_answer','label':'简答题'},{'value':'case_analysis','label':'文字分析类案例'}] as const" /></label><label>出题顺序<AppSelect v-model="order" label="教师出题顺序" :options="[{'value':'sequential','label':'按顺序'},{'value':'random','label':'随机打乱'}] as const" /></label><label>教师声音<AppSelect v-model="voice" label="教师声音" :options="[{'value':'zf_001','label':'中文女声'},{'value':'zm_009','label':'中文男声'}] as const" /></label><label>语速<AppSelect v-model="speed" label="教师语速" :options="[{'value':0.85,'label':'慢速'},{'value':1,'label':'正常'},{'value':1.15,'label':'快速'}] as const" /></label></div>

        <p class="plan-note">听完问题后回答，再根据反馈补充遗漏的要点。遇到案例题时，只勾选适合口头回答的文字分析小问。</p>
        <footer class="plan-start"><span>背诵记录独立保存</span>
          <button class="primary" :disabled="!preview?.eligible_units||previewBusy||t.preparing||t.working||creating" @click="d.safe(create)"><Play/>开始本轮</button>
        </footer>
      </section>
    </div>
    <div v-else class="teacher-round-list"><button v-for="r in t.rounds" :key="r.id" @click="d.safe(()=>openRound(r.id))"><span class="teacher-round-icon"><History/></span><span><b>{{date(r.created_at)}}</b><small>{{r.config.order==='random'?'随机':'顺序'}} · {{r.queue.length}} 个问题 · {{r.config.voice==='zm_009'?'中文男声':'中文女声'}}</small></span><span class="teacher-status">{{{paused:'已暂停',active:'进行中',completed:'已完成',finished:'已结束'}[r.status]}}</span><ChevronRight/></button><div v-if="!t.rounds.length" class="empty-state"><History :size="36"/><h2>还没有教师轮次</h2><p>新建一轮开始背诵，记录会独立保存。</p></div></div>
  </template>
  <template v-else-if="t.detail&&t.round">
    <div class="teacher-toolbar"><button @click="d.safe(()=>openSettings('history'))"><History/>轮次记录</button><button @click="d.safe(()=>openSettings('new'))"><Plus/>新建轮次</button><span>{{t.round.config.order==='random'?'随机出题':'顺序出题'}} · {{t.round.voice==='zm_009'?'中文男声':'中文女声'}}</span><button v-if="!t.finished" class="teacher-finish" @click="d.safe(finish)"><Square/>结束本轮</button></div>
    <div class="teacher-workspace">
      <aside class="teacher-directory directory-switcher" :class="{'bank-picker-open':props.bankPickerOpen}">
        <div class="directory-original" :inert="props.bankPickerOpen?true:undefined" :aria-hidden="props.bankPickerOpen||undefined">
          <div class="teacher-directory-heading"><b>本轮问题</b><span>{{t.detail.items.length}} 问</span></div><p>{{summary?.passed_questions}} / {{summary?.total_questions}} 题已通过</p><label class="teacher-search"><Search/><input v-model="query" placeholder="搜索当前轮次" aria-label="搜索教师题目"/></label>
          <div class="teacher-directory-list"><button v-for="item in directory" :key="item.id" :class="{current:shown?.id===item.id}" :aria-current="shown?.id===item.id?'step':undefined" @click="d.safe(()=>showItem(item.id))"><div class="index-meta"><span class="question-number">{{t.detail.items.findIndex(entry=>entry.id===item.id)+1}}</span><span class="question-chapter" :data-tooltip="item.question_snapshot.chapter">{{item.question_snapshot.chapter}}</span><i class="teacher-status" :class="item.status">{{itemLabels[item.status]}}</i></div><b class="index-title">{{item.prompt}}</b><small v-if="item.part_id" class="teacher-question-source">{{item.question_snapshot.title}}</small></button></div>
        </div>
        <div ref="bankPickerHost" class="bank-picker-host"/>
      </aside>
      <div class="teacher-content">
        <div v-if="t.finished" class="teacher-round-summary"><CheckCircle2/><div><h2>{{t.round.status==='completed'?'本轮背诵完成':'本轮已结束'}}</h2><p>一次通过 {{summary?.first_pass}} · 补答通过 {{summary?.supplemented_pass}} · 跳过 {{summary?.skipped}} · 待核对 {{summary?.uncertain}} · 待回答 {{summary?.pending}}</p></div></div>
        <template v-if="shown">
          <div class="teacher-question-heading"><span class="eyebrow">{{shown.question_snapshot.chapter}} · {{shown.part_id?'案例小问':'简答题'}}</span><button v-if="!isCurrent&&!t.finished" class="teacher-follow" @click="selectedId=''">返回当前问题<ChevronRight/></button><h2>{{shown.prompt}}</h2></div>
          <details v-if="shown.material" class="teacher-material"><summary>案例材料</summary><p class="preserve">{{shown.material}}</p></details>
          <div v-if="isCurrent&&!t.finished" class="teacher-live-state" :class="t.round.phase" role="status"><span class="teacher-state-icon"><Mic v-if="t.round.phase==='listening'"/><Volume2 v-else-if="['speaking','feedback'].includes(t.round.phase)"/><Pause v-else-if="t.round.phase==='paused'"/><Search v-else/></span><div><b>{{phase}}</b><p>{{t.message||t.round.message||stageHint}}</p></div></div>
          <div v-if="isCurrent&&!t.finished" class="teacher-answer"><div><label for="teacher-answer">{{shown.attempts.some(a=>a.answer_epoch===shown?.answer_epoch)?'本次补答':'我的回答'}}</label><span>{{shown.draft.length}} 字</span></div><textarea id="teacher-answer" :value="shown.draft" :readonly="!canEdit" maxlength="60000" :placeholder="t.round.phase==='listening'?'正在收音，说出你的回答…':'语音转写会显示在这里；暂停后可以修改文字。'" @input="t.edit(($event.target as HTMLTextAreaElement).value)"/><p class="teacher-command-help">收音口令：回答完毕 · 老师暂停 · 老师重读 · 老师跳过</p></div>
          <article v-if="latest?.evaluation" class="teacher-feedback"><header><b><CheckCircle2 v-if="latest.evaluation.passed"/><Search v-else/>{{latest.evaluation.passed?'本问通过':'教师反馈'}}</b><span>{{latest.evaluation.valid?'已核对':'待核对'}}</span></header><p>{{latest.evaluation.summary}}</p><p v-if="latest.evaluation.hint">{{latest.evaluation.hint}}</p><details><summary>查看要点与作答依据</summary><div v-for="point in latest.evaluation.points" :key="point.index" class="teacher-point"><span class="teacher-status" :class="point.status">要点 {{point.index+1}} · {{pointLabels[point.status]}}</span><p>{{point.reason}}</p><blockquote v-for="(evidence,index) in point.evidence" :key="index">{{evidence.quote}}</blockquote></div><p v-for="error in latest.evaluation.errors" :key="error.id" class="teacher-error">{{error.reason}}<q>{{error.quote}}</q></p><p v-for="(correction,index) in latest.evaluation.corrections" :key="index">已明确纠正：{{correction.reason}}<q>{{correction.quote}}</q></p></details></article>
          <details v-if="shown.attempts.length" class="teacher-attempts"><summary>本问回答记录 <span>{{shown.attempts.length}} 次</span></summary><article v-for="(attempt,index) in shown.attempts" :key="attempt.id"><header><b>{{index+1}}. {{{answer:'初答',supplement:'补答',correction:'文字修订'}[attempt.kind||'answer']||'回答'}}</b><small>{{attempt.replaced_by?'已由后续修订替换':attempt.answer_epoch!==shown.answer_epoch?'重新回答前的记录':''}}</small><button v-if="isCurrent&&!t.finished&&!attempt.replaced_by&&attempt.answer_epoch===shown.answer_epoch" @click="d.safe(()=>correct(attempt))">修改后重评</button></header><p class="preserve">{{attempt.text}}</p><small v-if="attempt.evaluation">{{attempt.evaluation.summary}}</small></article></details>
          <details class="teacher-reference" :open="referenceOpen" @toggle="referenceOpen=($event.target as HTMLDetailsElement).open"><summary><Eye/>参考答案<span>默认隐藏</span></summary><p class="preserve">{{shown.reference}}</p></details>
        </template>
      </div>
    </div>
    <footer class="assessment-footer teacher-footer"><div class="assessment-toolbar"><span class="assessment-position">{{Math.min(t.round.index+1,t.round.queue.length)}} / {{t.round.queue.length}}</span><template v-if="!t.finished&&isCurrent"><button :disabled="t.pausing||t.working||(!t.active&&!t.preparing)" @click="d.safe(pause)"><Pause/>暂停</button><button :disabled="t.pausing||t.working||t.preparing" @click="d.safe(()=>t.action('replay'))"><Volume2/>重读</button><button :disabled="t.pausing||t.working||t.preparing" @click="d.safe(()=>t.action('skip'))"><SkipForward/>跳过</button><button v-if="t.round.status==='paused'" :disabled="t.pausing||t.working||t.preparing" @click="d.safe(restart)"><RotateCcw/>重答</button><button v-if="['speaking','feedback'].includes(t.round.phase)" class="primary" :disabled="t.pausing||t.working" @click="d.safe(()=>t.action('listen'))"><Mic/>开始回答</button><button v-else-if="t.round.phase==='listening'" class="primary" :disabled="t.pausing||t.working" @click="d.safe(submit)"><Check/>答完了</button><button v-else-if="t.round.status==='paused'" class="primary" :disabled="t.preparing||t.working" @click="d.safe(t.start)"><Play/>{{t.preparing?'准备中…':'继续背诵'}}</button><button v-if="t.round.status==='paused'&&t.current?.draft.trim()" :disabled="t.preparing||t.working" @click="d.safe(submit)"><Send/>提交文字</button><span v-if="t.round.phase==='evaluating'" class="teacher-footnote" role="status">正在核对，可以暂停</span></template><button v-else-if="!t.finished" class="primary" @click="selectedId=''">返回当前问题<ChevronRight/></button><button v-else class="primary" @click="d.safe(()=>openSettings('new'))"><Plus/>再开一轮</button></div></footer>
  </template>
  <Teleport to="body"><div v-if="correction" class="modal-backdrop teacher-correction-backdrop" @keydown.esc="!t.working&&(correction=null)"><section ref="correctionPanel" class="modal teacher-correction-modal" role="dialog" aria-modal="true" aria-labelledby="teacher-correction-title"><header><h2 id="teacher-correction-title">修订识别文字</h2><button class="icon" aria-label="取消修订" :disabled="t.pausing||t.working" @click="correction=null"><X/></button></header><div class="pad"><p>修改识别错字后，保存为本次回答的新版本并重新核对。原文和当前未提交的补答仍会保留。</p><label for="teacher-correction-text">本次回答</label><textarea id="teacher-correction-text" v-model="correction.text" maxlength="60000" :readonly="t.working" autofocus/></div><footer><button :disabled="t.pausing||t.working" @click="correction=null">取消</button><button class="primary" :disabled="t.pausing||t.working||!correction.text.trim()" @click="d.safe(saveCorrection)"><Send/>保存并重评</button></footer></section></div></Teleport>
</section>
</template>
