// 独占 tests/seed_reading.py 刚创建的本轮 desktop/r数字。保留本次新增的样文与题解，供同轮核查。
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')

const day = '2026-01-06', issue = '025'
const title = '列车停了几站，路上就走了几段吗？'
const pause = '**从第一站到第四站，列车要走几个区间？**'
const principle = '每对相邻停靠点之间有一个区间。估算全程时间，还要分别核对行车时间与停站时间。'
const recall = '拿到一张沿途站名表，怎样核对实际走过的区间？'
const part = '石桥西口的交接记录'
const marker = '在石桥西口交班的两个人'
const hit = '松林北站的纸质时刻表'
const note = '停靠记录和通过记录要分开看。'
const questions = ['四个站依次停靠，从第一站到第四站经过几个区间？', '从第二站到第六站，依次经过几个区间？', '两个区间的长度一定相同吗？']
const solutions = [
  { answer: 'A', hints: ['先画四个点，只连接相邻的点。', '从第一个点连到第二个点，只画出一条线。'], explanation: '四个停靠点之间有三条连接线，所以经过三个区间。' },
  { answer: '4', hints: ['先圈出第二站和第六站。', '逐一数经过的相邻站之间的线。'], explanation: '从第二站出发，再经过四次到站才抵达第六站。' },
  { answer: 'B', hints: ['线路图可能省略实际距离。', '相邻两站之间的路程需要另外测量。'], explanation: '站点的排列只说明先后顺序，无法确定相邻两站的实际距离。' }
]

function longArticle() {
  const stations = [
    ['水塔街', '旧站牌移到了路口以南，时刻表却沿用去年的站名'],
    ['南城门', '下雨时乘客改从另一侧进站，闸机到站台的路程多了一截'],
    ['陶坊路', '快车从站台边驶过，电子屏记录了通过时刻，却没有上下客记录'],
    ['河滨公园', '临时站台只在周末开放，工作日列车会直接开往下一站'],
    ['东市场', '两条支线在这里共用站名，站台之间还隔着一座步行天桥'],
    ['图书馆', '夜间末班车提前收车，同一张站名表不能代表所有班次'],
    ['石桥西口', '换班时两位记录员各写了一次到站时间，表格里因此多出一行'],
    ['老船厂', '维修期间列车减速通过弯道，站点没变，区间用时却变长了'],
    ['东码头', '潮水上涨后部分旅客提前下车，车厢人数变少，列车仍按原线行驶'],
    ['山前路', '往返列车在不同方向使用不同站台，两个站台的时钟相差一分钟'],
    ['松林北站', '新旧时刻表同时挂在候车室，生效日期印在最下面一行'],
    ['云谷广场', '终点站的广播提前响起，列车真正停稳时又过去了几十秒']
  ]
  const body = stations.map(([place, detail], i) => [
    '## ' + place + '的交接记录',
    '在' + place + '交班的两个人，把同一趟列车的记录摊在桌上。' + detail + '。有人建议照着表格数一遍行数，另一位却先拿出当天的运行图。他想知道每一行究竟代表一次停靠、一次经过，还是站务员补写的说明。',
    '先看' + place + '的纸质时刻表。左边是印好的计划，右边空着一列，留给当天值班的人记下实际时刻。两列数字偶尔相同，并不意味着可以互相替代。要解释昨天一位乘客的行程，得先核对他上车的日期和班次，再找对应的那一列。',
    '站台上的观察者只看得到眼前这一小段。第一班车开走时，他记下车门关闭的时刻。站外的同行者记录的是列车驶过桥头的时刻。把两条记录放在一起之前，先写清它们各自的观察点，才能判断中间的差值能回答什么问题。',
    '离开' + place + '后，沿着线路图向前描一笔。先找到出发前最后一次确认的位置，再找到下一个有记录的位置。从一个名字走到另一个名字，铅笔已经移动了一次。把地点和移动过程写在两行，就能查出重复抄写的地名究竟影响了哪一步。',
    '第' + (i + 1) + '张记录卡上还有一句乘客的回忆。他说路上等了很久，却说不准当时列车已经停靠还是正在缓慢进站。询问者请他回想窗外的标志，再把这段陈述放回时间顺序里。记忆可以帮助寻找证据，暂时不能代替缺失的时刻。',
    '核对这一段时，先保留两张表原来的顺序，再在副本上用不同颜色标出到达、停靠和离开。这样即使两个人采用的记法不同，也能逐项找到对应关系。遇到缺行时，留下一处空白，旁边写清需要回到哪个站点查证，避免后面的记录跟着错位。',
    '最后再问一遍，如果明天只得到一张列车经过' + place + '的照片，哪些结论仍然成立？照片上看得见站牌，也能辨认车厢的方向，但没有前后两张照片，就很难还原完整的经过。把仍需查证的问题留给下一班同事，远比填上一个顺眼的数字可靠。'
  ].join('\n\n')).join('\n\n')
  assert((body.match(/[\u4e00-\u9fff]/g) || []).length >= 7000)
  return ['---', 'kind: article', 'status: archived', 'title: ' + title, 'date: ' + day, 'issue: "' + issue + '"',
    'domain: E', 'difficulty: 3', 'principle: ' + principle, '---', '# ' + title, '',
    '列车从起点开向终点。记录员拿出十二张交接卡，想用沿途的观察解释乘客在路上花了多少时间。', '', pause, '', body, '',
    '## 三道检验题', '', '**1．' + questions[0] + '**', '', '- A. 三个', '- B. 四个', '',
    '**2．' + questions[1] + '**', '', '**3．' + questions[2] + '**', '', '- A. 一定相同', '- B. 不一定相同', ''].join('\n')
}

