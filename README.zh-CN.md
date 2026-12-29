# Cutwright

<p align="center"><img src="docs/assets/cutwright-hero-banner.png" alt="Cutwright — 审片、选段与粗剪" width="100%"></p>

[Wright Family](https://github.com/jamesltr0701-cell/Wright-Family/blob/main/README.zh-CN.md)　·　[English](README.md)

> 留住值得看的表演，在 DaVinci Resolve 里搭出粗剪，回看后再判断还缺哪一镜。

[时间线回流](skill/cutwright/references/turnover.md)核对指定版本、原片和实际导出，向统筹分别交回选用、启用片段、停用备份与混音证据。

## 试一场戏

```text
$cutwright 第二条钥匙牌翻早了，但前台那一眼很好。能保住吗？给我可用区间和声音能跨过去的切点。
```

`v0.6.0` · Codex Skill · 源码可查

[导演剪辑与混音交接](skill/cutwright/references/mix.md)逐项比对导演版和混音版，查直连接缝、分轨与实际交付文件。

画面里凭空多了一把钥匙。两秒后，店主回头看了顾客一眼。这个眼神还能留下吗？Cutwright 从观众需要看懂的变化出发，检查实拍或生成素材。画面和声音可以来自不同的条次。

## 0.4.0 支持独立审片和收官复盘

```text
用 $cutwright 独立看这批素材，先留存你的判断。我先看全部原片，看完咱们再聊。
```

[独立审片](skill/cutwright/references/screening.md)把第一遍判断保存在本地私有目录，核对原片顺序和版本，先只给导演看原片。导演在对话里确认看完后，再把双方意见放在一起。技术硬伤、待判断问题和仍可用的局部音画分开列出，标明抽样和听音缺口。

[收官复盘](skill/cutwright/references/closeout.md)用导演最终时间线的只读记录对照每段意见，分清重复使用和实际用到的源帧，保留无法核实的区间。作品和制作分开复盘，响度、音乐收尾和码率按本片的依据比较。工具不监测播放、不改工程，也不自动发布。

## 带什么来审

| 输入 | 值得问的问题 |
| --- | --- |
| 原始素材 | 表演在哪一刻成立？有问题的素材还能留下哪几秒？ |
| 多条备选 | 哪一条更适合这场戏？选它会失去什么？ |
| 粗剪 | 动作在哪里重新开始了？对方的反应看清了吗？ |
| 已核实选段 | 哪些声音可以先入，哪些需要留到画面之后？ |
| 修改意见 | 哪几帧需要动，下一版要保留什么？ |
| 补拍清单 | 尝试调整切点、已有插镜和声音桥后，究竟还缺什么？ |

## 试一次

附上素材或提供可读取的路径。已经锁定的决定一并说明。

```text
用 $cutwright 比较 A、B 两条。门关上之前，观众要看懂她改了主意。
画面和声音分开选，给我原片入出点，再判断需不需要补拍。
```

以一场虚构的关店戏为例，剪辑建议可以很短。

> 先留 A 约 5.4 到 7.2 秒。她的手停在门闩上，随后才回头。试把 B 的 1.1 到 1.7 秒门闩声放在这段下面，听一下接缝处的环境声。先连起来看她的改变能不能读懂，再决定是否需要顾客反打。

## 0.3.0 支持导演亲剪后的局部修订

```text
用 $cutwright 看看初见这段，有点急。原来那条里，她看过去之后还有没有一点迟疑能找回来？
只预演这一段，别动下一场。
```

先只读核对导演剪过的时间线，找到反馈对应的动作和声音，看看同一条、同一镜里还有哪些能用。把要动的入出点和代价列出来。如果找不回这口气，就说清缺在哪里。换条、加镜、改邻场和顺手发现的其他问题先给建议。另做演示需有授权，确认后才可并入。

获准后，[局部修订工具](skill/cutwright/references/director-revision.md)复制指定时间线，在副本里调整约定的入出点，回读各轨并核对原版。默认保留下游位置。需要后续整体平移时，须明确授权帧数，再逐项核对。最后带声对照两版，确认停顿、接戏、字幕、特效和混音。

## 0.2.1 的审片改动

第一条连看调度、接戏、内部节奏与指定状态，后续逐条找能补上什么。画面结尾失败，中段和声音仍可单独留用。按场交回首选、备选和未核实处。只要原片就停在原片，按需再做精选时间线。

[可选的关键区间检查](skill/cutwright/references/selects.md#critical-review-windows)能区分缺少预期对照和缺少观看覆盖，指出具体漏看的帧，限制相关区间入剪。动作与造型是否正确仍由实际审看判断。

## 在 Resolve 里搭一版粗剪

```text
用 $cutwright 按已核实的区间排一版。观众必须等翻票才知道结果。
保留翻票前的迟疑，先只读预演音画怎么接。
```

[虚构示例](skill/cutwright/references/example.json)中，24 帧每秒，观众在时间线第 48 帧看清票面。环境声可以从第 36 帧先入。把报奖声也提前半秒，观众就会先听出结果。脚本能拦住标记过的报奖声越界。究竟哪个字、哪声吸气或哪个表情先泄露结果，需要实际听看。

1. 用 `check` 离线校验计划，用 `preview` 对当前工程做只读预演。核对源片位置、时间线落点、J/L cut 的提前和延续、声音限制及反馈范围。
2. 该版本获授权后，用 `apply` 和对应的预演摘要新建时间线。逐项回读，再尽可能切回原时间线。中断的版本保留，同名重跑会停止。
3. 用 `verify` 按时间线 ID 只读核验。实际带声回看后，按原计划修订时保留旧版，给新版另起名称。从 0.3.0 起，此类修订的校验、预演和组装需在 `--base` 之外用 `--scope` 单独指定受托范围。只有现有音画仍交代不清关键变化，才提出最少补拍。

[操作、版本修订与恢复说明](skill/cutwright/references/assembly.md)列出命令和输入格式。适配器面向 Resolve Studio 21.2.1 脚本接口，使用媒体池里同帧率、逐行、常速的素材，连续 V1 和独立音轨。独立粗剪按计划重建片段位置，原有特效、调色和混音留在旧版。导演已亲剪的版本走上方的局部修订流程。不自动保存工程、生成媒体、代导演定选或发布。

可选用 [Playwright](https://github.com/jamesltr0701-cell/Playwright) 提供戏意，缺镜可交 [Framewright](https://github.com/jamesltr0701-cell/framewright) 规划。两者均可独立使用。项目已选择的偏好档案只用于开放选择，个人判断和真实案例留在项目内。

## 安装

将完整的 [skill/cutwright](skill/cutwright) 文件夹复制到 `$CODEX_HOME/skills/cutwright`，通常为 `~/.codex/skills/cutwright`。保留引用资料和脚本，打开新对话调用 `$cutwright`。

## 媒体与验证

宿主需有视频读取能力。Video Understanding 可能上传本地视频。需要离线时请指定仅限本地，并提供 ffmpeg、ffprobe 等工具。审片结论应注明抽样范围和能否听到声音。素材不可读时只能给出有限判断。

继续支持 [v0.1 选段格式](skill/cutwright/references/selects.md)及校验器。在仓库根目录用 Python 3.9+ 标准库即可离线运行回归测试和虚构示例。

```sh
python3 -B -m unittest discover -s tests
python3 -B skill/cutwright/scripts/rough_cut.py check skill/cutwright/references/example.json
```

用 `python3 -B skill/cutwright/scripts/check_selects.py selects.json` 校验自己的选段文件，按来源和音画轨分别计算去重后的区间时长。只有对应轨道上核实过的区间才能进入组装。适配器测试使用合成数据和内存模拟的 Resolve，未改动真实工程。结构回读通过后仍需实际回看。

## 授权

© 2026 Tairan Li · Apache License 2.0 附 Commons Clause 1.0。详见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。
