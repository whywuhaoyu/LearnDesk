<script setup lang="ts">
import {computed,nextTick,ref} from 'vue'
import {ArrowDown,ArrowUp,BookOpen,ChevronDown,ChevronRight,FileText,GripVertical,Link,Paperclip,Play,Plus,Save,X} from 'lucide-vue-next'
import {api,pickFile} from '../api'
import {freshCourse,freshLesson,freshUnit,lessons,templates,uid,type Course,type DeskData,type Lesson,type Resource,type Subject,type Unit} from '../course'
import {libraryResource,librarySources} from '../courseLibrary'
import {blankQuestion,copy,kinds,type Bank,type Question} from '../types'
import CourseFromLibrary from './CourseFromLibrary.vue'
import QuestionEditor from './QuestionEditor.vue'

const props=defineProps<{data:DeskData;course?:Course;subject?:Subject;banks:Bank[];collect?:boolean}>()
const emit=defineEmits<{saved:[id:string];back:[];library:[];message:[s:string]}>()
const model=ref(props.course?copy(props.course):freshCourse(props.subject))
const initialLesson=props.course?'':JSON.stringify(model.value.units[0].lessons[0])
const saved=ref(JSON.stringify(model.value)),busy=ref(false),error=ref(''),preview=ref(false)
const available=computed(()=>props.data.subjects.filter(s=>!s.archived))
const subjectId=ref(model.value.subject_id),newSubject=ref(!subjectId.value)
const unitIndex=ref(0),lessonIndex=ref(0),scroll=ref<HTMLElement>()
const unit=computed<Unit>(()=>model.value.units[unitIndex.value])
const lesson=computed<Lesson|undefined>(()=>unit.value?.lessons[lessonIndex.value])
const collapsed=ref<string[]>([])
const selected=ref<Question>(),addLink=ref(false),assign=ref(false),search=ref('')
const link=ref<Resource>({id:'',title:'',url:'',kind:'video',page:1})
const choices=ref<Resource[]>([])
const choiceLimit=ref(50)
const bankChoice=ref(''),questionSearch=ref(''),linked=ref<string[]>([])
const bankQuestions=ref<Question[]>([]),titles=ref<Record<string,string>>({})
const filtered=computed(()=>{
  const q=questionSearch.value.trim().toLowerCase()
  return bankQuestions.value.filter(item=>!item.archived&&(!q||[item.number,item.title,item.chapter].join(' ').toLowerCase().includes(q)))
})
async function pickQuestions(bankId:string){
  if(!lesson.value||!bankId)return
  if(!bankChoice.value)linked.value=lesson.value.question_ids.slice()
  const data=await api<{questions:Question[]}>('/banks/'+encodeURIComponent(bankId))
  bankChoice.value=bankId;questionSearch.value='';bankQuestions.value=data.questions
  for(const item of data.questions)titles.value[item.id]=item.title
}
function linkSelected(){
  if(lesson.value)lesson.value.question_ids=linked.value.slice()
  bankChoice.value=''
}
const pendingRemoval=ref<{kind:'unit'|'lesson';id:string}>()
const selection=computed(()=>({title:lesson.value?.title||unit.value.title,label:'第 '+(unitIndex.value+1)+' 单元'+(lesson.value?' · 第 '+(lessonIndex.value+1)+' 节':'')}))
const collecting=ref(props.collect),collector=ref<{dirty:boolean}>()
function backFromLibrary(){
  collecting.value=false
  if(props.collect&&saved.value===JSON.stringify(model.value))emit('back')
}
function fromLibrary(rows:Lesson[]){
  if(!rows.length)return
  const existing=unit.value.lessons
  if(existing.length===1&&JSON.stringify(existing[0])===initialLesson)existing.splice(0,1)
  const index=existing.length
  existing.push(...rows)
  collecting.value=false
  focus(unitIndex.value,index)
}
const dirty=computed(()=>!!collector.value?.dirty||saved.value!==JSON.stringify(model.value)||!!selected.value||addLink.value||!!bankChoice.value||busy.value)
function group(){
  const s=props.data.subjects.find(v=>v.id===subjectId.value)
  if(!s){model.value.subject='';newSubject.value=true;model.value.subject_id='';return}
  newSubject.value=false;model.value.subject=s.title;model.value.subject_id=s.id
  if(!props.course)model.value.template=s.template
}
function focus(u:number,j:number){
  unitIndex.value=u;lessonIndex.value=j;preview.value=false;error.value=''
  pendingRemoval.value=undefined
  collapsed.value=collapsed.value.filter(id=>id!==unit.value.id)
  if(scroll.value)scroll.value.scrollTop=0
}
function toggle(index:number){
  const id=model.value.units[index].id
  if(index===unitIndex.value&&!collapsed.value.includes(id))collapsed.value.push(id)
  else focus(index,0)
}
function appendUnit(){
  const u=freshUnit();u.title='单元 '+(model.value.units.length+1);u.lessons=[]
  model.value.units.push(u);appendLesson(model.value.units.length-1)
}
function appendLesson(index:number){
  const u=model.value.units[index]
  const item=freshLesson()
  item.lab=model.value.template==='practice'
  u.lessons.push(item);focus(index,u.lessons.length-1)
  void nextTick(()=>scroll.value?.querySelector<HTMLInputElement>('[aria-label="小节标题"]')?.focus())
}
function remove(){
  const item=pendingRemoval.value
  if(!item)return
  if(item.kind==='unit'&&model.value.units.length>1&&unit.value.id===item.id){
    model.value.units.splice(unitIndex.value,1);focus(Math.max(0,unitIndex.value-1),0)
  }else if(item.kind==='lesson'&&lesson.value?.id===item.id){
    unit.value.lessons.splice(lessonIndex.value,1);focus(unitIndex.value,Math.max(0,lessonIndex.value-1))
  }
  pendingRemoval.value=undefined
}
let dragging:{kind:'unit'|'lesson';u:number;j?:number}|undefined
function drag(e:DragEvent,u:number,j?:number){
  dragging={kind:j===undefined?'unit':'lesson',u,j}
  e.dataTransfer?.setData('text/plain',dragging.kind)
}
function reorder(u:number,to:number,j?:number,dest?:number){
  const units=model.value.units
  if(j===undefined){
    if(to<0||to>=units.length)return
    units.splice(to,0,units.splice(u,1)[0]);focus(to,0)
  }else{
    const idx=dest??units[to].lessons.length
    if(idx<0||idx>units[to].lessons.length||!units[u].lessons[j])return
    const [item]=units[u].lessons.splice(j,1)
    units[to].lessons.splice(idx,0,item)
    focus(to,units[to].lessons.indexOf(item))
  }
}
function drop(u:number,j?:number){
  if(!dragging)return
  reorder(dragging.u,u,dragging.j,j);dragging=undefined
}
function setPrimary(r:Resource){
  if(!lesson.value)return
  for(const item of lesson.value.resources)item.primary=item.id===r.id
}
function append(r:Resource){
  if(!lesson.value)return
  if(r.kind==='video'&&!lesson.value.resources.some(x=>x.kind==='video'))r.primary=true
  if(r.kind==='pdf')r.page??=1
  lesson.value.resources.push(r)
  addLink.value=false;assign.value=false
}
function detach(n:number){
  if(!lesson.value)return
  const [removed]=lesson.value.resources.splice(n,1)
  const next=lesson.value.resources.find(r=>r.kind==='video')
  if(removed.primary&&next)setPrimary(next)
}
function newLink(kind:'video'|'text'){
  link.value={id:uid(),title:'',url:'',kind,page:1};addLink.value=true
}
function confirmLink(){
  const value=copy(link.value)
  if(value.kind==='text')value.url=''
  else value.text=''
  if(!value.title.trim()||!(value.url?.trim()||value.text?.trim()))throw Error('请补全资料标题和内容。')
  if(value.url&&!/^https?:\/\//i.test(value.url))throw Error('请填写 http 或 https 网址。')
  append(value)
}
async function run(work:()=>unknown|Promise<unknown>){
  if(busy.value)return
  error.value='';busy.value=true
  try{await work()}catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{busy.value=false}
}
async function local(){
  const path=await pickFile('lesson')
  if(path)append(await api<Resource>('/courses/attachments',{generation:props.data.generation,path}))
}
async function library(){
  choices.value=(await librarySources(search.value)).map(libraryResource)
  choiceLimit.value=50
}
function addQuestion(q:Question){
  if(!lesson.value)return
  const list=lesson.value.questions
  const i=list.findIndex(x=>x.id===q.id)
  if(i!==-1)list[i]=q
  else list.push({...q,id:uid()})
  selected.value=undefined
}
function check(){
  if(!model.value.subject.trim()||!model.value.title.trim())throw Error('请填写科目和课程名称。')
  for(const [i,u] of model.value.units.entries()){
    if(!u.title.trim()){focus(i,0);throw Error('请填写第 '+(i+1)+' 单元的名称。')}
    for(const [j,v] of u.lessons.entries()){
      if(!v.title.trim()||!Number.isInteger(v.minutes)||v.minutes<1||v.minutes>1440){
        focus(i,j);throw Error('请填写小节标题和 1 到 1440 分钟内的预计时长。')
      }
      if(v.resources.some(r=>r.kind==='pdf'&&(!r.page||!Number.isInteger(r.page)||r.page<1||r.page>100000))){
        focus(i,j);throw Error('请为讲义填写 1 到 100000 之间的整数页码。')
      }
    }
  }
}
async function commit(){
  check()
  const c=model.value
  if(!subjectId.value){
    const existing=props.data.subjects.find(s=>s.title.trim().toLowerCase()===c.subject.trim().toLowerCase())
    if(existing?.archived)throw Error('该科目已归档，请先在科目管理中恢复。')
    if(existing)subjectId.value=existing.id
    else{
      const result=await api('/subjects',{generation:props.data.generation,title:c.subject,template:c.template})
      subjectId.value=result.id
    }
    c.subject_id=subjectId.value
  }
  const {revision,subject_id,archived,...course}=c
  const result=await api('/courses',{generation:props.data.generation,course,subject_id,expected_revision:revision,archived})
  c.revision=result.revision;saved.value=JSON.stringify(c)
  busy.value=false
  emit('saved',result.id)
}
defineExpose({dirty})
</script>
<template>
  <CourseFromLibrary v-if="collecting" ref="collector" :banks="banks" @apply="fromLibrary" @back="backFromLibrary" @library="emit('library')"/>
  <section v-else class="compose">
    <div class="ui tree">
      <header class="row between"><b>课程大纲</b><small>{{model.units.length}} 单元 · {{lessons(model).length}} 节</small>
        <button class="compact" title="添加单元" aria-label="添加单元" @click="appendUnit"><Plus/></button>
      </header>
      <div class="tree-list">
        <section v-for="(u,i) in model.units" :key="u.id" @dragover.prevent @drop.prevent.stop="drop(i)">
          <button class="plain u" :class="{current:unitIndex===i}" draggable="true" @dragstart="drag($event,i)" @dragend="dragging=undefined" @click="toggle(i)">
            <ChevronRight v-if="collapsed.includes(u.id)"/><ChevronDown v-else/>
            <span class="clip">第 {{i+1}} 单元　{{u.title||'未命名'}}</span>
          </button>
          <div v-if="!collapsed.includes(u.id)" class="sub">
            <button v-for="(v,j) in u.lessons" :key="v.id" class="plain" :class="{active:lesson?.id===v.id}" :title="v.title"
              draggable="true" @dragstart.stop="drag($event,i,j)" @dragend="dragging=undefined" @dragover.prevent @drop.prevent.stop="drop(i,j)" @click="focus(i,j)">
              <GripVertical/><span class="clip grow">{{i+1}}.{{j+1}}　{{v.title||'未命名小节'}}</span><small>{{v.minutes}} 分</small>
            </button>
            <button class="link" @click="appendLesson(i)"><Plus/>添加小节</button>
          </div>
        </section>
      </div>
      <button class="add-unit" @click="appendUnit"><Plus/>新建单元</button>
    </div>
    <div class="ui form-area">
      <header class="row">
        <span class="grow clip">{{selection.label}}</span>
        <button :disabled="busy" @click="collecting=true">从资料添加</button>
        <button v-if="lesson" @click="preview=!preview"><BookOpen/>{{preview?'返回编辑':'预览'}}</button>
        <button class="primary" :disabled="busy" @click="run(commit)"><Save/>保存课程</button>
        <button class="compact" aria-label="关闭编辑器" @click="emit('back')"><X/></button>
      </header>
      <div class="error-text error" role="alert" v-if="error">{{error}}</div>
      <div class="stack fields" ref="scroll">
        <template v-if="!preview">
          <div class="pair">
            <label v-if="newSubject">科目名称<input v-model.trim="model.subject" placeholder="例如，英语" maxlength="250" aria-label="科目名称"/></label>
            <label v-else>所属科目<select v-model="subjectId" @change="group"><option v-for="s in available" :key="s.id" :value="s.id">{{s.title}}</option><option value="">新建科目…</option></select></label>
            <label>学习模板<select aria-label="学习模板" v-model="model.template"><option v-for="(v,k) in templates" :key="k" :value="k">{{v}}</option></select></label>
          </div>
          <button v-if="newSubject&&available.length" class="link left" @click="subjectId=available[0].id;group()">改用已有科目</button>
          <label>课程名称<input v-model.trim="model.title" maxlength="250" placeholder="为这门课命名" aria-label="课程名称"/></label>
          <div class="pair">
            <label>阶段（可选）<input v-model.trim="unit.stage" placeholder="相邻同名阶段合并显示"/></label>
            <label>单元名称<input v-model.trim="unit.title" aria-label="单元名称" maxlength="250"/></label>
          </div>
          <div class="row wrap extra">
            <button class="plain" :disabled="unitIndex===0" @click="reorder(unitIndex,unitIndex-1)"><ArrowUp/>上移单元</button>
            <button class="plain" :disabled="unitIndex===model.units.length-1" @click="reorder(unitIndex,unitIndex+1)"><ArrowDown/>下移单元</button>
            <button class="plain" :disabled="model.units.length<2" @click="pendingRemoval={kind:'unit',id:unit.id}">移出单元</button>
          </div>
          <hr class="rule"/>
          <template v-if="lesson">
            <div class="pair title-row">
              <label>小节标题<input aria-label="小节标题" maxlength="250" placeholder="本节要解决什么问题？" v-model.trim="lesson.title"/></label>
              <label>预计时长（分钟）<input type="number" min="1" max="1440" v-model.number="lesson.minutes"/></label>
            </div>
            <label>学习目标<textarea rows="2" v-model="lesson.goal" placeholder="学完这节课，可以独立做到什么？"/></label>
            <section class="stack">
              <div class="row wrap extra">
                <b class="grow">视频和资料</b><button class="link" @click="run(local)"><Paperclip/>本地文件</button>
                <button class="link" @click="newLink('video')"><Link/>链接</button>
                <button class="link" @click="newLink('text')"><FileText/>正文</button>
                <button class="link" :disabled="busy" @click="assign=true;run(library)"><BookOpen/>资料库</button>
              </div>
              <div v-for="(r,n) in lesson.resources" :key="r.id" class="row resource">
                <Play v-if="r.kind==='video'"/><FileText v-else/><span class="clip grow" :title="r.title">{{r.title}}</span>
                <button v-if="r.kind==='video'" :class="r.primary?'active':'plain'" @click="setPrimary(r)">{{r.primary?'主课':'设为主课'}}</button>
                <label v-if="r.kind==='pdf'" class="page">建议页<input type="number" v-model.number="r.page" min="1"/></label>
                <button class="compact" aria-label="取消关联" @click="detach(n)"><X/></button>
              </div>
            </section>
            <section class="stack">
              <div class="row extra"><b class="grow">随堂练习</b><button v-if="banks.length" class="link" @click="run(()=>pickQuestions(banks[0].id))"><BookOpen/>从题库选题</button><button class="link" @click="selected=blankQuestion('course')"><Plus/>编写题目</button></div>
              <div class="row resource" v-for="(q,n) in lesson.questions" :key="q.id">
                <small>{{kinds[q.question_type]}}</small><span class="clip grow">{{q.title}}</span>
                <button class="plain" @click="selected=q">编辑</button>
                <button class="compact" aria-label="移出题目" @click="lesson.questions.splice(n,1)"><X/></button>
              </div>
              <div class="row resource" v-for="(id,n) in lesson.question_ids" :key="id">
                <small>题库</small><span class="clip grow">{{titles[id]||'已关联的第 '+(n+1)+' 道题'}}</span>
                <button class="compact" aria-label="解除题目关联" @click="lesson.question_ids.splice(n,1)"><X/></button>
              </div>
              <div class="row wrap" v-if="banks.length"><small>绑定题库</small>
                <label v-for="b in banks" :key="b.id" class="row"><input type="checkbox" :value="b.id" v-model="lesson.bank_ids"/>{{b.title}}（{{b.count}} 题）</label>
              </div>
              <small v-else>可直接编写随堂题。建好题库后，也可以在这里绑定整套题目。</small>
            </section>
            <details :open="!!lesson.guide">
              <summary>讲解与示例</summary>
              <div class="stack">
                <label>前置知识<input v-model="lesson.prerequisite"/></label>
                <label>本节讲解<textarea rows="5" v-model="lesson.guide"/></label>
                <label>例子或模拟工单<textarea v-model="lesson.example"/></label>
                <label>代码片段<textarea v-model="lesson.code" spellcheck="false" rows="5"/></label>
                <label>解题提示（每行一条）<textarea :value="lesson.hints.join('\n')" @input="lesson.hints=($event.target as HTMLTextAreaElement).value.split('\n')"/></label>
                <label>常见误解<input v-model="lesson.mistake"/></label>
              </div>
            </details>
            <label class="row"><input type="checkbox" v-model="lesson.lab"/>本节有动手实验</label>
            <label>任务步骤<textarea v-model="lesson.action" placeholder="每行写一步"/></label>
            <label v-if="lesson.lab">预期结果（留空时由自己核对）<input v-model="lesson.expected"/></label>
            <label>完成条件<textarea v-model="lesson.check"/></label>
            <div class="row extra wrap">
              <button class="plain" :disabled="lessonIndex===0" @click="reorder(unitIndex,unitIndex,lessonIndex,lessonIndex-1)"><ArrowUp/>上移小节</button>
              <button class="plain" :disabled="lessonIndex===unit.lessons.length-1" @click="reorder(unitIndex,unitIndex,lessonIndex,lessonIndex+1)"><ArrowDown/>下移小节</button>
              <button class="plain" @click="pendingRemoval={kind:'lesson',id:lesson.id}">移出小节</button>
            </div>
          </template>
          <button v-else @click="appendLesson(unitIndex)"><Plus/>添加第一节课</button>
        </template>
        <template v-else-if="lesson">
          <small>{{model.title}}　/　{{unit.title}}</small><h1>{{lesson.title}}</h1>
          <p class="explanation">{{lesson.goal}}</p>
          <div v-for="r in lesson.resources" :key="r.id" class="resource">{{r.title}}　<small>{{r.primary?'主课':r.author}}</small></div>
          <p class="explanation" v-for="t in [lesson.guide,lesson.example,lesson.code,lesson.action,lesson.check].filter(Boolean)" :key="t">{{t}}</p>
          <h3 v-if="lesson.questions.length">随堂练习</h3>
          <p class="explanation" v-for="q in lesson.questions" :key="q.id">{{q.title}}</p>
        </template>
      </div>
    </div>
    <div class="layer" v-if="addLink||selected||assign||pendingRemoval||bankChoice">
      <div v-if="selected" class="popup question">
        <QuestionEditor :question="selected" @save="addQuestion" @cancel="selected=undefined"/>
      </div>
      <section v-else-if="bankChoice" role="dialog" aria-label="从题库选题" class="ui popup stack bank-questions" @keydown.esc="bankChoice=''">
        <div class="row between"><h3>从题库选题</h3><button aria-label="关闭" class="compact" @click="bankChoice=''"><X/></button></div>
        <div class="row">
          <select aria-label="选择题库" :disabled="busy" :value="bankChoice" @change="run(()=>pickQuestions(($event.target as HTMLSelectElement).value))">
            <option v-for="bank in banks" :value="bank.id" :key="bank.id">{{bank.title}}</option>
          </select>
          <input aria-label="查找题目" placeholder="搜索题号、章节或题干" v-model="questionSearch"/>
        </div>
        <div class="bank-list">
          <small v-if="!filtered.length">{{bankQuestions.length?'没有匹配的题目':'这份题库还没有题目。'}}</small>
          <label v-for="q in filtered" :key="q.id" class="row">
            <input type="checkbox" :value="q.id" v-model="linked"/>
            <span><small>{{[q.number,q.chapter,kinds[q.question_type]].filter(Boolean).join('　')}}</small>{{q.title}}</span>
          </label>
        </div>
        <p v-if="error" class="error-text">{{error}}</p>
        <footer class="row"><small class="grow">已选 {{linked.length}} 道</small><button @click="bankChoice=''">取消</button><button :disabled="busy" class="primary" @click="linkSelected">确认选题</button></footer>
      </section>
      <section v-else-if="pendingRemoval" class="ui popup stack">
        <h3>从目录移出这个{{pendingRemoval.kind==='unit'?'单元及以下全部小节':'小节'}}？</h3>
        <p>保存课程后生效。已有学习记录和笔记会保留。</p>
        <div class="row"><button @click="pendingRemoval=undefined">取消</button><button class="primary" @click="remove">确认移出</button></div>
      </section>
      <form v-else-if="addLink" class="ui popup stack" @submit.prevent="run(confirmLink)">
        <h3>{{link.kind==='text'?'添加正文':'添加外部来源'}}</h3>
        <label>资料标题<input required v-model="link.title"/></label>
        <label v-if="link.kind==='text'">正文<textarea required rows="8" v-model="link.text"/></label>
        <template v-else>
          <label>类型<select v-model="link.kind"><option value="video">视频</option><option value="pdf">PDF 讲义</option><option value="article">文章</option></select></label>
          <label>原始链接<input required type="url" v-model.trim="link.url"/></label>
          <label>作者或机构<input v-model="link.author"/></label>
          <label>访问说明<input v-model="link.access" placeholder="例如，需在原站登录"/></label>
        </template>
        <span class="error-text" v-if="error">{{error}}</span>
        <div class="row"><button type="button" @click="addLink=false;error=''">取消</button><button class="primary">添加到本节</button></div>
      </form>
      <section v-else class="ui popup stack">
        <div class="row between"><h3>关联教材和资料</h3><button class="compact" aria-label="关闭" @click="assign=false"><X/></button></div>
        <div class="row"><input placeholder="按标题查找" v-model.trim="search" :disabled="busy" @keyup.enter="run(library)"/><button :disabled="busy" @click="run(library)">查找</button></div>
        <small v-if="busy" role="status">正在查找资料…</small>
        <p v-else-if="error" class="error-text" role="alert">{{error}}</p>
        <small v-else-if="!choices.length">没有匹配资料。也可以在本节中直接添加文件。</small>
        <template v-else>
          <button v-for="item in choices.slice(0,choiceLimit)" :key="item.id" class="plain" @click="append(item)">
            <small>{{item.kind==='video'?'视频':item.kind==='pdf'?'PDF':item.kind==='book'?'教材':'笔记'}}</small>{{item.title}}
          </button>
          <button v-if="choiceLimit<choices.length" class="link" @click="choiceLimit+=50">显示更多</button>
        </template>
      </section>
    </div>
  </section>
</template>
<style scoped>
.compose{display:flex;min-height:0;flex:1;position:relative}
.tree,.form-area{display:flex;flex-direction:column;min-width:0;min-height:0}
.tree{width:clamp(222px,22vw,330px);border-right:1px solid var(--ui-line)}
.tree-list{overflow:auto;padding:10px;flex:1}
.tree-list button.plain{width:100%;justify-content:flex-start;text-align:left;cursor:grab;padding:8px 6px;font-size:13px;gap:7px}
.tree-list .u.plain{font-weight:600;font-size:14px}
.tree-list .sub{padding-left:8px}.tree-list .sub .link{font-size:13px;margin-left:19px}
.tree-list .sub :is(svg,small){color:var(--ui-muted);font-size:12px;flex:none}
.tree-list .sub svg{width:14px}
.tree-list .sub .active :is(svg,small){color:inherit}
.tree-list section+section{margin-top:6px}
.add-unit{margin:10px}.tree header,.form-area header{height:53px;padding-inline:17px;border-bottom:1px solid var(--ui-line);flex:none}
.form-area{flex:1}
.form-area header button{padding-block:5px}
.fields{flex:1;overflow:auto;padding:24px clamp(17px,2.3vw,42px) 70px;gap:20px}
.fields>*{flex:none}
.pair{display:grid;gap:19px;grid-template-columns:repeat(2,minmax(0,1fr))}.title-row{grid-template-columns:minmax(0,1fr) 155px}
.left{align-self:flex-start}
.extra{gap:6px}.fields .extra button,.resource button{font-size:13px;padding:4px 6px}
.resource{padding:8px 10px;background:var(--ui-surface);border-radius:5px}
.resource label.page{display:flex;align-items:center;gap:6px;font-size:13px}.page input{width:72px;padding:4px 7px}
.fields summary{font-weight:600;cursor:pointer;margin-bottom:14px}
.form-area .error{padding:10px 18px;max-height:92px;overflow:auto}
.layer{position:absolute;inset:0;display:grid;place-items:center;background:#11182844;z-index:7}
.popup{max-height:91%;padding:24px;width:min(500px,90%);overflow:auto;background:var(--ui-page);border:1px solid var(--ui-line);border-radius:10px;box-shadow:0 20px 60px #0b17352e}
.popup.bank-questions{width:min(660px,90%);max-height:84%;overflow:hidden}
.bank-questions select,.bank-questions .row>input:not([type=checkbox]){flex:1;min-width:0}
.bank-list{overflow:auto;min-height:60px;line-height:1.65}
.bank-list label.row{display:flex;cursor:pointer;align-items:flex-start;padding:12px 4px;border-bottom:1px solid var(--ui-line)}
.bank-list input{margin-top:4px;flex:none}.bank-list small{display:block;margin-bottom:4px}
.popup.question{width:min(760px,90%)}
@media(max-width:850px){.pair{grid-template-columns:1fr}.tree{width:192px}.tree header small{display:none}}
</style>
