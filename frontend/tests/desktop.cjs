const { chromium } = require('playwright-core')
const assert = require('node:assert/strict')

// 入口共用 scripts/demo.py 创建的隔离示例库。WebView2 验收可传已连接的 page。
function demoControls(page) {
  const button = name => page.getByRole('button', { name, exact: typeof name === 'string' }).first()
  const click = name => button(name).click()
  const field = name => page.getByLabel(name, { exact: true }).first()
  const ready = async () => {
    await page.waitForSelector('.nav-rail > .nav-link:not(:disabled)')
    // 从搜索打开的页面会回到同一结果。继续操作主导航前关掉搜索层。
    if (await page.locator('.knowledge-search').isVisible()) await click('关闭搜索')
  }
  const open = async title => {
    if (!await page.locator('.knowledge-search').isVisible()) {
      await ready()
      await click('全局搜索')
    }
    await field('搜索内容').fill(title)
    await page.locator('.search .list-row').filter({ hasText: title }).first().click()
  }
  return { button, click, field, ready, open }
}
async function lessonRecord(page, path) {
  return page.evaluate(async path => {
    const response = await fetch('/api/lessons/' + path)
    if (!response.ok) throw Error('读取示例小节失败')
    return (await response.json()).record
  }, path)
}
async function exerciseCourseContinuity(page) {
  const { click, field, ready, open } = demoControls(page)
  const title = '一句话说得通，证据在哪里？'
  const video = page.locator('.lecture video')
  const at = seconds => page.waitForFunction(seconds => {
    const movie = document.querySelector('.lecture video')
    return movie?.readyState >= 2 && !movie.seeking && Math.abs(movie.currentTime - seconds) < .4
  }, seconds)
  await open(title)
  await field('当前页码').waitFor()
  await page.locator('.pdf-text-layer span:visible').first().waitFor({ timeout: 25000 })
  const originalPage = Number(await field('当前页码').inputValue())
  const speed = field('视频倍速')
  const originalRate = await speed.inputValue()
  await speed.selectOption('1.5')
  assert.equal(await video.evaluate(v => v.playbackRate), 1.5)
  await video.evaluate(v => { v.pause(); v.currentTime = 28 })
  await at(28)
  await click('后退 10 秒')
  await at(18)
  await click('前进 10 秒')
  await at(28)
  const width = await page.locator('.lecture .canvas').evaluate(e => e.clientWidth)
  await click('收起侧栏')
  await page.waitForFunction(w => document.querySelector('.lecture .canvas').clientWidth > w, width)
  await page.keyboard.press('Escape')
  await field('当前页码').waitFor()
  await click(/^记时间点/)
  const editor = field('笔记内容')
  await editor.waitFor()
  // 点击记时间点、开始打字和保存是三个时刻，锚点始终属于第一次点击。
  await video.evaluate(v => { v.currentTime = 40 })
  await at(40)
  const text = '先对照两份独立记录，再补充判断。'
  await editor.fill(text)
  await click('退出课堂')
  await ready()
  const draft = await lessonRecord(page, 'open-evidence/evidence-02')
  assert.equal(draft.note_draft, text)
  assert.equal(draft.note_draft_anchor.seconds, 28)
  assert.equal(draft.note_draft_anchor.page, originalPage)
  await open(title)
  await editor.waitFor()
  assert.equal(await editor.inputValue(), text)
  assert.equal(await speed.inputValue(), '1.5')
  await speed.selectOption(originalRate)
  await at(40)
  await editor.press('Control+Enter')
  const stamp = page.locator('.journal .stamp').filter({ hasText: '00:28' }).first()
  await stamp.waitFor()
  const saved = await lessonRecord(page, 'open-evidence/evidence-02')
  assert.equal(saved.note_draft, '')
  assert.equal(saved.notes.find(n => n.id === draft.note_draft_anchor.id)?.body, text)
  await stamp.click()
  await at(28)
  await field('当前页码').waitFor()
  assert.equal(Number(await field('当前页码').inputValue()), originalPage)
  await click('返回原处')
  await editor.waitFor()
  await at(40)
  const returned = await lessonRecord(page, 'open-evidence/evidence-02')
  assert.equal(returned.positions[returned.source], 40)
  assert.equal(returned.tab, 'notes')
  assert.equal(returned.notes[0].seconds, 28)
  await click('目录')
  await field('查找课程章节').fill('六条生活消息')
  await page.locator('.drawer .chapter button').filter({ hasText: '六条生活消息' }).click()
  // 既有课程包为纯文本，新版示例为 Markdown。两种正文都从真实选段浮层操作。
  const body = page.locator('.reading-first .canvas :is(.handout-article p, .study-text p.explanation)').first()
  await body.waitFor()
  const excerpt = await body.evaluate(paragraph => {
    const selection = window.getSelection()
    const range = document.createRange()
    range.setStart(paragraph.firstChild, 0)
    range.setEnd(paragraph.firstChild, 8)
    selection.removeAllRanges()
    selection.addRange(range)
    paragraph.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }))
    return range.toString()
  })
  await page.locator('.text-menu').getByRole('button', { name: '做笔记', exact: true }).click()
  await editor.waitFor()
  assert(await body.isVisible())
  const quote = await editor.inputValue()
  assert(quote.includes(excerpt))
  assert.match(quote, /课堂手记(?: · 单一规则的边界)? · 原文位置/)
  assert.doesNotMatch(quote, /第 \d+ 页/)
  await click('保存笔记')
  await page.locator('.journal .stamp').filter({ hasText: '原文位置' }).first().waitFor()
  await click('退出课堂')
  await ready()
}

