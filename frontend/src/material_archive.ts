/** 当前应用会话中的资料确认清单；只明确失败的项目允许人工重试。
 * @author why
 */
import {reactive} from 'vue'
import {api,ApiError} from './api'
import type {MaterialItem} from './material_types'

export type ArchiveKind='document'|'note'|'video'
export type ArchiveStatus='waiting'|'saving'|'saved'|'failed'|'unknown'|'stale'
export interface ArchiveFile {
  key:string;path:string;name:string;title:string;kind:ArchiveKind;categoryId:string
  generation:string;status:ArchiveStatus;message:string;materialId:string
}
const pathKey=(path:string)=>path.replace(/\//g,'\\').toLocaleLowerCase()
const errorText=(error:unknown)=>error instanceof Error?error.message:String(error)

export function createMaterialArchive(save:(body:unknown)=>Promise<MaterialItem>=(body)=>api<MaterialItem>('/materials',body)){
  const state=reactive({files:[] as ArchiveFile[],running:false,stopping:false,current:0,error:''})
  let pending:Promise<void>|null=null
  function add(paths:string[],kind:ArchiveKind,categoryId:string,generation:string){
    if(state.running)throw new Error('请等待当前保存结束后再添加文件。')
    const known=new Set(state.files.map(row=>row.key)),unique=paths.filter(path=>{const key=pathKey(path);if(known.has(key))return false;known.add(key);return true})
    if(state.files.length+unique.length>50)throw new Error('每批最多 50 份文件，请先移出清单中的部分项目。')
    for(const path of unique){
      const name=path.split(/[\\/]/).pop()||path
      state.files.push({key:pathKey(path),path,name,title:name.replace(/\.[^.]+$/,''),kind,categoryId,generation,status:'waiting',message:'等待保存',materialId:''})
    }
    state.error='';return unique.length
  }
  function remove(key:string){if(state.running)return;state.files=state.files.filter(row=>row.key!==key)}
  function retry(row:ArchiveFile,generation:string){
    if(state.running||row.status!=='failed')return
    if(row.generation!==generation){row.status='stale';row.message='数据已恢复或切换，请移出此项后重新选择文件。';return}
    row.status='waiting';row.message='等待重新保存'
  }
  function invalidate(generation:string){
    for(const row of state.files)if(row.generation!==generation&&['waiting','failed'].includes(row.status)){
      row.status='stale';row.message='数据已恢复或切换，请移出此项后重新选择文件。'
    }
    if(state.running)state.stopping=true
  }
  function start(generation:string):Promise<void>{
    if(pending)return pending
    invalidate(generation)
    const waiting=state.files.filter(row=>row.status==='waiting')
    if(!waiting.length)return Promise.resolve()
    for(const row of waiting)if(!row.title.trim()){state.error='请为待保存文件填写名称。';return Promise.resolve()}
    state.running=true;state.stopping=false;state.error=''
    pending=(async()=>{
      for(const row of state.files){
        if(state.stopping)break
        if(row.status!=='waiting')continue
        state.current=state.files.indexOf(row)+1;row.status='saving';row.message=row.kind==='video'?'正在登记引用…':'正在保存副本…'
        try{
          const result=await save({generation:row.generation,kind:row.kind,title:row.title.trim(),category_id:row.categoryId||null,path:row.path})
          if(!result?.id)throw new ApiError('服务器没有返回完整的资料记录。',200,false)
          row.materialId=result.id;row.status='saved';row.message=row.kind==='video'?'引用已登记':'副本已保存'
        }catch(error){
          if(error instanceof ApiError&&error.responseComplete&&error.status!==null&&error.status>=400&&error.status<500){
            row.status=error.status===409?'stale':'failed';row.message=errorText(error)
            if(error.status===409)state.stopping=true
          }else{
            row.status='unknown';row.message='结果未确认：'+errorText(error)+' 请先查看学习资料，避免重复保存。'
            state.stopping=true
          }
        }
      }
    })().finally(()=>{state.running=false;state.stopping=false;pending=null})
    return pending
  }
  async function stop(){state.stopping=true;if(pending)await pending;else state.stopping=false}
  return {state,add,remove,retry,invalidate,start,stop}
}

// 清单随页面切换保留；关闭应用后重新选择，不承诺重启恢复。
export const materialArchive=createMaterialArchive()