// 应用数据目录、归档、题解必须同属一个全新合成库。既有索引只追加，文章和题解只允许独占新建。
function fixture(dataRoot, catalogue) {
  const project = path.resolve(__dirname, '../..')
  const id = path.basename(path.dirname(dataRoot))
  assert.match(id, /^r\d+$/)
  const batch = path.relative(path.join(project, '.qa'), dataRoot).split(path.sep)[0]
  assert.match(batch, /^studio-[a-z0-9-]{1,50}$/)
  const root = path.join(project, '.qa', batch, 'desktop', id)
  const data = path.join(root, 'data'), source = path.join(root, 'reading-sample')
  assert.equal(dataRoot, data)
  assert.equal(catalogue.source, source)
  assert.equal(catalogue.feedback, false)
  assert.deepEqual(catalogue.items.map(item => item.issue), ['024', '023', '022', '021', '001'])
  const channel = catalogue.items[0].channel
  assert.match(channel, /^[a-f0-9]{64}$/)
  assert(catalogue.items.every(item => item.channel === channel && !item.opened && !item.started && !item.answered))
  const daily = path.join(data, 'daily'), lessons = path.join(daily, 'lessons', channel)
  const index = path.join(source, '00-每日阅读.md'), log = path.join(source, '01-学习档案.md')
  const article = path.join(source, '文章', day + '-' + issue + '.md')
  const key = path.join(lessons, day + '-' + issue + '.json')
  const checked = (file, directory = false) => {
    const parts = path.relative(project, file).split(path.sep)
    assert(parts[0] === '.qa' && !parts.includes('..'))
    let current = project
    for (const part of parts) {
      current = path.join(current, part)
      const info = fs.lstatSync(current, { bigint: true })
      assert(!info.isSymbolicLink() && fs.realpathSync.native(current) === current)
      if (current !== file || directory) assert(info.isDirectory())
      else {
        assert(info.isFile() && info.nlink === 1n && info.size < 65536n)
        return info
      }
    }
  }
  const read = file => { checked(file); return fs.readFileSync(file, 'utf8') }
  const absent = file => {
    checked(path.dirname(file), true)
    assert.equal(fs.lstatSync(file, { throwIfNoEntry: false }), undefined)
  }
  const localOnly = () => {
    const settings = JSON.parse(read(path.join(daily, 'source.json')))
    assert.equal(settings.source, source)
    assert.equal(settings.feedback, false)
    absent(path.join(daily, 'feedback'))
  }
  localOnly()
  for (const item of ['2026-01-02-一段台阶.md', '2026-01-03-021.md', '2026-01-04-022.md', '2026-01-05-023.md', '2026-01-05-024.md']) {
    checked(path.join(source, '文章', item))
  }
  const before = read(index), initialLog = read(log)
  assert(before.includes('| 024 | [平均数变大，结论就变了吗？]') && before.endsWith('\n') && !before.includes('| 025 |'))
  const owner = checked(index)
  const row = '| ' + day + ' | ' + issue + ' | [' + title + '](文章/' + path.basename(article) + ') | 数学 × 观察 | 26 分钟 |\n'
  const text = longArticle()
  absent(article)
  absent(key)
  absent(path.join(lessons, day + '.json'))
  fs.writeFileSync(article, text, { flag: 'wx' })
  assert.equal(read(article), text)
  checked(index)
  const fd = fs.openSync(index, fs.constants.O_RDWR | fs.constants.O_APPEND)
  try {
    const now = fs.fstatSync(fd, { bigint: true })
    assert(now.ino === owner.ino && now.dev === owner.dev && now.nlink === 1n)
    assert.equal(fs.readFileSync(fd, 'utf8'), before)
    fs.appendFileSync(fd, row)
  } finally { fs.closeSync(fd) }
  function verify() {
    localOnly()
    assert.equal(read(index), before + row)
    assert.equal(read(article), text)
    assert.equal(read(log), initialLog)
  }
  verify()
  return { verify, publish(doc) {
    verify()
    assert.equal(doc.channel, channel)
    assert.equal(doc.issue, issue)
    assert.equal(doc.date, day)
    assert.equal(doc.title, title)
    assert.deepEqual(doc.questions, [])
    assert.match(doc.version, /^[a-f0-9]{64}$/)
    const pack = { date: day, issue, version: doc.version, pause, guesses: ['三个区间', '四个区间'], recall, solutions }
    absent(key)
    fs.writeFileSync(key, JSON.stringify(pack), { flag: 'wx' })
    assert.deepEqual(JSON.parse(read(key)), pack)
  } }
}

