<script setup lang="ts">
import {computed,getCurrentInstance,ref,shallowRef,watch} from 'vue'
import {ArrowLeft,ArrowRight,BookOpenCheck,BookmarkPlus,ChevronRight,FlaskConical,History,RotateCcw} from 'lucide-vue-next'
import {
  captureInquiry,inquiryFocus,inquiryGeneration,inquiryReady,openInquiry,type InquirySource
} from '../inquiry'
import {
  choices,compareVotes,experimentExcerpt,originalBallots,rankingLabel,rankings,readExperiment,runExperiment,voters,
  type Ballots,type Experiment,type Outcome,type Ranking
} from '../inquiryVote'

const props=defineProps<{source?:InquirySource}>()
const emit=defineEmits<{back:[]}>()
const canBack=!!getCurrentInstance()?.vnode.props?.onBack
const before=shallowRef<Ballots>(originalBallots()),voter=ref(0),ranking=ref<Ranking>('BAC'),prediction=ref<Outcome|''>('')
const experiment=shallowRef<Experiment>(),thought=ref(''),saved=shallowRef<{id:string;title:string}>()
const prior=shallowRef<{test:Experiment;thought:string}[]>([])
const opening=ref(false),showAll=ref(false),unavailable=ref(false),predictionReset=ref(false)
const previous=computed(()=>compareVotes(before.value))
const report=computed(()=>experiment.value&&runExperiment(experiment.value))
const selected=computed(()=>report.value?.result||previous.value)
const points={A:{x:210,y:39},B:{x:348,y:199},C:{x:72,y:199}}
const arrows=computed(()=>selected.value.comparisons.map((pair,index)=>{
  const from=points[pair.winner],to=points[pair.loser]
  const length=Math.hypot(to.x-from.x,to.y-from.y)
  const dx=(to.x-from.x)/length,dy=(to.y-from.y)/length
  return {startX:from.x+dx*25,startY:from.y+dy*25,endX:to.x-dx*30,endY:to.y-dy*30,
    score:Math.max(pair.forA.length,pair.forB.length)+' ∶ '+Math.min(pair.forA.length,pair.forB.length),
    labelX:[307,210,113][index],labelY:[112,225,112][index],
    accent:!!experiment.value&&previous.value.comparisons[index].winner!==pair.winner}
}))
const status=computed(()=>{
  if(!experiment.value||!report.value)return ''
  const guess=experiment.value.prediction
  if(!guess)return '本次没有预先判断。'
  return '你预测「'+choices[guess]+'」，'+(guess===report.value.result.outcome?'与结果一致。':'与结果不同。')
})
function setRound(record?:Experiment,comment=''){
  experiment.value=record
  before.value=record?.before||originalBallots()
  voter.value=record?.voter??0
  ranking.value=record?.ranking||'BAC'
  prediction.value=record?.prediction||''
  thought.value=comment;saved.value=undefined;showAll.value=false;predictionReset.value=false
}
watch([inquiryGeneration,()=>props.source],()=>{
  prior.value=[]
  const historical=props.source?.kind==='demo'
  const original=historical?readExperiment(props.source?.mark):undefined
  unavailable.value=historical&&!original
  setRound(original)
},{immediate:true})
watch([voter,ranking],()=>{
  if(!experiment.value&&prediction.value){prediction.value='';predictionReset.value=true}
},{flush:'sync'})
function newExperiment(){
  unavailable.value=false
  setRound()
}
function choose(index:number){
  if(experiment.value)return
  voter.value=index
  if(ranking.value===before.value[index])ranking.value=rankings.find(v=>v!==before.value[index])!
}
function calculate(){
  if(experiment.value||ranking.value===before.value[voter.value])return
  experiment.value={before:before.value,voter:voter.value,ranking:ranking.value,prediction:prediction.value}
}
function retain(){
  if(experiment.value)prior.value=[{test:experiment.value,thought:thought.value},...prior.value]
}
function another(reset=false){
  const next=report.value?.after
  retain();setRound()
  if(!reset&&next){
    before.value=next
    choose(0)
  }
}
function resume(index:number){
  const selected=prior.value[index]
  prior.value=prior.value.filter((_,i)=>i!==index)
  retain();setRound(selected.test,selected.thought)
}
function save(kind:'new'|'evidence'){
  const test=experiment.value
  if(!test||opening.value||!inquiryReady.value)return
  const context=props.source
  const source:InquirySource={
    kind:'demo',title:'三人表决 · 改变一个条件',quote:experimentExcerpt(test),
    mark:JSON.stringify({version:1,...test}),courseId:context?.courseId,courseTitle:context?.courseTitle,
    lessonId:context?.lessonId,lessonTitle:context?.lessonTitle
  }
  opening.value=true
  captureInquiry(source,kind,{
    title:'为什么每个人的偏好都有先后，集体选择却可能出现循环？',
    thought:thought.value,nature:'教学演示',questionId:kind==='evidence'?inquiryFocus.value?.id:undefined,
    onSaved:row=>{saved.value={id:row.id,title:row.title}},onClose:()=>{opening.value=false}
  })
}
</script>
<template>
  <main class="ui iq condition-lab">
    <div v-if="!inquiryReady" class="blank"><h2>演示暂时收起</h2><p>请在资料库就绪并结束计时考试后继续。</p></div>
    <section v-else-if="unavailable" class="condition-body iq-column">
      <h2>这次演示无法还原</h2>
      <p>记录中的排序不完整或版本不受支持。下面保留当时的摘录，重新演示将使用初始排序。</p>
      <blockquote v-if="source?.quote" class="iq-quote">{{source.quote}}</blockquote>
      <div class="iq-controls">
        <button v-if="canBack" @click="emit('back')"><ArrowLeft/>返回</button>
        <button @click="newExperiment">开始一轮新演示</button>
      </div>
    </section>
    <div v-else class="condition-body iq-column">
      <header class="iq-line">
        <span class="iq-caption"><FlaskConical/> 教学演示　/　改变一个条件</span>
        <div class="iq-controls">
          <button v-if="canBack" class="link" @click="emit('back')"><ArrowLeft/>返回</button>
          <button class="plain" @click="another(true)"><RotateCcw/>恢复初始排序</button>
        </div>
      </header>
      <h1>改变一个条件，看看三名投票人的两两比较</h1>
      <p class="iq-prose lab-intro">三个人要从 A、B、C 中选一个。每次只比较两项，排在前面的那项得一票。能在两场比较中都获胜的选项，才是多数胜者。</p>
      <div class="lab-columns">
        <section class="iq-column lab-controls">
          <fieldset v-if="!experiment" class="lab-prediction">
            <legend>先做预测 <small>可选</small></legend>
            <p>如果把{{voters[voter]}}的排序从 {{rankingLabel(before[voter])}} 改为 {{rankingLabel(ranking)}}，你猜会发生什么？</p>
            <small v-if="predictionReset&&!prediction" role="status">条件变了，刚才的预测已清除。可以重新选一次。</small>
            <div class="lab-guesses">
              <label v-for="(name,key) in choices" :key="key" class="iq-option">
                <input v-model="prediction" type="radio" name="condition-prediction" :value="key" @change="predictionReset=false">{{name}}
              </label>
            </div>
          </fieldset>
          <div v-else class="iq-hint">{{status}}</div>
          <div class="iq-line"><h2>{{experiment?'这次的改动':'改变一个条件'}}</h2><small>从最喜欢排到最不喜欢</small></div>
          <div class="lab-voters">
            <button v-for="(ballot,index) in before" :key="index" :aria-pressed="voter===index" :disabled="!!experiment"
              :class="{chosen:voter===index}" @click="choose(index)">
              <b>{{voters[index]}}</b><span>{{rankingLabel(ballot)}}</span>
              <template v-if="voter===index"><ArrowRight/><strong>{{rankingLabel(ranking)}}</strong></template>
            </button>
          </div>
          <template v-if="!experiment">
            <label>把{{voters[voter]}}的排序改为
              <select v-model="ranking" aria-label="新的偏好排序">
                <option v-for="option in rankings.filter(v=>v!==before[voter])" :key="option" :value="option">{{rankingLabel(option)}}</option>
              </select>
            </label>
            <div class="iq-line">
              <button class="primary" @click="calculate">改变条件，查看结果 <ArrowRight/></button>
              <button v-if="prediction" class="link" @click="prediction=''">清除预测</button>
            </div>
          </template>
          <template v-else>
            <p class="iq-prose">{{report?.explanation}}</p>
            <button class="link" @click="another()">沿用新排序，再改一个条件 <ChevronRight/></button>
          </template>
        </section>
        <section class="iq-column lab-results" aria-live="polite">
          <h2>{{experiment?'改变后的两两比较':'原来的两两比较'}}</h2>
          <div class="lab-pairs">
          <article v-for="(pair,i) in selected.comparisons" :key="pair.a" class="lab-pair">
            <b>{{pair.a}} 与 {{pair.b}}</b>
            <div class="iq-line">
              <span class="lab-count">{{pair.score}}</span>
              <strong>{{pair.winner}} 胜</strong>
            </div>
            <small v-if="report">改变前 {{previous.comparisons[i].score}} · {{previous.comparisons[i].winner}} 胜</small>
          </article>
          </div>
          <p class="iq-prose lab-conclusion">{{selected.conclusion}}</p>
          <div class="iq-line"><h3>多数选择关系图</h3><small>箭头由胜者指向落败的一方</small></div>
          <svg viewBox="0 0 420 250" class="lab-graph" role="img" :aria-label="selected.comparisons.map(p=>p.winner+' 胜 '+p.loser).join('，')">
            <defs>
              <marker v-for="tone in ['major','changed']" :key="tone" :id="'vote-'+tone" refX="7" refY="4" markerWidth="8" markerHeight="8" orient="auto">
                <path d="M0,0 L8,4 L0,8 L2,4 Z" :fill="tone==='changed'?'var(--iq-brass)':'var(--ui-accent)'"/>
              </marker>
            </defs>
            <g v-for="(line,index) in arrows" :key="index" :class="{accent:line.accent}">
              <line :x1="line.startX" :y1="line.startY" :x2="line.endX" :y2="line.endY"
                :marker-end="line.accent?'url(#vote-changed)':'url(#vote-major)'"/>
              <text :x="line.labelX" :y="line.labelY">{{line.score}}</text>
            </g>
            <g v-for="(pos,key) of points" :key="key" :class="{accent:key===selected.outcome}">
              <circle :cx="pos.x" :cy="pos.y" r="22"/><text :x="pos.x" :y="pos.y" class="lab-node">{{key}}</text>
            </g>
          </svg>
          <small>{{selected.outcome==='cycle'?'三支箭头首尾相连，没有共同胜者。':'铜色圆圈标出多数胜者。'}}{{arrows.some(a=>a.accent)?'铜色箭头表示多数选择改变了方向。':''}}图中票数按胜方、负方排列。</small>
          <details><summary>每个人投给了谁？</summary>
            <p v-for="pair in selected.comparisons" :key="pair.a">{{pair.a}} 得票来自{{pair.forA.join('、')||'无人'}}　·　{{pair.b}} 得票来自{{pair.forB.join('、')||'无人'}}</p>
          </details>
          <details><summary>为什么会这样？</summary>
            <p>每一对选项都由多数人决定，支持这个多数的两个人可能每次都不同。个人排序各自一致，也无法保证集体的两两比较一定有共同第一名。这里演示固定三人、三项、无并列的表决规则。</p>
          </details>
        </section>
      </div>
      <section v-if="experiment" class="iq-column lab-record">
        <label>我的解释<textarea v-model="thought" maxlength="20000" rows="3" placeholder="哪一票改变了多数？还有哪一对的结果保持不变？" @input="saved=undefined"/></label>
        <div class="iq-line">
          <small>只在你保存后留下记录。这次演示不计入课堂实验或正式成绩。</small>
          <div class="iq-controls">
            <button :disabled="opening" @click="save('new')"><BookOpenCheck/>连同问题保存</button>
            <button class="primary" :disabled="opening" @click="save('evidence')"><BookmarkPlus/>保存为问题证据</button>
          </div>
        </div>
        <button v-if="saved" class="iq-inline" @click="openInquiry(saved.id)">查看已保存的问题　{{saved.title}}</button>
      </section>
      <section v-if="prior.length" class="iq-column">
        <div class="iq-line"><h2><History/> 本页尝试</h2><small>尚未保存的尝试只保留到离开此页。</small></div>
        <button v-for="(record,n) in prior.slice(0,showAll?prior.length:4)" :key="n" class="list-row" @click="resume(n)">
          <span class="iq-stretch">{{voters[record.test.voter]}}　{{rankingLabel(record.test.before[record.test.voter])}} → {{rankingLabel(record.test.ranking)}}</span>
          <span>{{choices[runExperiment(record.test).result.outcome]}}</span><ChevronRight/>
        </button>
        <button v-if="prior.length>4" class="link" @click="showAll=!showAll">{{showAll?'收起':'查看全部尝试'}}</button>
      </section>
    </div>
  </main>
