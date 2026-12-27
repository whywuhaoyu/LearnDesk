/** 同一问题的草稿与显式操作串行提交。只有用户确认时才建立解释版本。 */
import {computed,onBeforeUnmount,reactive,ref,shallowRef,watch} from 'vue'
import {
  getInquiry,guardInquiryExit,inquiryError,inquiryGeneration,InquiryNotice,inquiryReady,inquirySaved,
  inquiryWriter,type InquiryDetail
} from './inquiry'

function draftOf(row?:InquiryDetail){
  return {draft:row?.draft||'',draftReason:row?.draftReason||'',draftUncertain:row?.draftUncertain||'',
    draftEvidenceIds:row?.draftEvidenceIds?.filter(id=>row.evidence.some(e=>e.id===id&&!e.removed))||[]}
}
function snapshot(row?:InquiryDetail){return JSON.stringify(draftOf(row))}
type Action={action:string;[key:string]:unknown}
type Completed=(row:InquiryDetail)=>void
export function editInquiry(id:string){
  const doc=shallowRef<InquiryDetail>(),latest=shallowRef<InquiryDetail>(),draft=reactive(draftOf())
  const loading=ref(false),acting=ref(false),loadError=ref(''),notice=ref('')
  const {run,settled,busy,error,unknown,conflict}=inquiryWriter()
  const dirty=computed(()=>!!doc.value&&JSON.stringify(draft)!==snapshot(doc.value))
  const readOnly=computed(()=>!!doc.value?.related.some(r=>r.relation==='mergedInto'))
  const frozen=computed(()=>readOnly.value||acting.value||unknown.value||conflict.value||!!latest.value)
  const message=computed(()=>error.value||loadError.value)
  const saved=computed(()=>error.value||loadError.value?'':busy.value?'保存中…':dirty.value?'有未保存的修改':notice.value)
  let timer:ReturnType<typeof setTimeout>|undefined,request:AbortController|undefined
  let saving:Promise<void>|undefined,complete:Completed|undefined
  let disposed=false
  function setRecord(row:InquiryDetail,reset:boolean){
    doc.value=row
    if(reset)Object.assign(draft,draftOf(row))
    latest.value=undefined;loadError.value='';error.value='';conflict.value=false
  }
  async function load(check=false){
    request?.abort();clearTimeout(timer)
    if(!inquiryReady.value){doc.value=undefined;return}
    loading.value=true;loadError.value=''
    const current=request=new AbortController()
    try{
      const row=await getInquiry(id,current.signal)
      if(current.signal.aborted)return
      if(check&&doc.value)latest.value=row
      else setRecord(row,true)
    }catch(e){if(!current.signal.aborted)loadError.value=inquiryError(e)}
    finally{if(!current.signal.aborted)loading.value=false}
  }
  function resolve(keep:boolean){
    if(!latest.value)return
    setRecord(latest.value,!keep)
    if(keep){
      const active=new Set(doc.value!.evidence.filter(e=>!e.removed).map(e=>e.id))
      draft.draftEvidenceIds=draft.draftEvidenceIds.filter(id=>active.has(id))
      if(dirty.value)void flush().catch(()=>{})
    }
    notice.value=keep?'已保留本页草稿，请核对其余操作。':'已载入本机记录'
  }
  watch([inquiryReady,inquiryGeneration],()=>{doc.value=undefined;void load()},{immediate:true})
  watch(inquirySaved,row=>{
    const old=doc.value
    if(!row||row.id!==id||!old||busy.value||acting.value||unknown.value||row.revision<=old.revision)return
    if(dirty.value&&snapshot(old)!==snapshot(row)){latest.value=row;return}
    setRecord(row,!dirty.value)
  })
  function changed(){
    clearTimeout(timer)
    // 写回回执会重建证据数组，只有内容真的改变时，才应清除上一步的成功提示。
    if(!dirty.value)return
    notice.value=''
    if(!frozen.value&&!disposed)timer=setTimeout(()=>{void flush().catch(()=>{})},450)
  }
  watch(draft,changed,{deep:true})
  async function send(command:Action,done:Completed){
    const row=doc.value
    if(!row)throw new InquiryNotice('请先重新读取问题。')
    complete=done
    const saved=await run({...command,id,revision:row.revision})
    complete=undefined
    if(!disposed)done(saved)
  }
  async function retry(){
    if(!unknown.value||busy.value)return
    const done=complete
    try{
      const row=await run()
      complete=undefined
      if(!disposed){
        done?.(row)
        if(dirty.value)changed()
      }
    }catch{/* 原请求保留，等待下一次核对 */}
  }
  async function saveDraft(){
    while(dirty.value&&!disposed){
      if(readOnly.value||unknown.value||conflict.value||latest.value)throw new InquiryNotice(error.value||'请先核对本机记录和本页草稿。')
      const submitted=JSON.stringify(draft)
      const revision=doc.value!.revision
      await send({action:'edit',...draft},row=>{
        // 回执丢失后，重试可能读到其他窗口已经修改过的更新版本。
        if(row.revision!==revision+1&&snapshot(row)!==submitted){latest.value=row;return}
        setRecord(row,false);notice.value='草稿已保存'
      })
    }
  }
  async function flush(){
    clearTimeout(timer)
    if(saving)await saving
    await settled()
    if(latest.value)throw new InquiryNotice('请先核对另一窗口的修改。')
    if(dirty.value&&!saving){
      saving=saveDraft().finally(()=>{saving=undefined})
      await saving
    }else if(saving)await saving
  }
  /** 详情的其他写操作必须使用刚刚确认的 revision，不能越过正在保存的草稿。 */
  async function apply(command:Action,done?:Completed){
    if(frozen.value||!doc.value)return false
    acting.value=true;notice.value=''
    try{
      await flush()
      await send(command,row=>{
        setRecord(row,true);notice.value=command.action==='explain'?'已保存新的解释版本':'已保存到本机'
        done?.(row)
      })
      return true
    }catch(e){
      if(!error.value)loadError.value=inquiryError(e)
      return false
    }finally{acting.value=false}
  }
  guardInquiryExit(flush)
  onBeforeUnmount(()=>{disposed=true;request?.abort();clearTimeout(timer)})
  return {doc,latest,draft,loading,acting,error,message,notice,dirty,saved,frozen,busy,readOnly,unknown,conflict,
    flush,apply,retry,load,resolve}
}
