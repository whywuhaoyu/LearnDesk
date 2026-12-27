<script setup lang="ts">
import {computed} from 'vue'
import {ArrowLeft,ArrowRight,BookOpen,CircleHelp,Lightbulb} from 'lucide-vue-next'
import {inquiryReady,type CaptureMode} from '../inquiry'
import {advice,dimensions,renderDaily,trail,verdict,type DailyArticle,type DailyTab,type Step} from '../daily'
const props=defineProps<{doc:DailyArticle;index:number;result:boolean;busy:boolean}>()
const emit=defineEmits<{
  tab:[tab:DailyTab,index?:number];draft:[answer:string];act:[action:Step];deliver:[];home:[];link:[e:MouseEvent]
  inquiry:[index:number,mode:CaptureMode]
}>()
const all=computed(()=>props.doc.questions)
const q=computed(()=>all.value[props.index])
const last=computed(()=>q.value.events.at(-1))
const lastAnswer=computed(()=>q.value?.events.filter(e=>e.action==='submit').at(-1))
const explanation=computed(()=>renderDaily(q.value?.explanation||'',props.doc.links,props.doc.images))
const guidance=['找出能区分两种解释的证据。','换一个场景，哪些条件仍然相同？','改变关键条件，结论还成立吗？']
function firstAttempt(i:number){
  const events=all.value[i].events,first=events.find(e=>e.action==='submit')
  if(!first)return '未提交'
  if(first.previous)return '恢复前已接触'
  if(first.revealed)return '看过解析再答'
  if(first.hints)return '得到提示再答'
  if(events[0]!==first)return '暂时不会后尝试'
  return first.correct?'独立首答正确':'独立首答有误'
}
const answered=computed(()=>all.value.filter(x=>x.events.some(e=>e.action==='submit')).length)
const count=(state:string)=>all.value.filter(x=>verdict(x)===state).length
const summary=computed(()=>{
  if(!answered.value)return '本篇尚未提交答案'
  const solved=all.value.filter(x=>x.events.at(-1)?.correct).length
  if(!solved)return '可以回到原文，再想一想'
  if(solved===3&&count('独立答对')===3)return '三道题都在独立首答时答对了'
  return '已答对 '+solved+' 题，其中 '+count('独立答对')+' 题是独立首答'
})
const letter=(i:number)=>String.fromCharCode(65+i)
const next=()=>props.index===2?emit('tab','result'):emit('tab','quiz',props.index+1)
</script>
<template>
  <div class="daily-grid">
    <section v-if="result" class="daily-result">
      <div class="kicker">第 {{doc.issue}} 篇　·　{{doc.fields}}</div>
      <h1>{{summary}}</h1>
      <p class="muted">已提交 {{answered}} / 3 题。{{answered===3?'首答、求助和复答分别记录。':'其余题目保留原状态。'}}</p>
      <div class="daily-log">
        <article v-for="(item,i) in all" :key="i">
          <div class="row between wrap">
            <h3>{{i+1}}　{{dimensions[i]}}</h3>
            <button class="link" @click="emit('tab','quiz',i)">{{item.events.at(-1)?.correct?'查看本题':'回到本题'}}<ArrowRight/></button>
          </div>
          <p class="log-title">{{item.title}}</p>
          <div class="row wrap"><span :class="{'daily-right':firstAttempt(i)==='独立首答正确'}">{{firstAttempt(i)}}</span>
            <template v-if="verdict(item)!=='独立答对'&&verdict(item)!=='未作答'"><ArrowRight/><span :class="item.events.at(-1)?.correct?'daily-right':'muted'">{{verdict(item)}}</span></template>
          </div>
          <details v-if="item.events.length||item.draft">
            <summary>作答经过</summary>
            <ol class="answer-trail">
              <li v-for="event in item.events" :key="event.id"><time>{{event.at.slice(0,10)}}</time>
                <span>{{trail({...item,events:[event],draft:''})}}</span>
              </li>
              <li v-if="item.draft"><span>未提交草稿</span><span>{{item.draft}}</span></li>
            </ol>
          </details>
          <button v-if="inquiryReady" class="link" @click="emit('inquiry',i,'new')">从这道题记问题</button>
        </article>
      </div>
      <div class="daily-message"><b>下次怎么练</b><p>{{advice(all)}}</p></div>
      <div class="row between wrap daily-end">
        <button class="plain" @click="emit('tab','read')"><ArrowLeft/>回到文章</button>
        <button class="primary" @click="emit('home')">回到今天<ArrowRight/></button>
      </div>
    </section>
    <section v-else class="daily-question">
      <div class="row between wrap quiz-chapter">
        <div class="row"><span class="number numeric">0{{index+1}}</span><div><b>{{dimensions[index]}}</b><small>第 {{index+1}} / 3 题　·　{{q.options.length?'单选':'填写数值'}}</small></div></div>
        <button class="link" @click="emit('tab','read')"><BookOpen/>回看原文</button>
      </div>
      <h2 id="daily-question">{{q.title}}</h2>
      <div v-if="q.options.length" class="stack" role="radiogroup" aria-labelledby="daily-question">
        <label v-for="(option,i) in q.options" :key="i" class="daily-choice">
          <input type="radio" name="daily-pick" :value="letter(i)" :disabled="busy||!!last?.correct"
            :checked="(last?.correct?last.answer:q.draft)===letter(i)" @change="emit('draft',letter(i))">
          <strong>{{letter(i)}}</strong><span>{{option}}</span>
        </label>
      </div>
      <input v-else aria-labelledby="daily-question" inputmode="decimal" placeholder="请输入数值，不带单位" maxlength="32"
        :value="last?.correct?last.answer:q.draft" :disabled="busy||!!last?.correct" @input="emit('draft',($event.target as HTMLInputElement).value)">
      <div v-if="q.hints.length" class="daily-message hint" role="status" @click="emit('link',$event)">
        <section v-for="(hint,n) in q.hints" :key="n">
          <b>{{n?'二级提示 · 试着推一步':'一级提示 · 留意条件'}}</b>
          <div class="daily-markdown solution" v-html="renderDaily(hint,doc.links,doc.images)"/>
        </section>
      </div>
      <div v-if="q.explanation" class="daily-message" role="status">
        <b>{{last?.correct?verdict(q):'本题解析'}}　·　答案 {{q.answer}}</b>
        <p v-if="last?.correct===false">上次选了 {{last.answer}}，可以再试一次。</p>
        <div class="daily-markdown solution" @click="emit('link',$event)" v-html="explanation"/>
      </div>
      <div v-else-if="lastAnswer?.correct===false" class="try-again" role="status">
        <b>上次提交的 {{lastAnswer.answer}} 还不对。</b> 首答已记录，可以换个思路再试。
      </div>
      <div v-else-if="last?.action==='pass'&&!q.draft" class="daily-message" role="status">已记下“暂时不会”。可以继续尝试，也可以先做下一题。</div>
      <div class="row wrap daily-actions">
        <template v-if="!last?.correct">
          <button class="primary" :disabled="busy||!q.draft.trim()" @click="emit('act','submit')">{{q.explanation?'看解析后再答':lastAnswer?'提交复答':'提交本题'}}</button>
          <button v-if="!q.explanation&&q.hints.length<2" :disabled="busy" @click="emit('act','hint')"><Lightbulb/>{{q.hints.length?'再给一步':'给点提示'}}</button>
          <button v-if="!q.explanation&&last?.action!=='pass'" class="plain" :disabled="busy" @click="emit('act','pass')">暂时不会</button>
          <button v-if="!q.explanation&&q.events.some(e=>e.action==='pass'||e.action==='submit')" class="link" :disabled="busy" @click="emit('act','reveal')">查看本题解析</button>
        </template>
        <button v-else class="daily-outline" @click="next">{{index===2?'回看本次表现':'下一题'}}<ArrowRight/></button>
        <button v-if="inquiryReady" class="plain" @click="emit('inquiry',index,'new')"><CircleHelp/>记问题</button>
      </div>
      <div class="row between daily-end">
        <button class="plain" @click="index===0?emit('tab','read'):emit('tab','quiz',index-1)"><ArrowLeft/>{{index===0?'回到文章':'上一题'}}</button>
        <button v-if="!last?.correct" class="daily-outline" @click="next">{{index===2?'回看本次表现':'下一题'}}<ArrowRight/></button>
        <button v-else-if="index<2" class="link" @click="emit('tab','result')">回看记录</button>
      </div>
    </section>
    <aside class="daily-aside">
      <template v-if="!result">
        <section><h3>本篇检验</h3><p class="muted">已提交 {{answered}} / 3 题</p><div class="daily-qnav">
          <button v-for="(item,i) in all" :key="i" class="plain" :class="{active:index===i}" @click="emit('tab','quiz',i)">
            <span>{{i+1}}　{{dimensions[i]}}</span><small :class="{'daily-right':item.events.at(-1)?.correct}">{{verdict(item)}}</small>
          </button>
        </div></section>
        <section><h3>{{q.events.length?'本题作答过程':'可以怎样想'}}</h3>
          <p>{{q.events.length?trail(q):guidance[index]}}</p>
          <p class="muted">切题和回看原文会保留草稿。提示后答对单独记录，没提交的题不算错。</p>
        </section>
      </template>
      <section v-if="result||doc.delivery==='failed'||doc.delivery==='conflict'">
        <h3>学习反馈</h3>
        <p v-if="doc.delivery==='failed'" role="alert">已记在本机，反馈文件还没交付。无需重答。</p>
        <p v-else-if="doc.delivery==='conflict'" role="alert">反馈文件或签收记录需要核对，原文件已保留。请检查每日写作任务的交接提示，无需重答。</p>
        <p v-else-if="doc.delivery==='received'" class="daily-right">已归档到学习档案</p>
        <p v-else-if="doc.delivery==='pending'">{{doc.feedback?'待归档 · 等待写作任务签收':'反馈已暂停，待归档记录保留'}}</p>
        <p v-else>{{doc.feedback?'还没有待归档的答题记录':'答题记录仅保存在知习'}}</p>
        <button v-if="doc.delivery==='failed'&&doc.feedback" :disabled="busy" @click="emit('deliver')">重新交付</button>
        <button v-if="doc.delivery==='conflict'&&doc.feedback" :disabled="busy" @click="emit('deliver')">重新核对</button>
        <p v-if="all.some(x=>x.events.some(e=>!e.shared))" class="muted">关闭反馈期间的作答只保存在本机。</p>
        <p v-if="doc.feedback" class="muted">仅交付本系列的正式作答和求助记录。随手记、草稿、个人问题和解释留在本机。</p>
      </section>
      <section v-if="result&&doc.recall"><h3>隔一段时间再回想</h3>
        <p class="muted">{{doc.review?.due?'建议在 '+doc.review.due+' 再试一次。':'有空时可以回想这篇文章。'}}回忆自评只存在本机。</p>
        <button class="link" @click="emit('tab','recall')">试着回忆<ArrowRight/></button>
      </section>
    </aside>
  </div>
