"""在单独的新目录创建本地演示课和练习题。进度为演示数据。"""

from pathlib import Path
import sys

from fastapi.testclient import TestClient

from learndesk.app import create_app


def populate(client):
    gen = client.get("/api/bootstrap").json()["generation"]

    def post(e, **data):
        res = client.post("/api/" + e, json={"generation": gen, **data})
        if res.status_code != 200:
            raise RuntimeError(res.text[:240])
        return res.json()

    post("courses/examples", names=["evidence", "java"])
    bank = post("banks", title="人工智能基础 · 单元练习")["id"]
    rows = [
        (
            "在多层前馈神经网络中，如果所有层都只使用线性变换，即使不断增加隐藏层，整个网络在表达能力上仍等价于哪一项？",
            [
                "带有非线性映射能力的深度网络",
                "单层线性模型，也就是线性变换的组合",
                "带 L2 正则化的支持向量机",
                "具有无限维特征空间的核函数模型",
            ],
            "B",
            "连续的线性变换可以合并。引入非线性激活函数后，网络才能表示更复杂的映射。",
        ),
        (
            "模型在训练集上表现很好，在新数据上错误明显增多，优先排查什么？",
            [
                "训练数据太少或过拟合",
                "显示器亮度太低",
                "文件名过短",
                "数据行的颜色不对",
            ],
            "A",
            "先检查数据分布、划分方式与过拟合。",
        ),
        (
            "哪一步能避免把测试集的信息带入训练？",
            [
                "使用全部数据计算均值",
                "用测试集选择参数",
                "只用训练集拟合预处理步骤",
                "先观察全部测试标签",
            ],
            "C",
            "把测试集留到最后。",
        ),
        (
            "一句话读起来通顺，能推出什么？",
            ["有原始证据", "表达流畅", "推断正确", "不必追溯来源"],
            "B",
            "语句流畅和事实成立需要分开判断。",
        ),
    ]
    for idx, (title, options, right, expl) in enumerate(rows):
        post(
            "questions",
            question=dict(
                bank_id=bank,
                title=title,
                number="0" + str(idx + 1),
                question_type="single_choice",
                chapter="第 1 章　模型与证据",
                options=[{"id": a, "text": t} for a, t in zip("ABCD", options)],
                correct=[right],
                explanation=expl,
                reference=expl,
            ),
        )
    for idx, (title, answer) in enumerate(
        [
            (
                "怎样判断一段回答是否有依据？",
                "将回答拆为可核对的事实。找到对应的来源，并检查上下文。",
            ),
            ("说出两种能解释手机黑屏的情况。", "电量耗尽，或者显示面板异常。"),
            ("怎样验证分类规则是否能推广？", "在未参与规则设计的数据上测试。"),
            ("为什么要单独保留测试集？", "减少对已见样本的偏好。"),
            (
                "同一模型两次回答不一致，可以先做什么？",
                "检查输入、采样设置和可核对的事实。",
            ),
            ("什么是数据泄漏？", "训练时接触了预测时本不应知道的信息。"),
            ("一次分类判断需要哪些输入？", "待判断的内容和边界清晰的分类规则。"),
            (
                "用一句话说明特征与标签的区别。",
                "特征是用于预测的输入，标签是希望预测的目标。",
            ),
        ]
    ):
        post(
            "questions",
            question=dict(
                bank_id=bank,
                title=title,
                number=str(idx + 5).zfill(2),
                chapter="第 2 章　判断与验证",
                reference=answer,
            ),
        )
    route = "/lessons/open-evidence/evidence-02"
    for position in (
        dict(resource_id="movie", seconds=42),
        dict(resource_id="guide", page=18),
    ):
        record = client.get("/api" + route).json()["record"]
        post(
            "lessons/progress",
            course_id="open-evidence",
            lesson_id="evidence-02",
            revision=record["revision"],
            **position,
        )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("需要一个尚不存在的演示目录")
    root = Path(sys.argv[1]).resolve()
    root.mkdir(parents=True, exist_ok=False)
    with TestClient(create_app(root)) as client:
        populate(client)
    print("已建立独立演示课和题库", root)
