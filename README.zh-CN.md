<p align="center"><strong>简体中文</strong> · <a href="README.md">English</a></p>

<h1 align="center">
  <img src="assets/repair-loop.png" width="560" alt="Repair Loop">
</h1>

**给 Repair Loop 一个能复现的 Python 错误。修复通过验收后，你会拿到一份可审查的补丁。修复失败时，你也能查到原因。**

Repair Loop 在本地运行编码智能体，每份候选补丁都在全新的 Linux 沙箱里接受测试。智能体可以根据公开测试的失败信息重试，另有一套对它保密的测试独立验证修复结果。

[试跑验收工具](docs/usage.zh-CN.md#无需模型即可试跑验收工具) · [查看 Black 示例](https://github.com/ltan0136/repair-loop/blob/f54253769097828f712b6da0c70b5a5cbd53ecd7/docs/jobs.md) · [比较重试策略](https://github.com/ltan0136/repair-loop/blob/f54253769097828f712b6da0c70b5a5cbd53ecd7/docs/experiments/transfer-v2.md)

## 为什么补丁要经过两轮检查？

在 Python 格式化工具 Black 的一个案例中，第一份补丁修复了空文件读取问题，三项局部检查全部通过。可一旦输入空字符串，格式化仍然失败。第二阶段找到了另一个受影响的函数。合并两处改动并整理代码格式后，补丁在 Python 3.8.20 上通过了该案例的全部 66 项上游测试。

| 步骤 | 做什么 |
| --- | --- |
| 复现 | 提供源码快照、失败样例和允许修改的范围，先确认原有问题。 |
| 修复 | 提出改动，在隔离环境中执行测试，并在调用预算内重试。 |
| 验收 | 用智能体看不到的用例检查补丁。分阶段修复还需对合并后的补丁做集成检查。 |
| 审查 | 查看执行记录，以及通过验收后生成的补丁。是否合并由维护者决定。 |

## 如何试用

代码和实验记录见 [PR #1](https://github.com/ltan0136/repair-loop/pull/1)。复现实验时，请从[经过测试的代码版本](https://github.com/ltan0136/repair-loop/tree/f54253769097828f712b6da0c70b5a5cbd53ecd7)开始，按照[中文安装与使用指南](docs/usage.zh-CN.md)操作。可以先用已记录的改动验证沙箱，再加载模型。

在 8 个仓库的 20 个历史缺陷上，研究者预先限定了可编辑范围。Qwen3-4B 使用原版控制器通过了 6 题，使用 `grounded` 重试策略通过了 8 题。Black 分阶段演示是单独的开发案例。该实验尚未衡量节省的人工工时。

---

一个在本地修复可复现的 Python 回归缺陷、在隔离环境中验证候选补丁的编码智能体。
