/** 固定三位投票人、三个候选项。每个人的排序必须是全排列，不执行用户资料中的代码。 */
export const rankings=['ABC','ACB','BAC','BCA','CAB','CBA'] as const
export const voters=['甲','乙','丙'] as const
export type Ranking=typeof rankings[number]
export type Ballots=[Ranking,Ranking,Ranking]
export type Candidate='A'|'B'|'C'
export type Outcome=Candidate|'cycle'
export const choices={A:'A 同时胜出',B:'B 同时胜出',C:'C 同时胜出',cycle:'形成循环多数'}
export const originalBallots=():Ballots=>['ABC','BCA','CAB']
export const rankingLabel=(value:Ranking)=>value.split('').join(' ＞ ')
const pairs:[Candidate,Candidate][]=[['A','B'],['B','C'],['C','A']]
export function compareVotes(ballots:Ballots){
  const comparisons=pairs.map(([a,b])=>{
    const forA:string[]=[],forB:string[]=[]
    ballots.forEach((ranking,i)=>(ranking.indexOf(a)<ranking.indexOf(b)?forA:forB).push(voters[i]))
    const winner=forA.length>forB.length?a:b
    return {a,b,forA,forB,winner,loser:winner===a?b:a,score:forA.length+' ∶ '+forB.length}
  })
  const winner=(['A','B','C'] as const).find(name=>comparisons.filter(pair=>pair.winner===name).length===2)
  const outcome:Outcome=winner||'cycle'
  const conclusion=winner?winner+' 分别战胜了另外两项，是两两比较中的多数胜者。':
    comparisons[0].winner==='A'?'A 胜 B，B 胜 C，C 又胜 A。没有一个选项能同时战胜另外两项。':
    'B 胜 A，A 胜 C，C 又胜 B。没有一个选项能同时战胜另外两项。'
  return {comparisons,outcome,conclusion}
}
export type Experiment={before:Ballots;voter:number;ranking:Ranking;prediction:Outcome|''}
export function runExperiment(test:Experiment){
  const after=[...test.before] as Ballots
  after[test.voter]=test.ranking
  const previous=compareVotes(test.before),result=compareVotes(after)
  const changed=result.comparisons.filter((row,i)=>row.winner!==previous.comparisons[i].winner)
  const explanation=changed.length?changed.map(({a,b,winner})=>a+' 和 '+b+' 的多数选择变为 '+winner).join('，')+'。':
    '有人的排序改变了，但三组比较的多数选择都未改变。'
  return {after,previous,result,explanation}
}
export function experimentExcerpt(test:Experiment){
  const {previous,result,explanation}=runExperiment(test)
  return [
    '教学演示 · 三人偏好与两两表决',
    '原排序　'+test.before.map((r,i)=>voters[i]+' '+rankingLabel(r)).join('，'),
    '原结果　'+previous.conclusion,
    '仅修改　'+voters[test.voter]+' 改为 '+rankingLabel(test.ranking),
    '改变前的预测　'+(test.prediction?choices[test.prediction]:'未作预测'),
    ...result.comparisons.map(row=>row.a+' 与 '+row.b+'　'+row.score+'，'+row.winner+' 胜'),
    '实际结果　'+result.conclusion,explanation
  ].join('\n')
}
export function readExperiment(mark?:string):Experiment|undefined{
  if(!mark)return
  try{
    const item=JSON.parse(mark)
    if(item?.version!==1||!Array.isArray(item.before)||item.before.length!==3||
      !item.before.every((v:unknown)=>rankings.some(r=>r===v))||!Number.isInteger(item.voter)||item.voter<0||item.voter>2||
      !rankings.includes(item.ranking)||item.before[item.voter]===item.ranking||
      !['','A','B','C','cycle'].includes(item.prediction))return
    return {before:item.before,voter:item.voter,ranking:item.ranking,prediction:item.prediction}
  }catch{return}
}
