<p align="center"><a href="../README.zh-CN.md">返回中文首页</a> · <a href="https://github.com/ltan0136/repair-loop/blob/f54253769097828f712b6da0c70b5a5cbd53ecd7/README.md">English</a></p>

# Repair Loop 安装与使用指南

本指南对应 [PR #1](https://github.com/ltan0136/repair-loop/pull/1) 的 [`f542537` 版本](https://github.com/ltan0136/repair-loop/tree/f54253769097828f712b6da0c70b5a5cbd53ecd7)。请下载该版本的源码并解压，在项目根目录运行以下命令。

编码智能体看不到验收测试，还能修复可复现的 Python 回归缺陷吗？Repair Loop 让 [mini-SWE-agent](https://github.com/SWE-agent/mini-swe-agent) 调用本地对话模型，在全新的 Linux 沙箱中检查每次改动。只有独立测试套件通过后，系统才会生成供人审查的补丁。

两种工作流都在单个 Linux 工作节点上执行。模型生成的命令不会在宿主机上直接运行。

- **局部修复**需要提供问题描述、可编辑范围，以及彼此独立的公开测试和验收测试。
- **[分阶段修复](https://github.com/ltan0136/repair-loop/blob/f54253769097828f712b6da0c70b5a5cbd53ecd7/docs/jobs.md)** 按顺序接收复现样例，从公开的异常栈中定位函数。各阶段的改动合并后还要通过集成检查，才能交付一份完整补丁。

## 实验结果

**留出任务。** 在 8 个 Python 仓库的 20 个已定位历史缺陷上，Qwen3-4B 使用原版 mini-SWE-agent 控制器通过 6/20，使用 `grounded` 重试策略通过 8/20。另一个 0.5B 模型经过 128 个样本的 LoRA 微调后，能够应用到源码的改动增多，但通过验收的修复仍为 0。Black 的一份局部补丁遗漏了另一个故障。后续[分两阶段修复](https://github.com/ltan0136/repair-loop/blob/f54253769097828f712b6da0c70b5a5cbd53ecd7/docs/jobs.md)并整理格式后，补丁在 Python 3.8.20 上通过了全部 66 个上游测试方法。[配对实验与局限](https://github.com/ltan0136/repair-loop/blob/f54253769097828f712b6da0c70b5a5cbd53ecd7/docs/experiments/transfer-v2.md) · [查看补丁](https://github.com/ltan0136/repair-loop/blob/f54253769097828f712b6da0c70b5a5cbd53ecd7/docs/experiments/black-review.diff)

**早期结果。** 在用于开发策略的问题上，Qwen3-4B 使用默认控制器通过 1/4，使用 `contextual` 策略通过 4/4。在另外 6 个 QuixBugs 任务上，两种方法均通过 **1/6**，且 `contextual` 耗时更长。0.5B 模型的 LoRA 实验增加了可执行改动的数量，通过验证的修复数没有增加。

[Black 完整模块示例](https://github.com/ltan0136/repair-loop/blob/f54253769097828f712b6da0c70b5a5cbd53ecd7/docs/jobs.md) · [复现 20 题实验](https://github.com/ltan0136/repair-loop/blob/f54253769097828f712b6da0c70b5a5cbd53ecd7/docs/reproduce-transfer.md) · [失败分析、模型比较与回放](https://github.com/ltan0136/repair-loop/blob/f54253769097828f712b6da0c70b5a5cbd53ecd7/docs/experiments/README.md) · [初步实验](https://github.com/ltan0136/repair-loop/blob/f54253769097828f712b6da0c70b5a5cbd53ecd7/docs/evaluation.md) · [案例格式与信任边界](https://github.com/ltan0136/repair-loop/blob/f54253769097828f712b6da0c70b5a5cbd53ecd7/docs/cases.md) · [训练指南](https://github.com/ltan0136/repair-loop/blob/f54253769097828f712b6da0c70b5a5cbd53ecd7/docs/training.md)

## 无需模型即可试跑验收工具

需要支持用户命名空间的 Linux、Bubblewrap、util-linux 和 Python 3.11 或更高版本。沙箱使用 `/usr/bin/python3` 及标准库。请仅在独立、用完即可销毁的环境里运行不受信任的源码。

~~~bash
sudo apt-get install bubblewrap util-linux python3-venv
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
python -m unittest discover -s tests -v
python scripts/prepare.py
python scripts/recheck.py cases
python scripts/bootstrap.py cases --out demonstrations.jsonl
~~~

准备脚本会下载 3 个经过哈希校验的源码压缩包，覆盖 [4 个历史缺陷](https://github.com/ltan0136/repair-loop/blob/f54253769097828f712b6da0c70b5a5cbd53ecd7/scripts/fixtures/README.md)。复查脚本应用已公开的成功改动，核对修改后文件的哈希值，再运行两套测试。训练样本生成脚本将维护者的两份已知改动应用于对应的原始失败案例，生成监督学习样本。这一步只验证运行环境，不衡量模型能力。每次运行请使用新的输出目录或文件。

## 让模型修复一个缺陷

启动支持 `/v1/chat/completions` 和 JSON Schema 约束的本地服务。如果已准备好兼容的 GGUF 模型文件并安装了 `llama-server`，请在另一个终端中设置 `MODEL_PATH` 并执行以下命令。

~~~bash
llama-server -m "$MODEL_PATH" --host 127.0.0.1 --port 8080 -np 1 -c 6144 --jinja
~~~

接着运行一个案例。模型名称会发送给本地服务，并随结果一起记录。

~~~bash
repair-loop run cases/1311 --model Qwen3-4B-Instruct-2507-Q4_K_M \
  --policy contextual --audit scripts/audit/1311.py --budget 3 --out runs/one
~~~

`runs/one/trace.json` 记录模型输入、回答、每次尝试的结果和 token 数。只有成功运行才会生成 `accepted.patch`。请对照指定版本的源码审查补丁。命令不会更改输入目录中的源码、推送提交或合并补丁。

| 退出码 | 含义 |
| --- | --- |
| 0 | 候选补丁通过公开测试和独立检查 |
| 1 | 没有补丁通过验收，可能未能复现问题或已耗尽预算 |
| 2 | 输入无效、基础设施出错或验证不可用 |

## 比较重试策略

~~~bash
python scripts/paired.py cases --model Qwen3-4B-Instruct-2507-Q4_K_M \
  --out runs/pairs --challenger contextual --audit-dir scripts/audit
repair-loop compare runs/pairs
repair-loop export runs/pairs --out agent-examples.jsonl
~~~

对照组和实验组使用相同的模型、原始源码、初始提示、沙箱、验收测试和调用预算。对照组在本项目的受限适配器中使用未经修改的 mini-SWE-agent `DefaultAgent`，保留完整对话历史。上游的 shell 命令行工具使用不同的工具和权限。

| 策略 | 公开测试失败后如何处理 |
| --- | --- |
| `default` | 将结果追加到完整对话记录中。 |
| `recover` | 选取最多五条相关语句，重建较短的提示。为保持兼容，命令行默认使用此策略。 |
| `adaptive` | 识别可选参数条件，或要求在产生副作用前修改入口代码块。若多行替换无法通过语法解析，则处理相对缩进。 |
| `contextual` | 若调用了一个符合条件的本地辅助函数，则查看其签名和简短文档，建议修改调用位置。其他情况使用 `adaptive` 重试。 |
| `grounded` | 保留完整可编辑片段和公开反馈，每次调用都允许修改函数内部。验收前标记部分直接照搬示例常量的情况。 |

`contextual` 与 `grounded` 可以读取同一份已审查源码中位于可编辑范围外的辅助函数契约。所有策略都只能修改选定范围。非 `default` 策略会跳过重复的源码快照，每份提案仍消耗一次模型调用。指定 `--audit-dir` 后，两组都必须额外通过逐案例的测试，才能输出验收通过的补丁。智能体无法看到这些测试。[不加载模型，回放已有改动](https://github.com/ltan0136/repair-loop/blob/f54253769097828f712b6da0c70b5a5cbd53ecd7/docs/experiments/README.md#replay)

导出时，每个训练任务只保留一条通过验收的最终回答。如果没有合格回答，命令会报错退出，不写入任何内容。在完成敏感信息与再分发权限审查前，请勿公开执行记录或训练文件。