module.exports = async function readingLong(page, shot = async () => {}) {
  assert(['127.0.0.1', 'localhost', '[::1]'].includes(new URL(page.url()).hostname))
  const get = route => page.evaluate(async route => {
    const response = await fetch('/api/' + route)
    if (!response.ok) throw Error('长文验收读取失败 ' + route + ' ' + response.status)
    return response.json()
  }, route)
  const { data_root, generation } = await get('bootstrap')
  const catalogue = () => get('daily?history=true')
  const article = () => get('daily/' + day + '?issue=' + issue)
  const original = await catalogue()
  assert.equal(original.generation, generation)
  assert(original.items.every(item => item.revision === 0))
  assert.equal((await get('inquiries?view=any&limit=1')).total, 0, '请为长文验收单独准备全新的阅读库')
  const sample = fixture(data_root, original)
  const button = (scope, name) => scope.getByRole('button', { name, exact: true })
  const click = (scope, name) => button(scope, name).click()
  const nav = name => click(page.locator('.nav-rail'), name)
  const shelf = page.locator('.daily-shelf')
  const reader = page.locator('.daily-workspace')
  const tabs = reader.locator('.daily-tabs')
  const query = shelf.getByLabel('搜索每日阅读')
  const result = shelf.locator('.entry[data-id="025"]')
  const paragraph = reader.locator('.daily-evidence > p').filter({ hasText: marker })
  const memo = reader.locator('#daily-memo')
  const open = async () => {
    await shelf.locator('.entry[data-id="025"] .title').click()
    await reader.getByRole('heading', { name: title, exact: true }).waitFor()
    await reader.locator('.daily-tabs:not([inert])').waitFor()
  }
  const back = async () => {
    await click(tabs, '每日阅读')
    await query.waitFor()
  }
  // 用屏幕实际的段落边界校验，不能只比较后台没有改变的锚点或旧像素。
  const atParagraph = async ratio => {
    await page.waitForFunction(({ marker, ratio, part }) => {
      const box = document.querySelector('.daily-page')
      const node = [...document.querySelectorAll('.daily-evidence > p')].find(p => p.textContent.includes(marker))
      if (!node || !box || document.querySelector('.chapter-now')?.textContent !== part) return false
      const start = node.getBoundingClientRect().top
      const end = node.nextElementSibling.getBoundingClientRect().top
      return Math.abs(start + ratio * (end - start) - box.getBoundingClientRect().top) <= 3
    }, { marker, ratio, part })
    return paragraph.evaluate(p => {
      const style = getComputedStyle(p)
      return { offset: p.closest('.daily-page').scrollTop, width: p.clientWidth, font: parseFloat(style.fontSize),
        height: parseFloat(style.lineHeight), measure: style.getPropertyValue('--read-width').trim() }
    })
  }
  const state = d => [d.revision, d.channel, d.version, d.contentVersion, d.offset, d.percent, d.anchor, d.unfolded,
    d.read, d.guess, d.note, d.favorite, d.clips, d.feedback, d.review]
  const blank = await article()
  assert(blank.words >= 7000 && blank.revision === 0 && !blank.feedback)
  assert.deepEqual(blank.questions, [])
  await nav('每日阅读')
  await open()
  await reader.locator('.article-heading .daily-message').filter({ hasText: '仍可阅读全文' }).waitFor()
  assert.equal(await button(tabs, '三道题').count(), 0)
  assert.equal(await reader.locator('.daily-evidence > h2').count(), 12)
  await shot('reading-long-no-key')
  await click(tabs, '章节目录')
  await click(reader.locator('.reading-tools .toc'), part)
  await reader.locator('.chapter-now').filter({ hasText: part }).waitFor({ state: 'attached' })
  // 在同一帧关掉目录并立即滚动，覆盖正文变宽、ResizeObserver 还未回调的时隙。
  const closeOutline = await button(reader, '关闭面板').isVisible() ? await button(reader, '关闭面板').elementHandle() : null
  const [write] = await Promise.all([
    page.waitForResponse(r => {
      if (r.request().method() !== 'POST' || new URL(r.url()).pathname !== '/api/daily/' + day + '/reading') return false
      const body = r.request().postDataJSON()
      return body.issue === issue && body.anchor?.section === part && Math.abs(body.anchor.ratio - .37) < .02
    }),
    paragraph.evaluate(async (p, close) => {
      close?.click()
      await Promise.resolve()
      const box = p.closest('.daily-page')
      const start = p.getBoundingClientRect().top, end = p.nextElementSibling.getBoundingClientRect().top
      box.scrollTop += start - box.getBoundingClientRect().top + .37 * (end - start)
    }, closeOutline)
  ])
  assert(write.ok())
  const first = await article()
  assert(first.offset > 1000 && first.percent > 30 && first.percent < 70 && first.unfolded && !first.read)
  assert.equal(first.anchor.section, part)
  const ratio = first.anchor.ratio
  const initial = await atParagraph(ratio)
  await click(tabs, '阅读设置')
  for (const [label, value] of [['正文字号', '24'], ['行距', '2.2'], ['版心宽度', '44']]) {
    const field = reader.locator('.typesetting').getByLabel(label)
    assert.notEqual(await field.inputValue(), value)
    await field.selectOption(value)
    await atParagraph(ratio)
  }
  const typeset = await atParagraph(ratio)
  assert.equal(typeset.font, 24)
  assert(Math.abs(typeset.height - 52.8) < .1)
  assert.equal(typeset.measure, '1056px')
  assert(Math.abs(typeset.offset - initial.offset) > 100, '字号和行距应实际改变滚动像素')
  await shot('reading-long-typeset')
  await click(reader, '关闭面板')
  const closed = await atParagraph(ratio)
  await click(tabs, '随手记与摘录')
  await memo.fill(note)
  const tools = await atParagraph(ratio)
  assert(tools.width <= closed.width)
  await shot('reading-long-tools')
  await click(reader, '关闭面板')
  await atParagraph(ratio)
  await back()
  const saved = await article()
  assert.deepEqual(saved.anchor, first.anchor)
  assert.equal(saved.note, note)
  const display = (await get('preferences')).items['learndesk.daily.display']
  assert.deepEqual([display.size, display.leading, display.width], [24, 2.2, 44])

  // 不改原文，不重写进度。后补题解必须与第一次读取的渠道、日期、篇号和题面匹配。
  sample.publish(saved)
  const ready = await article()
  assert.deepEqual(state(ready), state(saved))
  assert.equal(ready.questions.length, 3)
  assert(ready.questions.every(q => !q.answer && !q.explanation && q.hints.length === 0))
  await click(shelf, await shelf.locator('.local-source').isVisible() ? '重试' : '刷新')
  await open()
  await reader.locator('.daily-guess').waitFor()
  await button(tabs, '三道题').waitFor()
  const restored = await atParagraph(ratio)
  assert.equal(restored.font, 24)
  assert.equal(restored.measure, '1056px')
  await shot('reading-long-restored')
  await back()

  // 先在书架命中另一章，再在临时阅读里跨章查找。离开后确认没有新增写入。
  const beforeSearch = await article()
  await query.fill(hit)
  await result.locator('.match').waitFor()
  await result.locator('.title').click()
  await reader.locator('.reader-strip').filter({ hasText: '临时查阅' }).waitFor()
  await reader.locator('.daily-tabs:not([inert])').waitFor()
  await page.waitForFunction(hit => {
    const p = [...document.querySelectorAll('.daily-evidence > p')].find(el => el.textContent.includes(hit))
    const box = document.querySelector('.daily-page')?.getBoundingClientRect()
    const rect = p?.getBoundingClientRect()
    return rect && box && rect.bottom > box.top && rect.top < box.bottom
  }, hit)
  await shot('reading-long-preview')
  await page.keyboard.press('Control+f')
  await reader.getByLabel('在正文中查找').fill('水塔街的纸质时刻表')
  await reader.locator('.find-daily [role=status]').filter({ hasText: '1 / 1' }).waitFor()
  await page.waitForFunction(offset => document.querySelector('.daily-page').scrollTop < offset / 2, saved.offset)
  await click(reader, '关闭查找')
  await click(tabs, '随手记与摘录')
  assert.equal(await memo.inputValue(), note)
  assert(await memo.evaluate(el => el.readOnly))
  await back()
  await result.waitFor()
  assert.equal(await query.inputValue(), hit)
  const afterSearch = await article()
  assert.deepEqual(state(afterSearch), state(beforeSearch))
  assert.deepEqual(afterSearch.questions, beforeSearch.questions)
  await click(shelf, '清除筛选')
  await open()
  await atParagraph(ratio)

  await click(tabs, '三道题')
  const quiz = reader.locator('.daily-question')
  const choose = value => quiz.locator('.daily-choice input[value="' + value + '"]').check()
  await choose('B')
  await click(quiz, '提交本题')
  await quiz.locator('.try-again').waitFor()
  assert.equal(await quiz.locator('.solution').count(), 0)
  await click(quiz, '给点提示')
  await quiz.locator('.hint').filter({ hasText: solutions[0].hints[0] }).waitFor()
  assert(!(await quiz.innerText()).includes(solutions[0].explanation))
  const hinted = (await article()).questions[0]
  assert(!hinted.answer && !hinted.explanation)
  assert.deepEqual(hinted.hints, solutions[0].hints.slice(0, 1))
  await shot('reading-long-hint')
  await choose('A')
  await click(quiz, '提交复答')
  await quiz.getByText(/提示后答对.*答案 A/).waitFor()
  await click(quiz, '下一题')
  await quiz.locator('input[inputmode="decimal"]').fill('4')
  await click(quiz, '提交本题')
  await quiz.getByText(/独立答对.*答案 4/).waitFor()
  await click(quiz, '下一题')
  await choose('B')
  await click(quiz, '提交本题')
  await quiz.getByText(/独立答对.*答案 B/).waitFor()
  await click(quiz, '回看本次表现')
  const firstLog = reader.locator('.daily-log article').first()
  await firstLog.getByText('独立首答有误', { exact: true }).waitFor()
  await firstLog.getByText('提示后答对', { exact: true }).waitFor()
  await firstLog.locator('summary').click()
  assert.equal(await firstLog.locator('.answer-trail li').count(), 3)
  await shot('reading-long-retry')
  const answered = await article()
  assert.deepEqual(answered.questions[0].events.map(e => [e.action, e.answer, e.attempt, e.correct, e.hints]),
    [['submit', 'B', 1, false, 0], ['hint', '', 1, null, 1], ['submit', 'A', 2, true, 1]])
  assert(answered.questions.every(q => q.events.every(e => !e.shared && !e.revealed)))
  await click(reader, '试着回忆')
  const recallView = reader.locator('.recall-view')
  await recallView.getByRole('heading', { name: recall, exact: true }).waitFor()
  assert.equal(await reader.locator('.daily-question,.daily-result,.daily-article,.solution,.answer-trail').count(), 0)
  const visible = await reader.innerText()
  for (const text of [principle, note, '答案 A', '上次提交', ...questions, ...solutions.flatMap(s => [...s.hints, s.explanation])]) {
    assert(!visible.includes(text), '回忆自评前不显示原文、旧作答、提示或解析')
  }
  await shot('reading-long-recall')
  await click(recallView, '有些费力')
  await recallView.getByText('已记录本次回忆').waitFor()
  await recallView.getByText(principle).waitFor()
  await back()
  const final = await article()
  assert.deepEqual(final.questions, answered.questions)
  assert.deepEqual(final.anchor, first.anchor)
  assert.equal(final.review.count, 1)
  assert.equal(final.review.result, 'effort')
  assert.equal(final.delivery, 'local')
  assert.equal(final.feedback, false)
  assert.equal(final.note, note)
  const item = (await catalogue()).items.find(i => i.issue === issue)
  assert.deepEqual(item.judgments, ['提示后答对', '独立答对', '独立答对'])
  assert.deepEqual(item.evidence.map(q => q.attempts), [2, 1, 1])
  sample.verify()
  await nav('今天')
  await page.locator('.nav-link[aria-label="今天"][aria-current="page"]').waitFor()
  return { words: blank.words, anchor: first.anchor, reflow: [initial.offset, typeset.offset, restored.offset],
    attempts: [2, 1, 1], reviews: final.review.count, feedback: final.feedback }
}