// 独立示例流程，验证跳页和保存时序，不改正式课程内容或启动第二个服务。
async function exerciseClassroomRecovery(page) {
  const { click, open, field, button, ready } = demoControls(page)
  const path = 'open-evidence/evidence-02'
  const title = '一句话说得通，证据在哪里？'
  const read = () => lessonRecord(page, path)
  const rendered = n => page.waitForFunction(n =>
    document.querySelector('[aria-label="当前页码"]')?.value === String(n) &&
    document.querySelector('[aria-label="保存当前页书签"]')?.disabled === false &&
    document.querySelector('.pdf-paper canvas')?.getAttribute('aria-label') === '原文第 ' + n + ' 页', n,
    { timeout: 25000 })
  await open(title)
  await click('讲义')
  await page.locator('.pdf-text-layer span:visible').first().waitFor({ timeout: 25000 })
  const before = await read()
  const pageNumber = field('当前页码')
  await pageNumber.fill('23')
  await pageNumber.press('Enter')
  await rendered(23)
  await click('建议 18 页')
  await rendered(18)
  const preview = await read()
  assert.equal(preview.pages[preview.handout], 23)
  assert.deepEqual(preview.bookmarks, before.bookmarks)
  await click('退出课堂')
  await ready()
  await open(title)
  await rendered(23)
  await click('笔记')
  const editor = field('笔记内容')
  const notesUrl = '**/api/lessons/notes'
  const text = '响应中断后，核对原笔记位置。'
  await editor.fill(text)
  let firstId, committed
  await page.route(notesUrl, async route => {
    firstId = route.request().postDataJSON().id
    const response = await route.fetch()
    committed = response.ok()
    await route.fulfill({ status: 200, contentType: 'application/json', body: '{"revision":' })
  }, { times: 1 })
  await click('保存笔记')
  await page.locator('.journal .sheet-note').filter({ hasText: text }).first().waitFor()
  assert(committed)
  assert.equal(await editor.inputValue(), '')
  const saved = await read()
  const matches = saved.notes.filter(n => n.id === firstId)
  assert.equal(matches.length, 1)
  assert.equal(matches[0].body, text)
  assert.equal(matches[0].page, 23)
  assert.equal(matches[0].handout_id_key, saved.handout)
  // 同一 ID 收到不同正文时，不能把冲突当作保存成功，也不能提前清空当前输入。
  const mine = '留在当前窗口的文字。', other = '来自另一个窗口的文字。'
  await editor.fill(mine)
  let conflictId
  await page.route(notesUrl, async route => {
    const payload = route.request().postDataJSON()
    conflictId = payload.id
    await route.fetch({ postData: { ...payload, body: other } })
    await route.continue()
  }, { times: 1 })
  await click('保存笔记')
  await button('重新载入本节').waitFor()
  assert.equal(await editor.inputValue(), mine)
  assert.equal(await editor.isEditable(), false)
  assert.equal((await read()).notes.find(n => n.id === conflictId)?.body, other)
  await click('重新载入本节')
  await field('重新载入前的文字').waitFor()
  assert.equal(await field('重新载入前的文字').inputValue(), mine)
  await page.locator('.journal .sheet-note').filter({ hasText: other }).first().waitFor()
  await click('退出课堂')
  await ready()
  const reopened = await read()
  assert.equal(reopened.notes.find(n => n.id === conflictId)?.body, other)
  assert.equal(reopened.note_draft, '')
}