</template>
<style scoped>
.quiz-chapter{padding-bottom:15px;border-bottom:1px solid var(--ui-line)}
.quiz-chapter b,.quiz-chapter small{display:block}
.quiz-chapter b{font-size:16px}
.quiz-chapter .number{font:italic 39px/1.1 Georgia,serif;color:var(--ui-accent);margin-right:4px}
.daily-question h2{font-size:clamp(21px,1.7vw,26px);line-height:1.75;margin:24px 0;overflow-wrap:anywhere;white-space:pre-line}
.daily-question>input{max-width:26em;font-size:18px;padding:12px}
.daily-question .solution{font-size:17px;line-height:1.9}
.solution :deep(p){white-space:normal;margin:.55em 0}
.solution :deep(:is(h2,h3)){margin:.9em 0 .3em;font-size:1.08em}
.daily-question .hint section+section{border-top:1px solid var(--ui-line);padding-top:12px;margin-top:12px}
.daily-question .try-again{margin:17px 0;line-height:1.9}
.daily-log .log-title{font-size:16px;line-height:1.8;margin:8px 0 12px}
.daily-log details{margin-top:10px;color:var(--ui-muted);font-size:13px}
.daily-log summary{cursor:pointer;width:fit-content}
.daily-log .answer-trail{list-style:none;margin:8px 0;padding:2px 0 2px 13px;border-left:2px solid var(--ui-line)}
.answer-trail li{display:flex;flex-wrap:wrap;gap:5px 13px;margin:5px 0}
.answer-trail li>:last-child{color:var(--ui-ink)}
.daily-choice{display:flex;flex-direction:row;align-items:center;gap:15px;min-height:61px;border:1px solid var(--ui-line);border-radius:7px;padding:12px 16px;cursor:pointer;overflow-wrap:anywhere;font-size:16px;line-height:1.75;color:var(--ui-ink)}
.daily-choice input{width:17px;height:17px;accent-color:var(--ui-accent);margin:0;flex:none}
.daily-choice:has(input:enabled):hover{background:var(--ui-hover);border-color:var(--ui-accent)}
.daily-choice:has(input:checked){border-color:var(--ui-accent);background:var(--daily-soft)}
.daily-choice:has(input:focus-visible){outline:2px solid var(--ui-accent);outline-offset:2px}
.daily-choice:has(input:disabled){cursor:default}
.daily-choice strong{color:var(--ui-muted)}
.daily-actions{margin-top:18px}
.daily-right,.ui .daily-right{color:var(--daily-positive)}
.daily-qnav{display:grid;gap:5px;margin-left:-7px}
.daily-qnav button.plain{min-width:0;justify-content:space-between;padding:10px 9px;gap:5px;flex-wrap:wrap;white-space:normal}
.daily-qnav small{font-size:12px}
.daily-qnav button.active{background:var(--chosen);color:var(--ui-accent)}
.daily-result h1{margin:10px 0}
.daily-log{margin:23px 0 14px;border-top:1px solid var(--ui-line)}
.daily-log article{padding:17px 0;border-bottom:1px solid var(--ui-line)}
.daily-log article p{margin:4px 0;overflow-wrap:anywhere}
.daily-message.hint{background:color-mix(in srgb,#e3ad47 12%,var(--ui-page));border-color:#cb963a}
.daily-message.hint b{color:var(--ui-ink)}
@media(max-width:965px){.daily-question h2{font-size:19px}}
@media(max-width:745px){.daily-qnav{grid-template-columns:repeat(3,minmax(0,1fr));margin:0}.daily-qnav button.plain{justify-content:center}}
</style>
