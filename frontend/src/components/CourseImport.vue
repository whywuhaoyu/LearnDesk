<script setup lang="ts">
import {computed,ref} from 'vue'
import {Check,FolderInput,RefreshCw} from 'lucide-vue-next'
import {api,pickFile} from '../api'
import type {DeskData} from '../course'

const props=defineProps<{data:DeskData}>()
const emit=defineEmits<{done:[id:string];back:[]}>()
type Status='added'|'changed'|'moved'|'removed'|'unchanged'
type Preview={
  id:string;title:string;subject:string;author:string;version:number;revision:number;subject_id?:string;
  fingerprint:string;existing:boolean;conflict:boolean;lessons:number;units:number;resources:number;questions:number
  items:{status:Status;title:string;section:[unit:string,index:number,n:number];id:string;resources:number;questions:number}[]
}
const labels={added:'新增',changed:'更新',moved:'调整位置',removed:'移出目录',unchanged:'未变'}
const path=ref(''),preview=ref<Preview>(),subject=ref(''),agreed=ref(false)
const filter=ref<Status|'all'>('all'),busy=ref(false),message=ref(''),error=ref('')
const items=computed(()=>preview.value?.items.filter(v=>filter.value==='all'||v.status===filter.value)||[])
const active=computed(()=>props.data.subjects.filter(s=>!s.archived))
async function run(work:()=>Promise<void>){
  if(busy.value)return
  error.value='';message.value='';busy.value=true
  try{await work()}catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{busy.value=false}
}
async function read(){
  preview.value=undefined;filter.value='all';agreed.value=false
  const data=await api<Preview>('/course-packages/preview',{generation:props.data.generation,path:path.value})
  subject.value=data.subject_id||active.value.find(s=>s.title===data.subject)?.id||''
  preview.value=data
}
async function choose(){
  const selected=await pickFile('course')
  if(!selected)return
  path.value=selected;await read()
}
async function commit(){
  const p=preview.value
  if(!p)return
  const r=await api('/course-packages/commit',{generation:props.data.generation,path:path.value,fingerprint:p.fingerprint,
    expected_revision:p.revision,subject_id:subject.value||null,replace_edited:agreed.value})
  if(!r.changed)message.value='这个版本已在本机保存，没有重复添加。'
  emit('done',r.id)
}
</script>
<template>
  <section class="ui pack-page">
    <div class="row wrap between">
      <h1>导入课程包{{preview?'预检':''}}</h1>
      <div class="row"><button @click="emit('back')">返回</button><button :disabled="busy" @click="run(choose)"><FolderInput/>选择课程包</button></div>
    </div>
    <div v-if="!preview" class="blank">
      <FolderInput/><h2>从一份 .learncourse 文件开始</h2>
      <p>预览章节、题目和附件的变化。确认后再写入课程，包中的示例代码只供阅读。</p>
      <div class="row wrap">
        <input aria-label="课程包路径" style="width:min(44vw,490px)" v-model.trim="path" placeholder="也可以粘贴本机课程包的完整路径" @keyup.enter="run(read)"/>
        <button class="primary" :disabled="busy||!path" @click="run(read)">预览内容</button>
      </div>
    </div>
    <template v-else>
      <div class="row wrap between">
        <section class="stack intro">
          <h3>{{preview.title}}　<small>v{{preview.version}}　{{preview.author}}</small></h3>
          <small>{{preview.units}} 个单元　{{preview.lessons}} 小节　{{preview.resources}} 份资料　{{preview.questions}} 道题</small>
        </section>
        <label>目标科目
          <select aria-label="目标科目" :disabled="preview.existing" v-model="subject">
            <option v-if="!preview.revision" value="">按包内科目导入 · {{preview.subject}}</option>
            <option v-for="s in active" :key="s.id" :value="s.id">{{s.title}}</option>
          </select>
        </label>
      </div>
      <div class="row wrap status">
        <button class="plain" :class="{active:filter==='all'}" @click="filter='all'">全部 {{preview.items.length}}</button>
        <button class="plain" v-for="(title,id) in labels" :key="id" :class="{active:filter===id}" @click="filter=id">{{title}} {{preview.items.filter(x=>x.status===id).length}}</button>
        <div class="grow"/><button class="link" :disabled="busy" @click="run(read)"><RefreshCw/>重新检查</button>
      </div>
      <div class="table-area">
        <table>
          <thead><tr><th>变化</th><th>单元与小节</th><th>内容</th><th>已有学习记录</th></tr></thead>
          <tbody><tr v-for="item in items" :key="item.id">
            <td :class="{accent:item.status==='added'||item.status==='changed'}">{{labels[item.status]}}</td>
            <td>{{item.section[1]}}.{{item.section[2]}}　{{item.title}}<br/><small>{{item.section[0]}}</small></td>
            <td>资料 {{item.resources}}　题目 {{item.questions}}</td>
            <td>{{item.status==='added'?'—':item.status==='removed'?'仍可在记录中查看':'保留'}}</td>
          </tr></tbody>
        </table>
      </div>
      <label v-if="preview.conflict" class="row"><input v-model="agreed" type="checkbox"/>这门课程已在本机修改，或导入的版本并不更新。我确认采用包内课程内容，保留自己的笔记和进度。</label>
      <div class="row wrap between">
        <small class="grow">{{preview.existing?'这一版已经导入过。不会添加副本或覆盖本机修改。':'已校验包内附件。外部网址只在你主动打开时访问。'}}</small>
        <button v-if="!preview.existing" class="primary" :disabled="busy||preview.conflict&&!agreed" @click="run(commit)"><Check/>确认导入</button>
        <button v-else @click="emit('done',preview.id)">查看课程</button>
      </div>
    </template>
    <p class="error-text" v-if="error" role="alert">{{error}}</p>
    <p class="accent" v-if="message">{{message}}</p>
  </section>
</template>
<style scoped>
.pack-page{flex:1;display:flex;flex-direction:column;min-height:0;padding:25px 32px;gap:18px;overflow:auto}
.intro{gap:3px}.table-area{flex:1;min-height:130px;overflow:auto}
.status{padding-top:12px;border-top:1px solid var(--ui-line)}
.pack-page .status button{font-size:13px;padding:5px 9px}
table{border-collapse:collapse;width:100%;font-size:14px}th,td{text-align:left;padding:11px 13px;border:0;border-bottom:1px solid var(--ui-line)}
th{position:sticky;top:0;background:var(--ui-surface);font-size:13px}
td:not(:nth-child(2)){white-space:nowrap}
.error-text{max-height:100px;overflow:auto;overflow-wrap:anywhere}
</style>