// 只模拟旧窗口被切库保护拒绝的结果，剪贴板替身不会接触用户的系统剪贴板。
async function exerciseStaleClassroom(page) {
  const { open, click, field } = demoControls(page)
  const pending = page.getByRole('dialog', { name: '核对课堂草稿' })
  const reject = async url => page.route('**/api/' + url, route => route.fulfill({
    status: 400, json: { detail: '数据已恢复或重新载入，请刷新当前页面后再操作' },
  }), { times: 1 })
  async function check(expected) {
    await click('核对草稿并重新载入')
    const backup = field('课堂草稿副本')
    const value = await backup.inputValue()
    for (const item of expected) assert(value.includes(item))
    await pending.getByRole('button', { name: '返回课堂' }).click()
    await click('核对草稿并重新载入')
    assert.equal(await backup.inputValue(), value)
    await page.evaluate(() => {
      Object.defineProperty(navigator, 'clipboard', { configurable: true, value: {
        writeText: () => new Promise(resolve => { window.finishCopy = resolve }),
      } })
    })
    await click('复制全部并重新载入')
    await page.waitForFunction(() => typeof window.finishCopy === 'function')
    await page.keyboard.press('Escape')
    await pending.waitFor({ state: 'hidden' })
    await page.evaluate(() => { window.finishCopy(); delete window.finishCopy })
    await click('核对草稿并重新载入')
    assert.equal(await backup.inputValue(), value)
    await page.evaluate(() => {
      let failed = false
      Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: async text => {
        if (!failed) { failed = true; throw new Error('复制失败') }
        sessionStorage.setItem('classroom-copy-test', text)
      } } })
    })
    await click('复制全部并重新载入')
    await pending.getByRole('alert').waitFor()
    assert.equal(await backup.inputValue(), value)
    await click('复制全部并重新载入')
    await page.locator('.daily-banner').waitFor()
    assert.equal(await page.evaluate(() => {
      const text = sessionStorage.getItem('classroom-copy-test')
      sessionStorage.removeItem('classroom-copy-test')
      return text
    }), value)
  }
  await open('一句话说得通，证据在哪里？')
  await click('笔记')
  const idea = '同一次观察还要排除其他解释。'
  await field('笔记内容').fill(idea)
  await click('练习')
  const input = field('你的回答')
  await input.or(page.getByRole('button', { name: '再答一次', exact: true })).first().waitFor()
  if (!await input.isVisible()) await click('再答一次')
  await reject('lesson-practice')
  const answer = '我还没有确认电源是否接通。'
  await input.fill(answer)
  await check([idea, answer])
  await open('从响应找出缺失的参数')
  const result = 'batchId', reflection = '字段大小写需要与文档一致。'
  await field('实验结果').fill(result)
  await field('个人复盘').fill(reflection)
  await reject('labs')
  await click('保存复盘')
  await check([result, reflection])
}

async function exerciseCoursePractice(page) {
  const { click, field, ready, open } = demoControls(page)
  await open('从响应找出缺失的参数')
  const result = field('实验结果')
  const checked = page.getByRole('checkbox', { name: /我已核对实际结果/ })
  await result.waitFor()
  await page.getByText(/不会运行代码或请求接口/).waitFor()
  await result.fill('batchID')
  await click('核对预期')
  await page.getByText(/字段名与工单不符/).waitFor()
  assert.equal(await checked.count(), 0)
  await result.fill('batchId')
  await click('核对预期')
  await checked.waitFor()
  assert.equal(await checked.isChecked(), false)
  await checked.check()
  await result.fill('batchID')
  assert.equal(await checked.count(), 0)
  await result.fill('batchId')
  await click('核对预期')
  assert.equal(await checked.isChecked(), false)
  await checked.check()
  const reflection = '请求缺少批次。补齐后还应检查权限和重复登记。'
  await page.getByLabel('个人复盘').fill(reflection)
  await click('保存复盘')
  await page.getByText('已保存 · 本人核对', { exact: true }).waitFor()
  const saved = await lessonRecord(page, 'open-java/java-03')
  assert.equal(saved.lab.completed, true)
  assert.equal(saved.lab.reflection, reflection)
  assert.equal(saved.done, false)
  await click('课堂')
  await click('退出课堂')
  await ready()
}

// 接在 exerciseCoursePractice 之后运行。课程变更仅替换一次读取结果，原课程保持不变。
async function exerciseClassroomUpdates(page) {
  const { click, open, field, button, ready } = demoControls(page)
  const course = 'open-evidence/evidence-04'
  await open('亲手抓住一次误判')
  await click('开始随堂练习')
  const answer = '需要区分取消、重订各自指向的订单。'
  await field('你的回答').fill(answer)
  await click('提交答案')
  await click('基本懂')
  await page.locator('.answer-context').filter({ hasText: '已自评' }).waitFor()
  const original = (await lessonRecord(page, course)).practice['recall-4']
  assert(original?.submitted && original.review)
  await click(/^回到原课/)
  await click('退出课堂')
  await ready()
  const review = async () => {
    await click('学习回顾')
    await click(/^待复习/)
    await page.locator('.history .detail .row').filter({ hasText: original.question.title })
      .getByRole('button', { name: '去复习' }).click()
  }
  await review()
  await page.getByText(/正在回看上次作答/).waitFor()
  await button('再答一次').waitFor()
  assert.equal(await page.getByText(answer, { exact: true }).count(), 1)
  assert.equal((await lessonRecord(page, course)).practice['recall-4'].id, original.id)
  await click(/^回到原课/)
  await click('退出课堂')
  await ready()
  await page.route('**/api/lessons/' + course, async route => {
    const response = await route.fetch()
    const data = await response.json()
    const replacement = { ...data.questions['recall-4'], id: 'replacement', title: '新题不能代替旧题' }
    data.questions = { replacement }
    data.lesson.questions = [replacement]
    await route.fulfill({ response, json: data })
  }, { times: 1 })
  await review()
  await page.getByText('该题已从小节移出', { exact: true }).waitFor()
  assert.equal(await page.getByText('新题不能代替旧题', { exact: true }).count(), 0)
  assert.equal(await button('提交答案').count(), 0)
  await click('回到课堂')
  await click('退出课堂')
  await ready()
  assert.equal((await lessonRecord(page, course)).practice['recall-4'].id, original.id)

  const java = 'open-java/java-03'
  const prior = (await lessonRecord(page, java)).lab
  assert(prior?.completed, '请先完成 exerciseCoursePractice 的示例实验')
  await page.route('**/api/lessons/' + java, async route => {
    const response = await route.fetch()
    const data = await response.json()
    data.lesson.expected = 'updatedBatchId'
    await route.fulfill({ response, json: data })
  }, { times: 1 })
  await open('从响应找出缺失的参数')
  await click('进入实验')
  const reflection = page.getByLabel('个人复盘')
  const update = '复盘文字暂存在当前窗口。'
  await reflection.fill(update)
  await click('保留原记录')
  await click('取消')
  assert.equal(await reflection.inputValue(), update)
  await click('保留原记录')
  await click('放弃修改，恢复原记录')
  assert.equal(await reflection.inputValue(), prior.reflection)
  await click('课堂')
  await click('退出课堂')
  await ready()
  assert.deepEqual((await lessonRecord(page, java)).lab, prior)
}

