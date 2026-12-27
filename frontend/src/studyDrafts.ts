import {onScopeDispose} from 'vue'

// 仅在外部切库时向仍打开的旧窗口提供未提交的学习文字。
// 不扫描表单，不读取模型配置、密码或参考答案，不写剪贴板和任何持久化存储。
export type StudyDraft={label:string;text:string}
const readers=new Set<()=>StudyDraft|undefined>()

export function protectDraft(label:string,read:()=>string[]|undefined){
  const entry=()=>{
    try{
      const lines=read()
      if(lines)return {label,text:lines.filter(Boolean).join('\n\n')}
    }catch{
      // 单个编辑器在切换时已卸载，也应继续锁定旧窗口并保留其他编辑器的文字。
      return {label,text:''}
    }
  }
  readers.add(entry)
  onScopeDispose(()=>readers.delete(entry))
}

export function pendingStudyDrafts(){
  return [...readers].map(read=>read()).filter((draft):draft is StudyDraft=>!!draft)
}
