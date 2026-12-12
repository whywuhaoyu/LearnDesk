import type {InjectionKey} from 'vue'

/** 原书回跳沿用应用导航及离开当前页面时的保存流程。 */
export const bookSourceNavigationKey: InjectionKey<(id:string,page:number,offset:number|null)=>Promise<void>> = Symbol('book-source-navigation')