async function exerciseOralReview(page) {
  const { click, ready } = demoControls(page)
  await ready()
  await click('练习')
  await click('第 12 题')
  await page.locator('.paper-desk .question-bar').filter({ hasText: '第 12 题' }).waitFor()
  await page.getByLabel('我的答案', { exact: true }).fill('特征用于做出预测，标签是预测目标。')
  await click('提交答案')
  await click('本轮结果')
  await click('盲答待巩固题')
  await page.getByText('当前范围没有待巩固题，已保留原练习进度。', { exact: true }).waitFor()
  await click('回看本轮')
  assert.equal(await page.locator('.paper-desk .grid button').count(), 12)
  await click('错题复习')
  await page.getByRole('combobox', { name: '复习方式' }).click()
  await page.getByRole('option', { name: '口头回忆' }).click()
  await click('开始复习')
  const note = page.getByLabel('理解笔记（选填）')
  const text = '先解释适用条件，再找反例。'
  await note.fill(text)
  await click('下一题')
  // 宽屏通过常驻答题卡指示位置，底栏的题号只在窄屏显示。
  await page.locator('.assessment-position').filter({ hasText: /^2\s*\// }).waitFor({ state: 'attached' })
  assert.equal(await note.inputValue(), '')
  await click('上一题')
  await page.locator('.assessment-position').filter({ hasText: /^1\s*\// }).waitFor({ state: 'attached' })
  assert.equal(await note.inputValue(), text)
  await click('自由练习')
  await click('错题复习')
  await note.waitFor()
  assert.equal(await note.inputValue(), text)
  // 模拟同一示例轮次在另一个窗口先保存。两种选择均须核对真正持久化的内容。
  const draft = async next => page.evaluate(async next => {
    const boot = await (await fetch('/api/bootstrap')).json()
    const rounds = await (await fetch('/api/reviews/' + boot.selected_bank)).json()
    const active = rounds.find(row => row.status === 'active' && row.method === 'oral')
    const id = active.queue[active.index], item = active.items[id]
    if (!next) return item.note
    const response = await fetch('/api/reviews/' + active.id + '/draft', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ generation: boot.generation, question_id: id, answer: item.draft,
        expected_revision: item.revision, revision: item.revision + 1, note: next })
    })
    if (!response.ok) throw Error('复习示例写入失败 ' + response.status)
    return (await response.json()).note
  }, next)
  for (const keep of [false, true]) {
    const local = '本页想法，先列这道题的前提。' + Number(keep)
    const saved = '已存想法，先确认题目的边界。' + Number(keep)
    assert.equal(await draft(saved), saved)
    await note.fill(local)
    const conflict = page.locator('.review-prior-hint[role=alert]')
    await conflict.getByText(saved, { exact: false }).waitFor()
    assert.equal(await note.inputValue(), local)
    const action = keep ? '保存本页内容' : '采用已存内容'
    await conflict.getByRole('button', { name: action }).click()
    await page.locator('.window-layer .sheet-actions').getByRole('button', { name: action }).click()
    await conflict.waitFor({ state: 'hidden' })
    await page.getByRole('button', { name: '下一题', exact: true }).first().click()
    await page.locator('.assessment-position').filter({ hasText: /^2\s*\// }).waitFor({ state: 'attached' })
    await click('上一题')
    await page.locator('.assessment-position').filter({ hasText: /^1\s*\// }).waitFor({ state: 'attached' })
    assert.equal(await note.inputValue(), keep ? local : saved)
    assert.equal(await draft(), keep ? local : saved)
  }
  await page.getByRole('button', { name: '核对答案', exact: true }).first().waitFor()
  // 另一页先开始新轮次，旧页不能再把输入写进任何一个轮次。
  const original = await draft()
  await page.evaluate(async () => {
    const boot = await (await fetch('/api/bootstrap')).json()
    const rounds = await (await fetch('/api/reviews/' + boot.selected_bank)).json()
    const old = rounds.find(row => row.status === 'active')
    const r = await fetch('/api/reviews', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ generation: boot.generation, bank_id: boot.selected_bank,
        chapters: old.chapters, method: 'oral', scope: 'all', order: 'sequential' })
    })
    if (!r.ok) throw Error('创建并发复习轮次失败 ' + r.status)
  })
  const localNote = '旧页未保存的想法，先复制再离开。'
  await note.fill(localNote)
  const closed = page.locator('.review-prior-hint[role=alert]')
  await closed.getByText(/已结束或已另开新轮/).waitFor()
  assert.equal(await note.inputValue(), localNote)
  assert.equal(await closed.getByRole('button', { name: '保存本页内容' }).count(), 0)
  await click('放弃本页输入，查看历史')
  await page.locator('.window-layer .sheet-actions').getByRole('button', { name: '取消' }).click()
  assert.equal(await note.inputValue(), localNote)
  await click('放弃本页输入，查看历史')
  await page.locator('.window-layer .sheet-actions').getByRole('button', { name: '放弃本页输入' }).click()
  await page.locator('.live-bar').getByText('历史轮次').waitFor()
  assert.equal(await note.inputValue(), original)
  assert(await note.isDisabled())
  assert.equal(await draft(), '')
  await click('今天')
  await ready()
}

// 桌面验收框架显式传入隔离库和本轮目录。未核对路径、示例题库与当前服务前不写入。
async function exerciseExamRecovery(page, dataRoot, qaRoot) {
  const fs = require('node:fs')
  const path = require('node:path')
  assert(dataRoot && qaRoot && path.isAbsolute(dataRoot) && path.isAbsolute(qaRoot))
  assert.equal(path.basename(path.dirname(qaRoot)), 'qa')
  assert.match(path.basename(qaRoot), /^ld-\d{6}-[a-f0-9]{8}$/i)
  const relative = path.relative(qaRoot, dataRoot).split(path.sep)
  assert.deepEqual(relative, ['native', path.basename(path.dirname(dataRoot)), 'data'])
  assert(!['', '.', '..'].includes(relative[1]))
  for (const folder of [qaRoot, path.join(qaRoot, 'native'), path.dirname(dataRoot), dataRoot]) {
    const info = fs.lstatSync(folder)
    assert(info.isDirectory() && !info.isSymbolicLink())
    assert(fs.realpathSync.native(folder).toLowerCase() === path.resolve(folder).toLowerCase())
  }
  const { click, field, ready } = demoControls(page)
  await ready()
  const run = await page.evaluate(async expected => {
    if (!['127.0.0.1', 'localhost', '[::1]'].includes(location.hostname)) throw Error('考试检查仅限本机服务')
    const api = async (url, body) => {
      const result = await fetch('/api' + url, body ? {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
      } : undefined)
      if (!result.ok) throw Error('演示考试准备失败，接口响应 ' + result.status)
      return result.json()
    }
    const boot = await api('/bootstrap')
    if (boot.data_root.toLowerCase() !== expected.toLowerCase()) throw Error('尚未连接本轮隔离数据目录')
    const bank = boot.banks.find(b => b.id === boot.selected_bank)
    if (bank?.title !== '人工智能基础 · 单元练习' || bank.count !== 12) throw Error('未找到初始示例题库')
    const exams = await api('/exams?bank_id=' + encodeURIComponent(bank.id))
    if (exams.active_id || exams.rounds.some(r => r.status === 'prepared')) throw Error('演示库有未完成考试，已保留')
    const generation = boot.generation
    const chapter = '演示检查 · 案例小问'
    const question = await api('/questions', { generation, question: {
      bank_id: bank.id, chapter, question_type: 'case_analysis', title: '如何核对判断依据？',
      material: '只看到屏幕不亮，有人判断电池损坏。', reference: '区分已观察到的现象和需要验证的原因。',
      parts: [{ id: 'a', title: '观察到了什么？', reference: '屏幕不亮。' },
        { id: 'b', title: '能直接判断原因吗？', reference: '不能，原因仍需另行验证。' }],
    } })
    const paper = await api('/exams', { generation, request_id: crypto.randomUUID(), config: {
      bank_id: bank.id, question_types: ['case_analysis'], chapters: [chapter], count: 1, timing: { multiplier: 4 },
    } })
    if (paper.queue.length !== 1 || paper.queue[0] !== question.id) throw Error('试卷与演示题不一致')
    return { exam: paper.id, question: question.id }
  }, path.resolve(dataRoot))
  await page.reload()
  await ready()
  await click('练习')
  await click('模拟考试')
  await click('开始考试')
  const first = field('问题 1 的答案'), second = field('问题 2 的答案')
  await first.pressSequentially('屏幕不亮')
  await click('标记待检查')
  const partial = page.locator('.live-grid .pending.flagged[aria-label*="还差 1 个小问"]')
  await partial.waitFor({ state: 'attached' })
  await click('交卷')
  const dialog = page.getByRole('dialog')
  await dialog.getByText(/1 道案例还差 1 个小问/).waitFor()
  await dialog.getByRole('button', { name: '取消' }).click()
  await click('今天')
  await page.getByRole('button', { name: '返回考试', exact: true }).first().waitFor()
  await page.reload()
  await ready()
  await click('返回考试')
  await first.waitFor()
  assert.equal(await first.inputValue(), '屏幕不亮')
  assert.equal(await second.inputValue(), '')
  await partial.waitFor({ state: 'attached' })
  await second.pressSequentially('原因需要验证')
  await page.locator('.live-grid button.answered.flagged').waitFor({ state: 'attached' })
  await click('交卷')
  await dialog.getByText(/标记待检查 1 道/).waitFor()
  assert.doesNotMatch(await dialog.innerText(), /还差/)
  await dialog.getByRole('button', { name: '交卷', exact: true }).click()
  await page.locator('.exam-report-groups').getByText(/未答小问 0 个/).waitFor()
  const saved = await page.evaluate(async id => (await fetch('/api/exams/' + id)).json(), run.exam)
  assert.equal(saved.status, 'submitted')
  assert.deepEqual(saved.items[run.question].answer.parts, { a: '屏幕不亮', b: '原因需要验证' })
  assert.equal(saved.items[run.question].flagged, true)
  await click('今天')
  await ready()
}

// 只替代系统文件选择框，目录设置的读取和保存仍走真实接口。
async function exerciseSourceConsent(page) {
  const { click, ready } = demoControls(page)
  await ready()
  await page.locator('.nav-rail').getByRole('button', { name: '每日阅读', exact: true }).click()
  const daily = page.locator('.daily-shelf')
  await daily.locator('.shelf-actions').waitFor({state:'attached'})
  if (!await daily.getByRole('button', { name: '目录与反馈' }).isVisible()) await click('筛选')
  await click('目录与反馈')
  const form = page.locator('.daily-shelf .settings')
  const input = form.locator('input.grow'), consent = form.getByRole('checkbox')
  const source = await input.inputValue()
  assert(source)
  assert.equal(await consent.isChecked(), false)
  await page.evaluate(source => {
    const original = Object.getOwnPropertyDescriptor(window, '__TAURI__')
    const api = window.__TAURI__
    const files = [source + '-other', source]
    Object.defineProperty(window, '__TAURI__', { configurable: true, value: { ...api, core: {
      ...api?.core, invoke: (cmd, args) => cmd === 'pick_file' && args?.kind === 'daily'
        ? Promise.resolve(files.shift() + '/00-每日阅读.md') : api.core.invoke(cmd, args),
    } } })
    window.restoreFileChooser = () => {
      if (original) Object.defineProperty(window, '__TAURI__', original)
      else delete window.__TAURI__
      delete window.restoreFileChooser
    }
  }, source)
  try {
    await click('选择 00-每日阅读.md')
    assert.equal(await input.inputValue(), source + '-other')
    await consent.check()
    await click('选择 00-每日阅读.md')
    assert.equal(await input.inputValue(), source)
    assert.equal(await consent.isChecked(), false)
    await click('保存设置')
    await form.waitFor({ state: 'hidden' })
    assert.equal(await page.evaluate(async () => (await (await fetch('/api/daily')).json()).feedback), false)
  } finally { await page.evaluate(() => window.restoreFileChooser()) }
}

// 回执丢失后，继续输入和恢复原文都要先核实上一笔。不能覆盖其他修订。
async function exerciseMaterialRecovery(page) {
  const { click, open } = demoControls(page)
  const item = await page.evaluate(async () => {
    const { generation } = await (await fetch('/api/bootstrap')).json()
    const response = await fetch('/api/materials', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ generation, title: '回执核对用笔记', kind: 'note', format: 'text', body: '旧稿' }) })
    if (!response.ok) throw Error('未能创建隔离笔记')
    return response.json()
  })
  await open(item.title)
  const editor = page.locator('#material-note-body')
  assert.equal(await editor.inputValue(), '旧稿')
  const address = '/api/materials/' + item.id + '/note'
  const read = () => page.evaluate(async path => (await fetch(path)).json(), address)
  const initial = await read()
  let revision = initial.revision
  for (const [intermediate, final] of [['初稿', '新稿'], ['修订中', '新稿'], ['定稿', '定稿']]) {
    await page.route('**' + address, async route => {
      assert.equal(route.request().method(), 'POST')
      assert.equal((await route.fetch()).status(), 200)
      await route.abort('failed')
    }, { times: 1 })
    await editor.fill(intermediate)
    await page.locator('.materials-note-toolbar .materials-failed').waitFor()
    if (intermediate !== final) await editor.fill(final)
    await page.locator('.materials-note-toolbar button').click()
    await page.locator('.materials-note-toolbar [role="status"]').filter({ hasText: '已保存' }).waitFor()
    const saved = await read()
    revision += intermediate === final ? 1 : 2
    assert.equal(saved.body, final)
    assert.equal(saved.revision, revision)
  }
  await click('今天')
}