</template>
<style scoped>
.condition-lab{min-height:0;flex:1;overflow:auto;padding:clamp(18px,2.7vw,40px);container-type:inline-size}
.condition-lab .condition-body{max-width:1040px;margin:auto;gap:20px;padding-bottom:28px}
.condition-lab header{padding-bottom:12px;border-bottom:1px solid var(--ui-line)}
.condition-lab header svg,.condition-lab h2 svg{vertical-align:-3px}
.condition-lab h1{font:700 clamp(24px,2.1vw,30px)/1.5 var(--font-ui);text-wrap:pretty}
.condition-lab .lab-intro{max-width:50em;color:var(--ui-muted)}
.condition-lab .lab-columns{display:grid;grid-template-columns:minmax(0,.85fr) minmax(0,1.15fr);gap:clamp(20px,2.3vw,34px);align-items:start}
.condition-lab .lab-controls,.condition-lab .lab-results,.condition-lab .lab-record{background:var(--iq-paper);padding:21px 23px;border:1px solid var(--ui-line);border-radius:7px}
.condition-lab .lab-controls{gap:18px}
.condition-lab .lab-prediction{border-bottom:1px solid var(--ui-line);padding-bottom:20px}
.condition-lab .lab-prediction legend{font-size:17px;font-weight:600;margin-bottom:12px}
.condition-lab .lab-prediction p{color:var(--ui-muted)}
.condition-lab .lab-voters{display:flex;flex-direction:column;gap:6px}
.condition-lab .lab-voters button{width:100%;justify-content:flex-start;gap:clamp(10px,1.7vw,24px);padding:12px 16px;border:1px solid transparent;border-radius:4px;background:none;font-size:16px;flex-wrap:wrap}
.condition-lab .lab-voters button:disabled{opacity:1}
.condition-lab .lab-voters button.chosen{border-color:var(--ui-line);background:var(--iq-tint);color:var(--ui-accent)}
.condition-lab .lab-voters b{color:var(--iq-brass)}
.condition-lab .lab-voters button strong{font-weight:600}
.condition-lab .lab-guesses{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:8px;margin-top:12px}
.condition-lab .lab-guesses label{border:1px solid var(--ui-line);border-radius:5px;padding:10px}
.condition-lab .lab-guesses label:has(input:checked){border-color:var(--ui-accent);background:var(--iq-tint)}
.condition-lab .lab-pairs{display:grid;grid-template-columns:repeat(auto-fit,minmax(105px,1fr));gap:10px}
.condition-lab .lab-pair{display:flex;flex-direction:column;gap:6px;background:var(--ui-page);border:1px solid var(--ui-line);padding:12px;border-radius:5px}
.condition-lab .lab-count{font-size:17px;font-variant-numeric:tabular-nums;letter-spacing:.08em}
.condition-lab .lab-pair strong{color:var(--iq-green)}
.condition-lab .lab-conclusion{border-bottom:1px solid var(--ui-line);padding-bottom:13px}
.condition-lab .lab-results svg.lab-graph{display:block;width:100%;height:auto;max-height:265px;border:1px solid var(--ui-line);background:var(--ui-page);border-radius:6px;fill:none;stroke:none;color:var(--ui-accent)}
.condition-lab .lab-graph .accent{color:var(--iq-brass)}
.condition-lab .lab-graph line,.condition-lab .lab-graph circle{stroke:currentColor;stroke-width:1.8px}
.condition-lab .lab-graph circle{fill:var(--iq-paper)}
.condition-lab .lab-graph text{fill:currentColor;stroke:none;font:600 15px var(--font-ui);text-anchor:middle;dominant-baseline:middle}
.condition-lab .lab-graph .lab-node{font:700 22px var(--iq-serif)}
@container(max-width:770px){.condition-lab .lab-columns{grid-template-columns:minmax(0,1fr);gap:22px}.condition-lab .lab-results{padding:18px}}
</style>
