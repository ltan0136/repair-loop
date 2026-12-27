# Review a release across teams

An application can fail even when every module passes in isolation. The optional `release` command checks a set of independently prepared fixes as one change. No model is contacted. Keep the same [Linux environment and trust boundary](cases.md#trust-boundary) used for localized repair.

## Try it

After installing the package and sandbox tools, run these commands at the repository root.

~~~bash
python scripts/release_example.py runs/checkout
repair-loop release runs/checkout/bundle --submissions runs/checkout/conflict --out runs/conflict
# Expected exit 1. Inspect runs/conflict/release.json.
repair-loop release runs/checkout/bundle --submissions runs/checkout/corrected --out runs/corrected
~~~

The synthetic catalog prices each item at 125 cents. The promotions module takes 10% off. Tests on whole dollars cannot distinguish rounding down from rounding half up. The integration suite expects 113 cents for one item. The first pair yields 112, so there is no patch. The second pair yields 113 and produces `runs/corrected/release.patch`. Both edits are scripted examples. They give no estimate of model performance.

## Handoff

1. A maintainer prepares one [localized case](cases.md) per component under `bundle/<case>/`. Pin the same revision, byte-identical Python files and split. Each case ID must match its child directory, with a different authorized target for each. Set a trusted `bundle/integration.py` with a `unittest.TestCase` named `Checks`. This suite can check a new requirement or protect an existing behavior.
2. Write `bundle/release.json` with two to twelve entries. Use letters, digits, underscores and hyphens for case IDs.

~~~json
{
  "id": "checkout-1",
  "components": [
    {"case": "price", "owner": "Catalog"},
    {"case": "discount", "owner": "Promotions"}
  ]
}
~~~

3. Each team can run `repair-loop run bundle/price --model MODEL --out submissions/price` for its own case. Collect the accepted `trace.json` in each matching directory. If a trace used `--audit`, supply that same suite as `bundle/<case>/audit.py`. The alternative is a single `edit.json` per case with exactly `case_sha256` (the case's `Problem.fingerprint`), `old` and `new`. Keep the submissions directory dedicated to this release. The verifier ignores submitted patch files and reconstructs edits inside the approved ranges.
4. Run `repair-loop release bundle --submissions submissions --out runs/review-1` in a disposable Linux environment. Use a fresh output directory outside both inputs. Collect missing work and rerun into a new directory. No source files are changed.

Each public and independent suite, including any additional audit, must fail on the original and pass on the isolated candidate. Every one is rechecked on the assembled version. Integration is also compared to the original, with an initial pass permitted. Test identities must match and the final verdict must be a pass. Only counts, verdicts, fingerprints and ownership labels enter the report. The verifier never feeds a private failure back to a model.

| Exit | Meaning |
| --- | --- |
| 0 | `ready_for_review` with one unified diff and its digest |
| 1 | Missing submission, rejected component or conflict on the combined version |
| 2 | Invalid input, changed or unusable test suite, or infrastructure error |

Review the report, patch and upstream revision independently. Owner labels are for coordination and do not authenticate anyone. Trusted maintainers control task files, suites and collection of inputs. Tests execute in the existing disposable sandbox with the candidate. Passing them does not prove correctness. This workflow handles disjoint localized repairs to one snapshot. Overlapping targets, staged job traces, merge decisions and deployment remain outside it.

## 联合验收

先按上方命令安装后试跑。商品定价为 125 分，打九折后要四舍五入到 113 分。两组各自的测试只覆盖了整数元的折扣，第一版把 112.5 分截为 112 分，联合验收因此拒绝出补丁。第二版修正舍入后，维护者拿到同一份包含两个文件的补丁。示例改动为预先写好，不能用来估计模型能力。

维护者为每个团队准备一份标准单点修复任务，固定相同的版本、源码和数据分组。每组只能修改各自授权的不同文件。按上例填写清单及负责人，把系统级集成检查写入 `bundle/integration.py`。各组分别提交验收过的 `trace.json` 或带任务摘要的 `edit.json`。若原任务使用额外审计，需提供对应的 `audit.py`。每次验收使用两个输入目录之外的新输出目录。

检查程序重新验证原始失败、单独修复与组合结果，核对测试身份。联合报告只记录汇总、摘要和责任标签。退出码 0 表示可供审查，1 表示缺件、单项未通过或组合冲突，2 表示输入或检查不可用。负责人标签不提供身份认证。可信维护者须管理输入和测试，在隔离 Linux 环境内运行并独立复核补丁。