async function exerciseDaily(page) {
  const { click, field, ready } = demoControls(page)
  await ready()
  await click('今天')
  const headline = page.locator('.daily-banner .headline')
  await headline.waitFor()
  assert.equal(await headline.innerText(), '一段台阶')
  await click('5 分钟')
  await page.locator('.short-study h1').filter({ hasText: /一段台阶|读完本期文章/ }).waitFor()
  await click('开始这一项')
  await click('还拿不准')
  await click('随手记与摘录')
  const memo = '复习时再用车站和区间举例。'
  await page.locator('#daily-memo').fill(memo)
  await click('关闭面板')
  await click('读完，去做三道题')
  const choices = page.locator('.daily-choice input')
  await choices.first().check()
  await click('提交本题')
  await page.locator('.solution').filter({ hasText: '这一题的解析' }).waitFor()
  await click('下一题')
  const answer = page.locator('.daily-question > input')
  await answer.fill('5')
  await click('提交本题')
  await page.locator('.try-again').waitFor()
  assert.equal(await page.locator('.solution').count(), 0)
  await click('给点提示')
  await click('再给一步')
  await answer.fill('4')
  await click('提交复答')
  await page.locator('.solution').filter({ hasText: '这一题的解析' }).waitFor()
  await click('下一题')
  await click('暂时不会')
  await click('查看本题解析')
  await choices.nth(1).check()
  await click('看解析后再答')
  await click('回看本次表现')
  await click('试着回忆')
  await click('独立想起')
  await click('往期与记录')
  await field('搜索每日阅读').fill('车站和区间')
  await page.locator('.daily-shelf .entry[data-id="001"]').waitFor()
  await click('个人认知档案')
  await field('按学习证据查看').selectOption('transfer')
  const evidence = page.locator('.profile-body .evidence button')
  await evidence.nth(2).waitFor()
  assert.match(await evidence.nth(0).innerText(), /独立答对/)
  assert.match(await evidence.nth(1).innerText(), /独立首答有误.*2 级提示.*提示后答对/)
  assert.match(await evidence.nth(2).innerText(), /解析后答对/)
  await evidence.nth(1).click()
  await answer.waitFor()
  assert.equal(await answer.inputValue(), '4')
  const saved = await page.evaluate(async () => (await (await fetch('/api/daily?history=true')).json()).items[0])
  assert(saved.read && saved.done && saved.note === memo)
  assert.equal(saved.review.count, 1)
  assert.deepEqual(saved.evidence.map(q => q.attempts), [1, 2, 1])
}

