/** 书架标记和阅读排版属于当前学习库。恢复备份后只使用该库的值。 */
import {api} from './api'

type PreferenceKey='learndesk.shelf.markers'|'learndesk.reading.display'|'learndesk.reading.layouts'
let generation=''
let items: Record<string, unknown>={}
let flushTimer: ReturnType<typeof setTimeout> | undefined
let saving: Promise<void> | undefined
let notify:(text:string)=>void
const pending=new Map<PreferenceKey, unknown>()

export async function hydratePreferencesFromDatabase(current:string, onError:(text:string)=>void) {
  const data=await api<{generation:string;items:Record<string,unknown>}>('/preferences')
  if(!current||data.generation!==current)throw Error('学习库已切换，请重新加载。')
  generation=current
  items=data.items
  notify=onError
}

export function readPreference(key:PreferenceKey){
  return items[key]
}

export function syncPreference(key:PreferenceKey,value:unknown) {
  if(!generation)throw Error('学习库尚未就绪，无法保存偏好。')
  // 复制 Vue 响应式对象，避免发送时带入下一次编辑。
  const snapshot=JSON.parse(JSON.stringify(value))
  items[key]=snapshot
  pending.set(key,snapshot)
  clearTimeout(flushTimer)
  flushTimer=setTimeout(()=>{
    void flushPreferences().catch(()=>notify('书架或阅读设置未保存，请检查本机服务后重试。'))
  },400)
}

/** 备份、恢复和退出前也等待正在写入的偏好。失败时保留待写项，不能误报成功。 */
export async function flushPreferences():Promise<void>{
  clearTimeout(flushTimer)
  while(pending.size){
    if(!saving){
      const batch=new Map(pending)
      saving=api('/preferences',{generation,items:Object.fromEntries(batch)}).then(()=>{
        for(const [key,value] of batch)if(pending.get(key)===value)pending.delete(key)
      }).finally(()=>{saving=undefined})
    }
    await saving
  }
}