async function test() {
  const origin = process.argv[2]
  assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/)
  const browser = await chromium.launch({ channel: 'msedge', headless: true })
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 720 }, locale: 'zh-CN' })
    const problems = []
    page.setDefaultTimeout(10000)
    page.on('pageerror', error => problems.push(error.message))
    await page.route('**/*', route => {
      const url = new URL(route.request().url())
      if (url.origin === origin || ['data:', 'blob:'].includes(url.protocol)) return route.continue()
      problems.push('出现意外外部请求')
      return route.abort()
    })
    const { button, click, field, ready } = demoControls(page)
    const handout = async () => {
      try {
        await page.waitForFunction(() => {
          const layer = document.querySelector('.pdf-text-layer')
          const canvas = document.querySelector('.pdf-paper canvas')
          return layer && layer.getClientRects().length && layer.innerText.trim().length > 20 &&
            canvas && canvas.width > 0 && canvas.height > 0
        }, undefined, { timeout: 25000 })
        await page.locator('.pdf-text-layer span:visible').first().waitFor()
      } catch (error) {
        const state = await page.evaluate(() => ({
          mode: document.querySelector('select[aria-label="本节资料"]')?.selectedOptions[0]?.text,
          page: document.querySelector('[aria-label="当前页码"]')?.value,
          characters: document.querySelector('.pdf-text-layer')?.innerText.length,
          messages: [...document.querySelectorAll('.pdf-placeholder, .pdf-hint, .pdf-no-text, [role=alert]')]
            .map(el => el.innerText?.slice(0, 220)),
        }))
        console.error('示例讲义未就绪', state, problems.slice(-3))
        throw error
      }
    }
    const reload = async () => { await page.reload(); await ready() }
    await page.goto(origin)
    await ready()
    assert.equal(await page.title(), '知习')
    assert.equal(await page.locator('.nav-rail .brand b').innerText(), '知习 LearnDesk\n个人桌面学习与研究')
    await page.locator('.nav-rail .brand img').evaluate(icon => icon.decode())
    // 第五次切页曾把资料页复用成题库导入页。
    for (const count of [2, 0, 4]) {
      await reload()
      await click('练习')
      for (let k = 0; k < count; k++) {
        await click(['背诵教师', '题库管理', '错题复习', '模拟考试'][k])
        await page.waitForSelector('.mode-strip button[aria-current=true]:not(:first-child)')
      }
      await click('导入题库')
      await button('选择文件并导入题目').waitFor()
      await click('资料')
      await button('教材与技术书').waitFor()
      assert.equal(await button('选择文件并导入题目').count(), 0)
      await click('学习回顾')
      await page.getByText('学习记录', { exact: true }).first().waitFor()
      await click('设置')
      await button('数据与备份').waitFor()
    }
    await click('练习')
    await click('第 5 题')
    await field('我的答案').fill('不应覆盖随堂作答。')
    await click('题库管理')
    await button('新建题库').waitFor()
    await click('自由练习')
    await field('我的答案').waitFor()
    assert.equal(await field('我的答案').inputValue(), '不应覆盖随堂作答。')
    await click('课程')
    await click('课堂手记')
    await page.waitForFunction(() => document.querySelector('select[aria-label="本节资料"]')?.selectedOptions[0].text === '课堂手记')
    await click('退出课堂')
    await click('讲义建议读第 18 页')
    await handout()
    await click('下一页')
    await page.waitForFunction(() => document.querySelector('[aria-label="当前页码"]')?.value === '19')
    await click('保存当前页书签')
    await button('书签 19 页').waitFor()
    await click('退出课堂')
    await click('讲义建议读第 18 页')
    await handout()
    assert.equal(await field('当前页码').inputValue(), '18')
    await click('退出课堂')
    await click('个人书签 第 19 页')
    await handout()
    assert.equal(await field('当前页码').inputValue(), '19')
    await click('退出课堂')
    await click('今天')
    await click('继续学习')
    await page.waitForFunction(() => {
      const video = document.querySelector('video')
      return video && video.readyState >= 2 && Math.abs(video.currentTime - 42) < 2
    })
    await handout()
    await click('笔记')
    await field('笔记内容').fill('先取证，再尝试解释。')
    await page.locator('video').evaluate(v => { v.currentTime = 49 })
    await page.waitForFunction(() => document.querySelector('video').currentTime >= 48)
    // 一次可恢复的保存失败。之后继续播放，不应记错最初选择的时间。
    await page.route('**/api/lessons/notes', route => route.fulfill({
      status: 503, contentType: 'application/json', body: JSON.stringify({ detail: '本次未能保存笔记' }),
    }), { times: 1 })
    await click('保存笔记')
    await button('重试保存').waitFor()
    await page.locator('video').evaluate(v => { v.currentTime = 59 })
    await page.waitForFunction(() => document.querySelector('video').currentTime >= 58)
    await click('重试保存')
    await page.locator('.stamp').first().waitFor()
    const saved = await page.evaluate(async () => (await (await fetch('/api/lessons/open-evidence/evidence-02')).json()).record)
    assert.equal(saved.notes.length, 1)
    assert.equal(saved.notes[0].body, '先取证，再尝试解释。')
    assert.equal(saved.notes[0].seconds, 42)
    assert.equal(saved.notes[0].page, 19)
    assert.equal(saved.note_draft, '')
    // 保持进度请求未完成，重现刚点展开时仍能编辑即将卸载的侧栏。
    let resumeProgress
    const progressGate = new Promise(resolve => { resumeProgress = resolve })
    const slowTab = async route => {
      if (route.request().postDataJSON().tab === 'quiz') await progressGate
      await route.continue()
    }
    await page.route('**/api/lessons/progress', slowTab)
    try {
      await click('练习')
      await click('展开作答')
      assert(await field('你的回答').isDisabled())
    } finally {
      resumeProgress()
    }
    const reply = '只知道屏幕没有亮，故障原因还缺少证据。'
    await field('你的回答').fill(reply)
    await page.unroute('**/api/lessons/progress', slowTab)
    assert.equal(await page.locator('.quiz-room:not(.mini) textarea').inputValue(), reply)
    await click('看一条提示')
    await page.locator('.quiz-hint').first().waitFor()
    assert.equal(await page.locator('.quiz-hint').count(), 1)
    await click('查看参考')
    await button('收起参考').waitFor()
    await click('收起参考')
    assert.equal(await field('你的回答').inputValue(), reply)
    await click('提交答案')
    await click('基本懂')
    await page.locator('.answer-context').filter({ hasText: '已自评' }).waitFor()
    const attempt = (await lessonRecord(page, 'open-evidence/evidence-02')).practice['recall-2']
    assert.equal(attempt.hint_count, 1)
    assert.equal(attempt.viewed_reference, true)
    assert.equal(attempt.attempt_number, 1)
    assert.equal(attempt.seconds, 59)
    assert.equal(attempt.bookmarks[attempt.handout], 19)
    await button('已加入复习').waitFor()
    await click('已加入复习')
    await click('加入复习')
    await button('已加入复习').waitFor()
    const returned = page.waitForResponse(r => r.url().endsWith('/api/lessons/progress') &&
      r.request().postDataJSON()?.tab === 'guide' && r.ok())
    await click(/^回到原课/)
    await returned
    await page.waitForSelector('video')
    await page.reload()
    await click('设置')
    await click('数据与备份')
    await click('创建完整备份')
    await button('核对并恢复').waitFor({ timeout: 30000 })
    assert.doesNotMatch(await page.locator('.archive-table').innerText(), /无时间记录|Invalid Date/)
    await click('核对并恢复')
    await button('确认恢复备份').waitFor({ timeout: 30000 })
    const reloaded = page.waitForEvent('domcontentloaded', { timeout: 30000 })
    await click('确认恢复备份')
    await reloaded
    await ready()
    await click('设置')
    await click('数据与备份')
    await page.waitForFunction(() => document.querySelectorAll('.archive-row:not(.archive-labels)').length >= 2,
      undefined, { timeout: 30000 })
    await click('今天')
    await button('继续学习').waitFor()
    await exerciseCourseContinuity(page)
    await exerciseCoursePractice(page)
    await exerciseOralReview(page)
    await exerciseDaily(page)
    await exerciseSourceConsent(page)
    await exerciseMaterialRecovery(page)
    assert.deepEqual(problems, [])
  } finally {
    await browser.close()
  }
}

module.exports = { exerciseStaleClassroom, exerciseSourceConsent, exerciseMaterialRecovery, exerciseCourseContinuity, exerciseCoursePractice, exerciseOralReview, exerciseExamRecovery, exerciseDaily,
  exerciseClassroomRecovery, exerciseClassroomUpdates }
if (require.main === module) test().catch(error => { console.error(error); process.exitCode = 1 })
